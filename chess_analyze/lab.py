"""Shared selection, background indexing and drill-down for the three library views."""

import sqlite3
from concurrent.futures import CancelledError
from pathlib import Path
from threading import Event, Thread

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .accounts import CHESS, LICHESS, LOCAL, MY_GAMES, PLATFORMS, account, split_account
from .analytics import Sample, Statistics
from .catalog import controls, exact_time, matches, players, profiles
from .explorer import Book, Explorer
from .grading import CLASSIC
from .insights import PAGE, Examples, Insights
from .motifs import CHANGED, read_evidence
from .records import INDEX_VERSION, load_record

BACKGROUND_PLIES = 3_000


EMPTY = {"platform": "", "first": "", "last": "", "side": "", "result": "", "control": "", "opponent": ""}


def index_rows(db, key, stop, send, rules=CLASSIC):
    rows = db.execute("""SELECT g.id, g.control, i.history, i.data,
            CASE WHEN i.data IS NULL THEN g.pgn END AS pgn
        FROM games g LEFT JOIN game_index i ON i.game_id=g.id AND i.digest=?
        WHERE g.source!='demo' ORDER BY g.end_time DESC,g.id DESC""", (INDEX_VERSION,))
    records, saved = {}, []
    for row in rows:
        if stop.is_set():
            return
        try:
            record, update = load_record(db, row, key, rules=rules)
            if update:
                saved.append(update)
        except (ValueError, KeyError, IndexError, AssertionError, RecursionError):
            record = None
        records[row["id"]] = record
        if len(records) >= 32:
            send(records, saved)
            records, saved = {}, []
    if records:
        send(records, saved)


