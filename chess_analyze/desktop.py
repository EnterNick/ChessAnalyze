"""Presentation state for the active game. All public commands run on the GUI thread."""

import json
import re
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path

import chess
from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from . import __version__
from .accounts import LOCAL, PLATFORMS, account
from .bulk import ImportManager
from .check_store import load_checks
from .checks import next_budget
from .comparison import compare_reports
from .engine import Budget, Evaluation, Profile
from .export import annotated_pgn
from .game import CATEGORIES, MAX_PLIES, SCORES, Entry, parse_pgn, side_of, time_label
from .grading import RULES
from .importer import MAX_BUNDLE, multiple
from .lab import Lab
from .libraries import Libraries, Preferences
from .library import Library, format_date
from .menu import MenuEntry
from .navigation import Navigation
from .openings import opening
from .probe import Probe
from .queue import AnalysisQueue
from .repetition import RepetitionPreview, read_source
from .review import Review
from .runner import Runner
from .shelf import Shelf
from .study import Study
from .updates import Updates

DATA = Path(__file__).parent / "data"


class Desktop(QObject):
    opened = Signal()
    positionChanged = Signal()
    scoresChanged = Signal()
    reportsChanged = Signal()
    displayChanged = Signal()
    notice = Signal(str, bool)
    confirmMark = Signal(str)

    def __init__(self, library: Library, *, locations=None, welcome=False):
        super().__init__()
        self.library = library
        self._welcome = welcome
        directory = library.path.parent.resolve() if library.path else Path.cwd()
        self._locations = locations or Libraries(directory, Preferences(directory / "desktop.json"), explicit=True)
        self._locations.desktop = self
        prefs = self._locations.preferences
        self._position_cache = self._study_cache = self._timeline_cache = None
        self._shelf = Shelf(library, self)
        self._importer = ImportManager(library, self)
        self._importer.notice.connect(self.notice)
        self._importer.committed.connect(self._imported)
        self._runner = Runner(library, self, preferences=prefs)
        self._probe = Probe(library, self._runner, self)
        self._runner.reportStarted.connect(self._started)
        self._runner.positionReady.connect(self._evaluated)
        self._runner.reportFinished.connect(self._finished)
        self._runner.checksFinished.connect(self._checks_finished)
        self._runner.notice.connect(self.notice)
        self._runner.configured.connect(self._probe._request)
        self._queue = AnalysisQueue(library, self._runner, self)
        self._updates = Updates(self, prefs, prefs.path.parent / "updates")
        self._queue.notice.connect(self.notice)
        self._lab = Lab(library, self._queue, self)
        self._repetition = RepetitionPreview(self._lab)
        self._lab.notice.connect(self.notice)
        self._shelf.libraryChanged.connect(self._lab.invalidate)
        self._update_timer = QTimer(self, interval=75, singleShot=True)
        self._update_timer.timeout.connect(self._refresh_scores)
        self._motion = library.setting("motion", True)
        self._categories = library.setting("categories", True)
        self._rules = library.grading_rules
        self._automatic_checks = library.setting("automatic_checks", True)
        self._category_filter = None
        self.game_id = 0
        self.report_id = 0
        self._reports = []
        self._flipped = False
        previous = library.setting("active", {})
        if previous and self.openGame(previous["id"], previous["owner"]):
            self._flipped = previous["flipped"]
            self._review.select(previous["ply"])
            self._review.compare(previous.get("branch", -1), previous.get("responding", False))
            if previous.get("history") == self._review.history:
                for parent, key in previous.get("preferred", []):
                    if parent in self._study.nodes and key in self._study.nodes[parent].children:
                        self._study.preferred[parent] = key
                if previous.get("cursor") is not None:
                    self.visit(previous["cursor"])
        else:
            self.openDemo()

    @Slot(str, result="QVariantMap")
    def menuAction(self, choice):
        if self._updates.target != "linux":
            return {}
        try:
            entry = MenuEntry.current()
            if choice:
                entry.change(choice)
            return {"action": entry.action()}
        except (OSError, KeyError):
            return {"error": "Проверьте доступ к файлу AppImage и пользовательской папке меню."}
        except ValueError as exc:
            return {"error": str(exc)}

    @Property(bool, constant=True)
    def welcome(self):
        return self._welcome

    @Property(QObject, constant=True)
    def locations(self):
        return self._locations

    @Property(QObject, constant=True)
    def updates(self):
        return self._updates

    @property
    def in_progress(self):
        return (self._runner.job or self._shelf.busy or self._importer.busy or self._importer.batch
                or self._probe.busy)

    def start_services(self):
        self._updates.start()
        if self._runner.pending_path:
            self.notice.emit("Подтвердите свой движок в настройках или выберите встроенный Stockfish.", True)
        elif self._runner.bundled and self._runner.path == self._runner.bundled and not self._runner.job:
            self._runner.verify_builtin()

    @Property("QVariantMap", constant=True)
    def windowSize(self):
        return self.library.setting("window_size", {})

    @Slot(int, int)
    def saveSize(self, width, height):
        self.library.change(window_size={"width": width, "height": height})

    @Property(QUrl, constant=True)
    def dataDirectory(self):
        return QUrl.fromLocalFile(str(self.library.path.parent.resolve())) if self.library.path else QUrl()

    @Property(str, constant=True)
    def migrationBackup(self):
        return str(self.library.migration_backup or "")

    @Property(str, constant=True)
    def version(self):
        return __version__

    @Property(QObject, constant=True)
    def shelf(self):
        return self._shelf

    @Property(QObject, constant=True)
    def runner(self):
        return self._runner

    @Property(QObject, constant=True)
    def lab(self):
        return self._lab

    @Property(QObject, constant=True)
    def repetition(self):
        return self._repetition

    @Slot()
    def explore(self):
        self._lab.explorer.set_position(self._study.board(), self._flipped)

    @Property(QObject, constant=True)
    def queue(self):
        return self._queue

    @Property(QObject, constant=True)
    def importer(self):
        return self._importer

    @Property(QObject, constant=True)
    def probe(self):
        return self._probe

    @Property("QVariantMap", notify=positionChanged)
    def study(self):
        if self._study_cache is None:
            self._study_cache = self._nav.state()
        return self._study_cache

    @Property("QVariantMap", notify=opened)
    def game(self):
        entry = self._entry
        return {
            "id": self.game_id, "demo": entry.source == "demo", "owner": self._owner,
            "side": self._side, "platform": entry.platform,
            "site": "" if entry.source == "demo" else PLATFORMS[entry.platform],
            "w": entry.white, "b": entry.black, "wRating": entry.white_rating, "bRating": entry.black_rating,
            "score": SCORES[entry.result], "date": format_date(entry.end_time, True),
            "time": time_label(entry.control), "category": CATEGORIES.get(entry.category, ""),
            "length": self._review.length, "eco": self._review.game.headers.get("ECO") or self._opening[:3],
            "opening": self._opening,
        }

    @Property("QVariantMap", notify=positionChanged)
    def position(self):
        if self._position_cache is None:
            pos = self._study.snapshot()
            pos["subset"] = {}
            if pos["grade"].get("canCheck") and (report := self.reports["active"]) and report["complete"]:
                budget = next_budget(Budget(**report["budget"]), self._review.checks.get(pos["ply"], ()))
                if budget:
                    pos["grade"] = dict(pos["grade"], checkNodes=budget.nodes)
            if self._category_filter and not pos["preview"]:
                row, side = self._category_filter
                plies = row[side]
                if pos["ply"] in plies:
                    i = plies.index(pos["ply"])
                    pos["subset"] = {"name": row["title"], "side": side, "index": i, "count": len(plies)}
                    pos.update(atStart=i == 0, atEnd=i == len(plies) - 1)
            self._position_cache = pos
        return self._position_cache

    @Property("QVariantMap", notify=scoresChanged)
    def timeline(self):
        if self._timeline_cache is None:
            self._timeline_cache = self._review.timeline()
        return self._timeline_cache

    @Property("QVariantMap", notify=reportsChanged)
    def reports(self):
        index = next((i for i, row in enumerate(self._reports) if row["id"] == self.report_id), -1)
        return {"items": self._reports, "index": index,
                "active": self._reports[index] if index >= 0 else None}

    @Property(bool, notify=displayChanged)
    def flipped(self):
        return self._flipped

    @Property(bool, notify=displayChanged)
    def motion(self):
        return self._motion

    @Property(bool, notify=displayChanged)
    def categories(self):
        return self._categories

    @Property(bool, notify=displayChanged)
    def gradingV2(self):
        return self._rules == RULES

    @Slot(bool)
    def setGradingV2(self, enabled):
        if self._runner.job or enabled == self.gradingV2:
            return
        self.library.change(grading_v2=enabled)
        self._rules = self.library.grading_rules
        self._category_filter = None
        self._load_reports(self.report_id)
        self._lab.grading_changed()
        self.displayChanged.emit()

    @Property(bool, notify=displayChanged)
    def automaticChecks(self):
        return self._automatic_checks

    @Slot(bool)
    def setAutomaticChecks(self, enabled):
        self.library.change(automatic_checks=enabled)
        self._automatic_checks = enabled
        self.displayChanged.emit()

    @Slot(bool)
    def setCategories(self, visible):
        self._categories = visible
        self.library.change(categories=visible)
        if not visible:
            self._category_filter = None
            if self._review.responding:
                self._nav.to_game()
            if self._nav.last and self._nav.last.responding:
                self._nav.last = None
            self._notify_position()
        self.displayChanged.emit()

    @Slot(bool)
    def setMotion(self, value):
        self._motion = value
        self.library.change(motion=value)
        self.displayChanged.emit()

    @Slot()
    def flip(self):
        self._flipped = not self._flipped
        self.displayChanged.emit()

    def _notify_position(self):
        # QML may read each property once per visible half-move for a single change.
        self._position_cache = self._study_cache = None
        self.positionChanged.emit()

    def _navigate(self):
        if self._study.active or self._probe.targets:
            self._probe.select(self.game_id, self._study)
        self._notify_position()

    def _save_study(self):
        try:
            self.library.save_study(self.game_id, self._review.history, self._study.dump())
            self._nav.unsaved = False
        except sqlite3.Error as exc:
            self._nav.unsaved = True
            self.notice.emit(f"Не удалось сохранить вариант. {exc}", True)
        return not self._nav.unsaved

    @Slot(result=bool)
    def retrySave(self):
        if not self._nav.unsaved:
            return True
        saved = self._save_study()
        self._notify_position()
        return saved

    def _changed_tree(self, edit, navigate=True):
        if edit.tree != self._study.dump():
            self._nav.undo = edit
            self._nav.prune()
            self._save_study()
        if self._study.active:
            self._review.compare(-1)
        if navigate:
            self._navigate()
        else:
            self._notify_position()

    @Slot()
    def undoEdit(self):
        if self._nav.undo:
            self._study = self._nav.revert()
            self._save_study()
            self._navigate()

    @Slot(int)
    def select(self, index):
        self._category_filter = None
        self._nav.to_game(index)
        self._navigate()

    @Slot(str, str)
    def selectCategory(self, key, side):
        row = next((r for r in self.timeline["totals"] if r["key"] == key), None)
        if row and side in ("w", "b") and row[side] and self._categories:
            self._category_filter = row, side
            self._nav.to_game(row[side][0])
        else:
            self._category_filter = None
        self._navigate()

    def _filtered_step(self, delta):
        if not self._category_filter or self._review.branch >= 0:
            return False
        row, side = self._category_filter
        plies = row[side]
        if self._review.ply not in plies:
            self._category_filter = None
            return False
        index = max(0, min(len(plies) - 1, plies.index(self._review.ply) + delta))
        self._review.select(plies[index])
        return True

    @Slot(int)
    def step(self, delta):
        if self._study.active:
            self._study.step(delta)
        elif not self._filtered_step(delta):
            self._review.step(delta)
        self._navigate()

    @Slot(bool)
    def seek(self, last):
        if self._study.active:
            if last:
                self._study.last()
            elif self._study.preview:
                self._study.preview = self._study.preview.at(0)
            else:
                self._study.visit(0)
            self._navigate()
        elif self._review.branch >= 0:
            self._review.compare(len(self._review.variation) - 1 if last else 0, self._review.responding)
            self._navigate()
        elif self._filtered_step(self._review.length * (1 if last else -1)):
            self._navigate()
        else:
            self.select(self._review.length if last else 0)

    @Slot(int)
    def compare(self, index):
        self._nav.compare(index)
        self._navigate()

    @Slot()
    def showFact(self):
        info = self._review.details
        if self._categories and info.get("factLine") in ("reply", "best"):
            self._nav.compare(info["factStep"], reply=info["factLine"] == "reply")
            self._navigate()

    @Slot(int)
    def respond(self, index):
        if not self._categories:
            return
        self._nav.compare(index, reply=True)
        self._navigate()

    @Slot(str, int)
    def checkLosses(self, side, nodes):
        rows = self._review.timeline()["losses"]
        plies = [row["ply"] for row in rows if not side or row["side"] == side][:3]
        if plies and not self._study.active:
            self._probe.check_losses(self._study, plies, nodes)

    @Slot(bool)
    def startStudy(self, before):
        self._nav.start(before)
        self._navigate()

    @Slot()
    def endStudy(self):
        self._nav.to_game()
        self._navigate()

    @Slot()
    def resumeLine(self):
        self._nav.resume()
        self._navigate()

    @Slot(int)
    def openSaved(self, index):
        self._nav.open_saved(index)
        self._navigate()

    @Slot(int)
    def visit(self, index):
        self._study.visit(index)
        self._review.compare(-1)
        self._navigate()

    @Slot(str, bool)
    def previewLine(self, moves, previous):
        try:
            self._study.examine(moves.split(), previous)
        except ValueError as exc:
            self.notice.emit(f"Линия недоступна. {exc}", True)
            return
        self._navigate()

    @Slot(int)
    def previewStep(self, step):
        if self._study.preview:
            self._study.preview = self._study.preview.at(step)
            self._navigate()

    @Slot(bool)
    def savePreview(self, whole):
        if not self._study.transient:
            return
        edit = self._nav.checkpoint("сохранение линии")
        try:
            self._study.commit_preview(whole)
        except ValueError as exc:
            self.notice.emit(str(exc), True)
            return
        self._changed_tree(edit)

    @Slot()
    def cutLine(self):
        if self._study.transient or not self._study.active:
            return
        edit = self._nav.checkpoint("удаление ветки")
        self._study.remove()
        self._changed_tree(edit)

    @Slot(int, result="QVariantList")
    def legal(self, start):
        board = self._study.board()
        if board.is_game_over():
            return []
        return sorted({move.to_square for move in board.legal_moves if move.from_square == start})

    @Slot(int, int, str, result=str)
    def move(self, start, end, promotion):
        if start not in chess.SQUARES or end not in chess.SQUARES:
            return ""
        board = self._study.board()
        choices = [m for m in board.legal_moves if m.from_square == start and m.to_square == end]
        if not choices:
            return ""
        if choices[0].promotion and not promotion:
            return "promotion"
        for move in choices:
            if (chess.piece_symbol(move.promotion) if move.promotion else "") == promotion:
                return "ok" if self.playLine(move.uci(), False) else ""
        return ""

    @Slot(str, result=str)
    def enterMark(self, text):
        match = re.fullmatch(r"([a-h][1-8])(?:[\s-]*([a-h][1-8]))?", text.strip().lower())
        if not match:
            return "Укажите одно или два поля от a1 до h8."
        start, end = match.groups()
        self.arrow(chess.parse_square(start), chess.parse_square(end or start))
        return ""

    @Slot(str, result=str)
    def enterMoves(self, notation):
        board = self._study.board()
        moves = []
        for raw in notation.split():
            token = re.sub(r"^\d+\.{1,3}", "", raw)
            if not token:
                continue
            try:
                move = board.parse_san(token)
                if not move or board.is_game_over():
                    return f"Невозможный ход {token}."
            except ValueError:
                return f"Проверьте ход {token} и очередь хода."
            moves.append(move.uci())
            board.push(move)
        if not moves:
            return "Введите хотя бы один ход."
        return "" if self.playLine(" ".join(moves), False) else "Не удалось записать вариант."

    @Slot(str, bool, result=bool)
    def playLine(self, moves, previous):
        study = self._study
        tokens = moves.split()
        board = study.board()
        replace_last = previous and study.active
        if not tokens or (replace_last and not board.move_stack):
            return False
        if replace_last:
            board.pop()
        if len(board.move_stack) + len(tokens) > MAX_PLIES:
            self.notice.emit("Слишком длинная линия.", True)
            return False
        try:
            line = []
            for token in tokens:
                move = board.parse_uci(token)
                if not move or board.is_game_over():
                    return False
                board.push(move)
                line.append(move)
            edit = self._nav.checkpoint("добавление ходов")
            if replace_last:
                if study.preview and not study.preview.offset:
                    study.preview = None
                study.step(-1)
            for move in line:
                study.play(move)
        except ValueError as exc:
            self.notice.emit(f"Линия недоступна. {exc}", True)
            return False
        self._changed_tree(edit)
        return True

    @Slot(int, int)
    def arrow(self, start, end):
        self._mark((start, end))

    @Slot()
    def clearArrows(self):
        index = self._study.shown_node
        if index is None:
            return
        edit = self._nav.checkpoint("удаление стрелок")
        self._study.nodes[index].arrows.clear()
        self._changed_tree(edit, False)

    @Slot()
    def bookmark(self):
        self._mark(None)

    def _mark(self, arrow):
        preview = self._study.transient
        if preview and self._study.shown_node is None:
            self._pending_mark = (preview, arrow)
            self.confirmMark.emit(preview.frames[preview.offset].title)
        else:
            self._apply_mark(arrow)

    @Slot(bool)
    def acceptMark(self, accepted):
        pending, self._pending_mark = self._pending_mark, None
        if pending and accepted and pending[0] == self._study.transient:
            self._apply_mark(pending[1])

    def _apply_mark(self, arrow):
        edit = self._nav.checkpoint("пометку")
        try:
            if arrow is not None:
                self._study.arrow(*arrow)
            else:
                self._study.bookmark()
        except ValueError as exc:
            self.notice.emit(f"Не удалось сохранить пометку. {exc}", True)
            return
        self._changed_tree(edit, edit.location.node != self._study.cursor or bool(edit.location.preview))

    @Slot()
    def backup(self):
        try:
            self.save_session()
            path = self.library.backup()
            self._locations.refresh()
            self.notice.emit(f"Копия сохранена в {path}", False)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.notice.emit(f"Не удалось создать копию. {exc}", True)

    @Slot(str)
    def largest(self, side):
        index = self._review.largest(side)
        if not index:
            self.notice.emit("Для этой стороны пока нет рассчитанных потерь.", False)
            return
        self._category_filter = None
        self._nav.to_game(index)
        self.compare(0)

    @Slot()
    def openDemo(self):
        if hasattr(self, "_nav") and not self.retrySave():
            return
        text = (DATA / "demo.pgn").read_text(encoding="utf-8")
        game = parse_pgn(text)
        entry = replace(Entry.from_pgn(text, game), source="demo")
        game_id = self.library.add_game(entry)
        data = json.loads((DATA / "demo.json").read_text(encoding="utf-8"))
        if not self.library.reports(game_id, data["history"]):
            profile = data["profile"]
            profile["budget"] = Budget(**profile["budget"])
            report = self.library.begin_report(game_id, data["history"], Profile(**profile), len(data["positions"]))
            for ply, ev in enumerate(data["positions"]):
                self.library.save_position(report, ply, Evaluation.from_dict(ev))
            self.library.finish_report(report)
        self._activate(game_id, entry, "", Review(game), 8)
        self.compare(0)

    @Slot(int, str, result=bool)
    def openGame(self, game_id, owner):
        try:
            return self.open_source(game_id, owner)
        except LookupError as exc:
            self.notice.emit(str(exc), True)
            return False

    def open_source(self, game_id, owner, report_id=0, history="", profile="", ply=0):
        """Validate the entire link before replacing the board or the active report."""
        if hasattr(self, "_nav") and not self.retrySave():
            return False
        entry, review, _ = read_source(self.library, game_id, report_id, history, profile)
        self._activate(game_id, entry, owner, review, ply, report_id)
        if report_id:
            self.library.change(**{f"report/{game_id}": report_id})
        return True

    def _activate(self, game_id, entry, owner, review, ply, report_id=0):
        self._update_timer.stop()
        self._category_filter = None
        self.game_id, self._entry, self._owner = game_id, entry, owner
        self._review = review
        self._opening = opening(review.frames)
        self._study = Study(review, self.library.study(game_id, review.history))
        self._nav = Navigation(self._study)
        self._pending_mark = None
        self._probe.select(game_id, self._study)
        self._side = side_of(owner, entry.white_id, entry.black_id) or side_of(owner, entry.white, entry.black)
        if entry.platform == LOCAL:
            choice = self.library.db.execute("SELECT side FROM player_sides WHERE game_id=? AND player=?",
                                             (game_id, account(LOCAL, owner))).fetchone()
            if choice:
                self._side = choice[0]
        self._flipped = self._side == "b"
        self._review.select(ply)
        self._load_reports(report_id or self.library.setting(f"report/{game_id}", 0))
        self.opened.emit()
        self.displayChanged.emit()

    def _load_reports(self, preferred):
        rows = self.library.reports(self.game_id, self._review.history)
        self._reports = []
        for row in rows:
            profile = Profile.from_json(row["profile"], row["profile_key"])
            if not profile:
                # Keep the selected report visible without substituting a different search.
                self._reports.append({"id": row["id"], "name": "Повреждены настройки",
                                      "label": f'Отчёт №{row["id"]} · Повреждены настройки',
                                      "budget": {"nodes": 0}, "complete": False, "saved": 0, "key": ""})
                continue
            budget = asdict(profile.budget)
            amount = f'{budget["nodes"]:,}'.replace(",", " ")
            label = (f'{profile.name} · {amount} узл. · '
                     f'{budget["threads"]} пот. · {budget["hash_mb"]} МиБ')
            if row["status"] != "complete":
                label += f'   ({row["count"]}/{row["total"]})'
            self._reports.append({"id": row["id"], "name": profile.name, "label": label,
                                  "engineKey": profile.engine_key,
                                  "budget": budget, "complete": row["status"] == "complete",
                                  "saved": row["count"], "key": row["profile_key"]})
        ids = [row["id"] for row in self._reports]
        selected = preferred if preferred in ids else next(iter(ids), 0)
        if selected != self.report_id:
            self._category_filter = None
        self.report_id = selected
        damaged = set()
        values = {}
        active = self._reports[ids.index(selected)] if selected else None
        if active and not active["key"]:
            damaged.update(range(self._review.length + 1))
        elif active:
            values = self.library.positions(selected, self._review.frames, damaged)
            if active["complete"] and len(values) != self._review.length + 1:
                damaged.update(set(range(self._review.length + 1)) - values.keys())
            if damaged:
                active.update(complete=False, saved=len(values), label=active["label"] + " · Неполные данные")
        checks = {}
        if self.gradingV2 and active and active["complete"]:
            checks = load_checks(self.library.db, selected, values)
        self._review.set_report(values, damaged, active=bool(selected), rules=self._rules, checks=checks)
        self.reportsChanged.emit()
        self._refresh_scores()

    @Slot(int, result="QVariantMap")
    def compareReports(self, other_id):
        return compare_reports(self.library, self.game_id, self.report_id, self._review, other_id)

    @Slot(int)
    def chooseReport(self, index):
        if 0 <= index < len(self._reports):
            self._review.compare(-1)
            self._load_reports(self._reports[index]["id"])
            self.library.change(**{f"report/{self.game_id}": self.report_id})

    @Slot()
    def analyse(self):
        self._runner.start(self.game_id, self._review)

    @Slot()
    def checkMove(self):
        if self._study.active or not self.gradingV2 or not self._review.can_check:
            return
        self._runner.check_move(self.game_id, self.report_id, self._review)

    @Slot(int, int)
    def _checks_finished(self, game_id, report_id):
        if (game_id, report_id) == (self.game_id, self.report_id):
            self._load_reports(report_id)
        self._lab.checks_changed(report_id)

    @Slot()
    def deeper(self):
        if self._runner.job:
            return
        budget = self._runner.budget
        active = self.reports["active"]
        baseline = active["budget"]["nodes"] if active else budget.nodes
        for nodes in (30_000, 100_000, 300_000, 1_000_000, 3_000_000, 10_000_000):
            if nodes > baseline:
                self._runner.setLimits(max(nodes, budget.nodes), budget.threads, budget.hash_mb)
                self.analyse()
                return
        self.notice.emit("Достигнут максимальный лимит узлов.", False)

    @Slot(int, int)
    def _started(self, game_id, report_id):
        if self._runner.job.task_id and game_id == self.game_id and self.report_id and self.report_id != report_id:
            # A background report must not displace a report being inspected.
            return
        self.library.change(**{f"report/{game_id}": report_id})
        if game_id == self.game_id:
            if not self._study.active:
                self._review.compare(-1)
            self._load_reports(report_id)

    @Slot(int, int, int, object)
    def _evaluated(self, game_id, report_id, ply, ev):
        if (game_id, report_id) != (self.game_id, self.report_id):
            return
        self._review.evals[ply] = ev
        self._review.checks.pop(ply, None)
        self._review.checks.pop(ply + 1, None)
        self._review.damaged.discard(ply)
        self._timeline_cache = None
        if ply in (self._review.ply, self._review.ply - 1):
            self._review.refresh_line()
            self._notify_position()
        if not self._update_timer.isActive():
            self._update_timer.start()

    @Slot()
    def _refresh_scores(self):
        self._timeline_cache = None
        if self._category_filter:
            row, side = self._category_filter
            updated = next((r for r in self.timeline["totals"] if r["key"] == row["key"]), None)
            self._category_filter = (updated, side) if updated and self._review.ply in updated[side] else None
        self._notify_position()
        self.scoresChanged.emit()

    @Slot(int, int)
    def _finished(self, game_id, report_id):
        if game_id == self.game_id:
            self._load_reports(self.report_id or report_id)
        self._shelf.reload()
        self._lab.invalidate(report_id)

    @Slot(QUrl, result=bool)
    def importFile(self, url):
        try:
            path = Path(url.toLocalFile())
            if path.stat().st_size > MAX_BUNDLE:
                self.notice.emit("Размер одного файла PGN ограничен 64 МиБ.", True)
                return False
            with path.open(encoding="utf-8-sig", newline="") as file:
                return self.importText(file.read(MAX_BUNDLE + 1))
        except UnicodeError:
            self.notice.emit("Сохраните PGN в кодировке UTF-8.", True)
        except OSError as exc:
            self.notice.emit(f"Не удалось прочитать файл. {exc}", True)
        return False

    @Slot(str, result=bool)
    def importText(self, text):
        if not self.retrySave():
            return False
        if len(text) > MAX_BUNDLE:
            self.notice.emit("Размер одного файла PGN ограничен 64 МиБ.", True)
            return False
        if len(text) > 160_000 or multiple(text):
            self._importer.prepare(text)
            return True
        try:
            game = parse_pgn(text)
            review = Review(game)
            entry = Entry.from_pgn(text, game)
            if match := self.library.duplicate(entry):
                if self.library.classify(entry) == "conflicts":
                    raise ValueError("ID партии уже занят. Проверьте игроков, ходы и результат в PGN.")
                self._imported(match)
                return True
            game_id = self.library.add_game(entry)
        except (ValueError, KeyError, sqlite3.Error) as exc:
            self.notice.emit(str(exc), True)
            return False
        self._shelf.showLocal(True)
        self._lab.invalidate()
        self._activate(game_id, entry, "", review, 0)
        return True

    @Slot(int)
    def _imported(self, game_id):
        self._shelf.showLocal(True)
        self._lab.invalidate()
        self.openGame(game_id, "")

    @Slot(QUrl)
    def exportMonth(self, url):
        text = self.library.month_pgn(self._shelf.name, self._shelf.month, self._shelf.site)
        if not text:
            self.notice.emit("В архиве за этот месяц нет партий.", True)
            return
        self._write_pgn(url, text + "\n")

    @Slot(QUrl)
    def exportReport(self, url):
        self._export_report(url, False)

    @Slot(QUrl)
    def exportComments(self, url):
        self._export_report(url, True)

    def _export_report(self, url, with_comments):
        report = self.reports["active"]
        if not report or not self._review.evals:
            self.notice.emit("Сначала запустите разбор.", True)
            return
        if with_comments and not report["complete"]:
            self.notice.emit("Для пояснений завершите разбор партии.", True)
            return
        try:
            text = annotated_pgn(self._review.game, self._review.evals, report["name"], self._study,
                                 with_comments=with_comments, rules=self._rules, checks=self._review.checks)
        except (ValueError, KeyError) as exc:
            self.notice.emit(f"Не удалось сохранить варианты. {exc}", True)
            return
        self._write_pgn(url, text)

    @Slot(QUrl, bool)
    def exportStudy(self, url, only_current):
        text = annotated_pgn(self._review.game, {}, "", self._study, only_current)
        self._write_pgn(url, text)

    @Slot(QUrl)
    def exportFile(self, url):
        self._write_pgn(url, self.library.original_pgn(self.game_id))

    def _write_pgn(self, url, text):
        try:
            with Path(url.toLocalFile()).open("x", encoding="utf-8", newline="") as file:
                file.write(text)
            self.notice.emit("PGN сохранён.", False)
        except FileExistsError:
            self.notice.emit("Файл уже существует. Выберите новое имя.", True)
        except OSError as exc:
            self.notice.emit(f"Не удалось сохранить файл. {exc}", True)

    @Slot(bool)
    def copy(self, fen):
        QGuiApplication.clipboard().setText(self.position["fen"] if fen else self.library.original_pgn(self.game_id))
        self.notice.emit(("FEN" if fen else "PGN") + " скопирован.", False)

    @Slot(QUrl, result=str)
    def filePath(self, url):
        return url.toLocalFile()

    @Slot(int)
    def remove(self, game_id):
        if self._runner.job and self._runner.job.game_id == game_id:
            self.notice.emit("Остановите разбор перед удалением партии.", True)
            return
        if self._shelf.busy:
            self.notice.emit("Сначала завершите загрузку архива.", True)
            return
        if self.game_id == game_id and not self.retrySave():
            return
        self.library.delete_game(game_id)
        self._lab.invalidate()
        example = self._lab.mark_deleted(game_id)
        self._queue.reload()
        self._shelf.reload()
        if self.game_id == game_id:
            self.openDemo()
            if example >= 0:
                self._lab.returnToExamples.emit(example)
        self.notice.emit("Партия и её отчёты удалены с устройства.", False)

    @Slot()
    def clearCache(self):
        if not self._shelf.busy:
            self.library.clear_cache()
            self._shelf.reload()
            self.notice.emit("Кэш запросов очищен. Партии и отчёты сохранены.", False)

    def save_session(self, *, strict=True):
        if strict and not self.retrySave():
            raise ValueError("Не удалось сохранить варианты и пометки.")
        self.library.change(active={"id": self.game_id, "owner": self._owner,
                                    "ply": self._review.ply, "flipped": self._flipped,
                                    "branch": self._review.branch, "responding": self._review.responding,
                                    "history": self._review.history,
                                    "preferred": list(self._study.preferred.items()),
                                    "cursor": self._study.cursor})

    @Slot()
    def close(self):
        self._updates.close()
        self._locations.desktop = None
        try:
            if self._nav.unsaved:
                self.retrySave()
            self._shelf.close()
            self._importer.cancel()
            self._queue.close()
            self._lab.close()
            self._update_timer.stop()
            self._probe.close()
            self._runner.close()
            self.save_session(strict=False)
        finally:
            self.library.close()