class Lab(QObject):
    changed = Signal()
    statusChanged = Signal()
    statsChanged = Signal()
    gamesChanged = Signal()
    detailChanged = Signal()
    showDetails = Signal()
    opened = Signal()
    originChanged = Signal()
    returnToExamples = Signal(int)
    notice = Signal(str, bool)
    _chunk = Signal(int, object, object)
    _done = Signal(int, str)
    _computed = Signal(int, object, object, str)

    def __init__(self, library, queue, desktop):
        super().__init__(desktop)
        self.library = library
        self.queue = queue
        self.desktop = desktop
        self._explorer = Explorer(self)
        self._explorer.detailRequested.connect(self._details)
        self._explorer.studyRequested.connect(self._study)
        self._player = library.setting("analysis_player", None)
        self._new_player = False
        self._filters = {**EMPTY, **library.setting("filters", {})}
        self._key = library.setting("stats_profile", "")
        self._threshold = library.setting("threshold", 5)
        self._advantage = library.setting("advantage", 80)
        self._split = library.setting("split", "")
        self._stats = Statistics([], self._threshold, self._advantage, self._split)
        self._games = []
        self._records = {}
        self._choices = {}
        self._rows = []
        self._selection = set()
        self._matches = []
        self._sides = {}
        self._months = []
        self._profiles = []
        self._linked = library.setting("linked_accounts", {})
        self._accounts = []
        self._players = []
        self._controls = []
        self._serial = 0
        self._dirty = True
        self._active = False
        self._loading = False
        self._error = ""
        self._stop = Event()
        self._summary_stop = Event()
        self._summary_serial = 0
        self._summarizing = False
        self._computed.connect(self._apply_summary)
        self._timer = QTimer(self, singleShot=True, interval=200)
        self._timer.timeout.connect(self.refresh)
        self._chunk.connect(self._store)
        self._done.connect(self._finish)
        self._book_examples = Examples()
        self._insights = Insights(self, self._stats)
        self._insights.changed.connect(self._examples_changed)
        self._insights.rowsChanged.connect(self._rows_changed)
        self._origin = ""
        self._page = 0
        self.desktop.opened.connect(self._clear_origin)
        self._personal = 0
        self._invalid = 0
        self.queue.changed.connect(self._queue_changed)

    @Property(QObject, constant=True)
    def explorer(self):
        return self._explorer

    @Property(QObject, constant=True)
    def insights(self):
        return self._insights

    @Property("QVariantMap", notify=changed)
    def filters(self):
        return {**self._filters, "player": self._player or "", "players": self._players,
                "linked": self._linked, "accounts": self._accounts,
                "profiles": self._profiles, "profile": self._key, "months": self._months,
                "controls": self._controls, "threshold": self._threshold,
                "advantage": self._advantage, "split": self._split}

    @Property("QVariantMap", notify=statusChanged)
    def status(self):
        return {"busy": self._loading or self._summarizing, "aggregating": self._summarizing,
                "done": len(self._records), "total": len(self._games),
                "error": self._error, "invalid": self._invalid, "dirty": self._dirty,
                "matches": len(self._matches), "personal": self._personal,
                "selected": len(self._selection), "complete": self._stats.summary["complete"]}

    @Property("QVariantMap", notify=statsChanged)
    def stats(self):
        return self._stats.summary

    @Property("QVariantList", notify=gamesChanged)
    def games(self):
        return self._rows

    @Property("QVariantMap", notify=detailChanged)
    def detail(self):
        if self._page == 3:
            return self._book_examples.detail()
        return self._insights.detail

    @Slot(int)
    def visit(self, page):
        if page and page != self._page:
            self._page = page
            self.detailChanged.emit()
            if self._origin and self.origin["page"] != page:
                self._clear_origin()
        self.activate(page > 0)

    @property
    def _frozen(self):
        return bool(self._origin or (self._page == 2 and self._stats.summary["size"] and not self._new_player))

    @Slot(bool)
    def activate(self, active):
        self._active = active
        if not active or self._frozen:
            self._timer.stop()
        elif self._dirty and not self._loading:
            self.refresh()

    @Slot()
    def invalidate(self, report_id=0):
        self._dirty = True
        if report_id and any(s.sample.record.report_id == report_id for s in self._stats.sources):
            self._invalidate_evidence()
        self._queue_changed()
        self.statusChanged.emit()

    def grading_changed(self):
        # A filter for a provisional key would be invisible in classic mode.
        self._insights.selected.clear()
        self._insights.motif = ""
        if self._active or self._loading or self._records:
            self.refresh()
        else:
            self.invalidate()

    def checks_changed(self, report_id):
        self.invalidate(report_id)
        # Do not silently replace a frozen list while browsing its examples.
        if not self._origin and (self._active or self._records or self._loading):
            self.refresh()

    def _invalidate_evidence(self):
        view = self._insights
        if view.tab == "repeats" or (view.tab == "categories" and view.motif):
            view.evidence.stale()
        else:
            view.evidence.reset()

    @Slot()
    def _queue_changed(self):
        if self._dirty and self._active and not self._loading and self.queue.paused and not self._frozen:
            self._timer.start()

    @Slot(str)
    def suggest(self, name):
        if name and self._player != name and not self._origin:
            self._new_player = True
            self._player = name
            self._filters["platform"] = ""
            self.library.change(analysis_player=name, filters=self._filters)
            self._dirty = True

    def _resolve_player(self, player):
        """Resolve a saved 1.5 name once. Never infer a cross-site association."""
        if not player or player == MY_GAMES or split_account(player)[0]:
            return player
        for site in (CHESS, LOCAL, LICHESS):
            key = account(site, player)
            if any(row["key"] == key for row in self._accounts):
                return key
        return account(LOCAL, player)

    def _player_rows(self):
        self._players = list(self._accounts)
        if self._linked:
            self._players.insert(0, {"key": MY_GAMES, "label": "Мои партии", "site": "",
                                     "name": "Мои партии", "count": sum(
                                         r["count"] for r in self._accounts if r["key"] in self._linked.values())})
        if self._player and not any(r["key"] == self._player for r in self._players):
            site, uid = split_account(self._player)
            self._players.insert(0, {"key": self._player, "site": site, "name": uid,
                                     "label": f"{PLATFORMS.get(site, 'PGN')} · {uid}", "count": 0})

    @Slot(str, str, result=bool)
    def linkAccounts(self, chess, lichess):
        pair = {CHESS: chess, LICHESS: lichess}
        if not all(any(row["site"] == site and row["key"] == key for row in self._accounts)
                   for site, key in pair.items()):
            self.notice.emit("Выберите по одному загруженному аккаунту с каждой площадки.", True)
            return False
        return self._change_link(pair, MY_GAMES)

    @Slot(result=bool)
    def unlinkAccounts(self):
        if not self._linked:
            return False
        target = self._player
        if target == MY_GAMES:
            target = self._linked.get(self._filters["platform"], self._linked[CHESS])
        return self._change_link({}, target)

    def _change_link(self, pair, target):
        filters = {**self._filters, "platform": ""}
        try:
            self.library.change(linked_accounts=pair, analysis_player=target, filters=filters)
        except sqlite3.Error as exc:
            self.notice.emit(f"Не удалось сохранить связь. {exc}", True)
            return False
        self._clear_origin()
        self._linked, self._player, self._filters = pair, target, filters
        self._player_rows()
        self._read_choices()
        self.changed.emit()
        self._filter()
        return True

    @Slot(bool)
    def useImport(self, select_new):
        """Keep the queue stopped. The normal confirmation dialog is still required."""
        shelf = self.desktop.shelf
        self._player = account(shelf.site, shelf.name)
        self._filters = EMPTY.copy()
        self._filters["first"], self._filters["last"] = shelf.import_period
        self._selection = set(shelf.added) if select_new else set()
        self.library.change(analysis_player=self._player, filters=self._filters)
        self.refresh()

    def _metadata(self):
        db = self.library.db
        self._games = matches(db)
        self._new_player = False
        self._accounts = players(self._games, self.library.accounts())
        if self._player is None:
            shelf = self.desktop.shelf
            self._player = account(shelf.site, shelf.name) or (self._accounts[0]["key"] if self._accounts else None)
        elif self._player == MY_GAMES and not self._linked:
            self._player = ""
        elif self._player:
            resolved = self._resolve_player(self._player)
            if self._player != resolved:
                self._player = resolved
                self.library.change(analysis_player=resolved)
        self._player_rows()
        dates = {game.month for game in self._games if game.month}
        dates.update(self._filters[key] for key in ("first", "last") if self._filters[key])
        self._months = sorted(dates)
        if self._filters["control"].startswith("t:"):
            self._filters["control"] = "t:" + exact_time(self._filters["control"][2:])
        self._controls = controls(self._games)
        if self._filters["control"] not in {row["key"] for row in self._controls}:
            self._filters["control"] = ""
        self._profiles = profiles(db)
        if not self._key and self._profiles:
            # Keep the displayed profile across restarts even before the user
            # first changes it. A new report may concern a different player.
            self._key = self._profiles[0]["key"]
            self.library.change(stats_profile=self._key)
        elif self._key and not any(row["key"] == self._key for row in self._profiles):
            self._error = "Профиль отчётов недоступен."
            if self._profiles:
                self._error += " Выберите другой в фильтрах."
                self._profiles.append({"key": self._key, "label": "Профиль недоступен"})
        self._read_choices()
        self.changed.emit()

    def _read_choices(self):
        self._choices = dict(self.library.db.execute("SELECT game_id,side FROM player_sides WHERE player=?",
                                                     ((self._player or "").casefold(),)))

    @Slot()
    def refresh(self):
        self._clear_origin()
        self._insights.evidence.reset()
        self._timer.stop()
        self._stop.set()
        self._serial += 1
        self._stop = Event()
        self._dirty = False
        self._error = ""
        self._loading = True
        self._metadata()
        self._records = {}
        self._filter(False)
        rules = self.library.grading_rules
        if not self._games or self.library.path is None:
            index_rows(self.library.db, self._key, self._stop, lambda r, s: self._store(self._serial, r, s), rules)
            self._finish(self._serial, "")
        else:
            Thread(target=self._read, name="Game index", daemon=True,
                   args=(self._serial, self.library.path, self._key, self._stop, rules)).start()

    def _read(self, serial, path: Path, key, stop, rules):
        def send(records, updates):
            if not stop.is_set():
                self._chunk.emit(serial, records, updates)
        error = ""
        try:
            db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN")
                index_rows(db, key, stop, send, rules)
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001 - report worker failures to the Qt event loop.
            error = f"Не удалось построить индекс. {exc}"
        if not stop.is_set():
            self._done.emit(serial, error)

    @Slot(int, object, object)
    def _store(self, serial, records, updates):
        if serial != self._serial:
            return
        self._records.update(records)
        if updates and not self._dirty:
            try:
                with self.library.db:
                    self.library.db.executemany("INSERT OR REPLACE INTO game_index VALUES(?,?,?,?)", updates)
            except sqlite3.Error as exc:
                self._error = f"Индекс не сохранён. {exc}"
        self.statusChanged.emit()

    @Slot(int, str)
    def _finish(self, serial, error):
        if serial != self._serial:
            return
        self._loading = False
        self._error = error or self._error
        self._filter(False)
        self._queue_changed()

    def _filter(self, reset=True):
        self._matches = []
        self._sides = {}
        seen = set()
        selected_site, _ = split_account(self._player or "")
        for game in self._games:
            side = game.perspective(self._player or "", self._choices, self._linked)
            ambiguous = game.local and selected_site == LOCAL and (game.white.casefold() == game.black.casefold() or
                                        game.white in ("", "?", "-") or game.black in ("", "?", "-"))
            if self._player and not side and not ambiguous:
                continue
            if game.matches(self._filters, side):
                if game.external_id:
                    identity = game.platform, game.external_id
                    if identity in seen:
                        continue
                    seen.add(identity)
                self._matches.append(game)
                self._sides[game.id] = side
        ids = set(self._sides)
        if reset:
            self._selection = set()
        else:
            self._selection.intersection_update(ids)
        self._rows = [game.row(self._sides[game.id], self._records.get(game.id), game.id in self._selection)
                      for game in self._matches]
        self.gamesChanged.emit()
        if self._loading:
            self._summary_stop.set()
            self._summary_serial += 1
            self._summarizing = False
            self.statusChanged.emit()
            return
        self._summarize()

    def _summarize(self):
        self._insights.evidence.reset()
        samples = []
        self._personal = 0
        self._invalid = 0
        for game in self._matches:
            side = self._sides[game.id]
            if not side:
                continue
            self._personal += 1
            if not self._loading:
                record = self._records.get(game.id)
                if record:
                    samples.append(Sample(game, side, record))
                else:
                    self._invalid += 1
        months = sorted({s.game.month for s in samples if s.game.month})
        if self._split not in months[1:]:
            self._split = months[len(months) // 2] if len(months) > 1 else ""
            self.changed.emit()
        self._summary_stop.set()
        self._summary_serial += 1
        self._summary_stop = Event()
        options = self._threshold, self._advantage, self._split
        plies = sum(len(sample.record.line.points) for sample in samples)
        self._summarizing = plies >= BACKGROUND_PLIES
        if self._summarizing:
            self.statusChanged.emit()
            Thread(target=self._compute, name="Statistics", daemon=True,
                   args=(self._summary_serial, samples, options, self._summary_stop)).start()
        else:
            self._apply_summary(self._summary_serial, Statistics(samples, *options),
                                Book(samples, self._threshold), "")

    def _compute(self, serial, samples, options, stop):
        def available():
            for sample in samples:
                if stop.is_set():
                    raise CancelledError
                yield sample
        # Coalesce rapid filter changes without blocking the Qt event loop.
        if stop.wait(0.10):
            return
        try:
            stats = Statistics(available(), *options)
            book = Book(available(), options[0])
        except CancelledError:
            return
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
            self._computed.emit(serial, None, None, str(exc))
            return
        if not stop.is_set():
            self._computed.emit(serial, stats, book, "")

    @Slot(int, object, object, str)
    def _apply_summary(self, serial, stats, book, error):
        if serial != self._summary_serial:
            return
        self._summarizing = False
        if error:
            self._error = f"Не удалось обновить показатели. {error}"
            stats = Statistics([], self._threshold, self._advantage, self._split)
            book = Book([], self._threshold)
        self._stats = stats
        self._insights.update(stats)
        self._explorer.update(book)
        self.statsChanged.emit()
        self.statusChanged.emit()

    @Slot(str, str)
    def setFilter(self, field, value):
        if field == "player":
            if value == MY_GAMES and not self._linked:
                return
            self._player = self._resolve_player(value.strip())
            self._filters["platform"] = ""
            self.library.change(analysis_player=self._player, filters=self._filters)
            self._read_choices()
        elif field == "profile":
            if value != self._key and any(row["key"] == value for row in self._profiles):
                self._key = value
                self.library.change(stats_profile=value)
                self.refresh()
            return
        elif field == "split":
            self._split = value
            self.library.change(split=value)
        elif field in EMPTY:
            value = value.strip()
            if field == "control" and value.startswith("t:"):
                value = "t:" + exact_time(value[2:])
            self._filters[field] = value
            f = self._filters
            if f["last"] and f["first"] > f["last"]:
                f["first"], f["last"] = f["last"], f["first"]
            self.library.change(filters=f)
        else:
            return
        self.changed.emit()
        self._filter()

    @Slot()
    def reset(self):
        self._filters = EMPTY.copy()
        self.library.change(filters=self._filters)
        self.changed.emit()
        self._filter()

    @Slot(int, int)
    def limits(self, threshold, advantage):
        if 0 <= threshold <= 100 and 50 <= advantage <= 100:
            self._threshold, self._advantage = threshold, advantage
            self.library.change(threshold=threshold, advantage=advantage)
            self.changed.emit()
            if not self._loading:
                self._summarize()

    @Slot(int, str)
    def assign(self, game_id, side):
        if not any(g.id == game_id and g.local for g in self._games):
            return
        player = (self._player or "").casefold()
        with self.library.db:
            if side in ("w", "b"):
                self.library.db.execute("INSERT OR REPLACE INTO player_sides VALUES(?,?,?)",
                                        (game_id, player, side))
            else:
                self.library.db.execute("DELETE FROM player_sides WHERE game_id=? AND player=?", (game_id, player))
        self._read_choices()
        self._filter(False)

    @Slot(int)
    def toggle(self, game_id):
        if game_id in self._sides:
            self._selection.symmetric_difference_update({game_id})
            for row in self._rows:
                if row["id"] == game_id:
                    row["selected"] = game_id in self._selection
                    break
            self.statusChanged.emit()
            self.gamesChanged.emit()

    @Slot(bool)
    def selectAll(self, selected):
        self._selection = set(self._sides) if selected else set()
        for row in self._rows:
            row["selected"] = selected
        self.statusChanged.emit()
        self.gamesChanged.emit()

    def _plan(self):
        key = self.desktop.runner.verified_key
        complete = set()
        if key:
            complete = {row[0] for row in self.library.db.execute("""SELECT r.game_id FROM reports r
                JOIN game_index i ON i.game_id=r.game_id AND i.history=r.history
                WHERE r.status='complete' AND r.profile_key=? AND r.total=(
                SELECT count(*) FROM positions p WHERE p.report_id=r.id)""", (key,))}
        scheduled = {row[0] for row in self.library.db.execute(
            "SELECT game_id FROM tasks WHERE state IN ('pending','running')")}
        included = self._selection or set(self._sides)
        needed = included - complete - scheduled
        new = [g.id for g in self._matches if g.id in needed]
        return new, {"total": len(included), "ready": len(complete & included),
                     "queued": len((scheduled & included) - complete), "count": len(new),
                     "positions": sum(len(self._records[i].line.points) + 1 for i in new if self._records.get(i))}

    @Slot(result="QVariantMap")
    def plan(self):
        return self._plan()[1]

    @Slot()
    def enqueue(self):
        new, _ = self._plan()
        if new:
            self.queue.enqueue(new)
        elif self.queue.paused and self.queue.state["remaining"]:
            self.queue.resume()
        else:
            self.notice.emit("Все выбранные партии уже разобраны или добавлены в очередь.", False)

    @Slot()
    def selectUnreviewed(self):
        if self.status["busy"]:
            return
        self._selection = {s.game_id for s in self._stats.links["unreviewed"][1]}
        for row in self._rows:
            row["selected"] = row["id"] in self._selection
        self.statusChanged.emit()
        self.gamesChanged.emit()

    @Slot(str, object)
    def _details(self, label, sources):
        if not sources:
            return
        if self._origin == "positions":
            self._clear_origin()
        self._book_examples.load(label, sources)
        self.detailChanged.emit()
        self.showDetails.emit()

    @Slot(bool)
    def group(self, unique):
        if self._origin == "positions":
            self._clear_origin()
        self._book_examples.group(unique)
        self.detailChanged.emit()

    @Slot()
    def more(self):
        self._book_examples.limit += PAGE
        self.detailChanged.emit()

    @Slot()
    def _clear_origin(self):
        if self._origin:
            self._origin = ""
            self.originChanged.emit()

    @Slot()
    def _examples_changed(self):
        if self._origin == "stats":
            self._clear_origin()

    @Slot()
    def _rows_changed(self):
        if self._page != 3:
            self.detailChanged.emit()

    def mark_deleted(self, game_id):
        """Keep deleted examples in place until the player refreshes the sample."""
        index = -1
        for collection, signal in ((self._insights.examples, self._insights.rowsChanged),
                                   (self._book_examples, self.detailChanged)):
            if any(s.game_id == game_id for s in collection.shown):
                collection.mark_unavailable(game_id, "Партия удалена. Выберите другой пример.")
                signal.emit()
        if self._origin == "stats" and self.desktop.game_id == game_id:
            index = self._insights.examples.index
        if any(s.game_id == game_id for s in self._stats.sources):
            self._invalidate_evidence()
        self.originChanged.emit()
        return index

    def _collection(self, kind):
        return self._insights.examples if kind == "stats" else self._book_examples

    @Property("QVariantMap", notify=originChanged)
    def origin(self):
        page = {"stats": 2, "book": 3, "positions": 3, "archive": 1}.get(self._origin, 0)
        origin = {"page": page, "kind": self._origin, "gameId": self.desktop.game_id if page else 0,
                  "count": 0, "index": -1, "previous": False, "next": False, "title": ""}
        if self._origin in ("stats", "positions"):
            examples = self._collection(self._origin)
            origin.update(count=len(examples.shown), index=examples.index, title=examples.label,
                          previous=examples.adjacent(-1) >= 0, next=examples.adjacent(1) >= 0)
        return origin

    def _open(self, kind, game_id, ply, report_id, history=""):
        player = self._player or ""
        if player == MY_GAMES:
            source = next((g for g in self._matches if g.id == game_id), None)
            player = self._linked.get(source.platform, "") if source else ""
        if not self.desktop.open_source(game_id, split_account(player)[1], report_id, history, self._key, ply):
            return False
        self._origin = kind
        self.originChanged.emit()
        self.opened.emit()
        return True

    @Slot(int, int, int)
    def _study(self, game_id, ply, report_id):
        try:
            if self._open("book", game_id, ply, report_id, self._records[game_id].line.history):
                self.desktop.startStudy(False)
        except LookupError as exc:
            self.notice.emit(str(exc), True)

    @Slot(int, int, int, result=bool)
    def openAt(self, game_id, ply, report_id):
        try:
            return self._open("archive", game_id, ply, report_id)
        except LookupError as exc:
            self.notice.emit(str(exc), True)
            return False

    def _related(self):
        """Keep the original player and filters. Never infer them from the open game."""
        view = self._insights
        if view.tab != "repeats" or self.status["busy"] or self._new_player:
            return None
        game_id = self.desktop.game_id
        ply = self.desktop.position["ply"]
        for row in view.repetitions.rows:
            if row["key"] == "unknown" or row["total"] < 2:
                continue
            for source in view.repetitions.links[row["key"]]:
                if (source.game_id == game_id and source.ply == ply
                        and source.sample.record.report_id == self.desktop.report_id):
                    return row, source
        return None

    @Slot(result=str)
    def relatedTitle(self):
        match = self._related()
        return match[0]["title"] if match else ""

    @Slot()
    def showRelated(self):
        match = self._related()
        if not match:
            self.notice.emit("Выборка изменилась. Откройте «Повторения» и проверьте фильтры.", True)
            return
        row, source = match
        try:
            read_evidence(self.library.db, source)
        except (ValueError, sqlite3.Error):
            self._invalidate_evidence()
            self.notice.emit(CHANGED, True)
            return
        view = self._insights
        view.select(row["key"])
        examples = view.examples
        index = next(i for i, item in enumerate(examples.shown)
                     if item.game_id == source.game_id and (examples.grouped or item.ply == source.ply))
        if examples.select(index):
            view.rowsChanged.emit()
        self.returnToExamples.emit(index)

    @Slot(int, result=bool)
    def openExample(self, index):
        return self._example("stats", index)

    @Slot(int, result=bool)
    def openPosition(self, index):
        return self._example("positions", index)

    def _example(self, kind, index):
        examples = self._collection(kind)
        if self.status["busy"] or not 0 <= index < len(examples.shown):
            return False
        source = examples.shown[index]
        if source.game_id in examples.unavailable:
            self.notice.emit(examples.unavailable[source.game_id], True)
            return False
        record = source.sample.record
        if kind == "stats" and self._insights.tab == "repeats":
            try:
                read_evidence(self.library.db, source)
            except (ValueError, sqlite3.Error):
                self._invalidate_evidence()
                self.notice.emit(CHANGED, True)
                return False
        updated = self._insights.rowsChanged if kind == "stats" else self.detailChanged
        previous = examples.index
        extend = examples.select(index)
        try:
            if self._open(kind, source.game_id, source.ply, record.report_id, record.line.history):
                if extend:
                    updated.emit()
                return True
        except LookupError as exc:
            examples.mark_unavailable(source.game_id, str(exc))
            self.notice.emit(str(exc), True)
            updated.emit()
        examples.index = previous
        self.originChanged.emit()
        return False

    @Slot(int)
    def adjacent(self, step):
        kind = self._origin
        if kind not in ("stats", "positions") or step not in (-1, 1):
            return
        examples = self._collection(kind)
        index = examples.adjacent(step)
        if index >= 0:
            self._example(kind, index)

    def close(self):
        self._active = False
        self._dirty = False
        self._insights.evidence.reset()
        self._summary_stop.set()
        self._summary_serial += 1
        self._stop.set()
        self._timer.stop()
        self._serial += 1
