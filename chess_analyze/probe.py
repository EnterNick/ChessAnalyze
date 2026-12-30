"""Position analysis. UI state and cache writes stay on the owning Qt thread."""

import asyncio
import sqlite3
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import Event, Thread

import chess
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .engine import Profile, candidates, signature, stockfish, terminal_eval
from .study import route_key


@dataclass(frozen=True)
class Target:
    board: chess.Board
    route: str
    played: str
    chosen: str

    @classmethod
    def at(cls, study, index, chosen=""):
        board = study.board(index)
        played = study.nodes[index + 1].frame.move.uci() if index < study.review.length else ""
        return cls(board, route_key(board), played, chosen)

    def extra(self, top):
        listed = {ev.pv[0] for ev in top if ev.pv}
        for uci in dict.fromkeys((self.played, self.chosen)):
            if uci and uci not in listed:
                yield self.route + "/" + uci, chess.Move.from_uci(uci)

    def rows(self, results):
        top = results.get(self.route, [])
        lines = list(top)
        for key, _ in self.extra(top):
            lines.extend(results.get(key, []))
        rows = []
        for rank, ev in enumerate(lines, 1):
            if not ev.pv:
                continue
            uci = ev.pv[0]
            board = self.board.copy(stack=False)
            moves = []
            for token in ev.pv[:12]:
                try:
                    move = board.parse_uci(token)
                except ValueError:
                    break
                if not move:
                    break
                moves.append(f"{board.fullmove_number}. {board.san(move)}"
                             if board.turn else (f"{board.fullmove_number}... " if not moves else "") + board.san(move))
                board.push(move)
            rows.append({"rank": rank if rank <= len(top) else 0, "title": " ".join(moves),
                         "uci": uci, "pv": " ".join(ev.pv[:len(moves)]),
                         "played": uci == self.played, "chosen": uci == self.chosen,
                         "score": ev.label, "depth": ev.depth, "nodes": ev.nodes, "wdl": list(ev.wdl)})
        return rows


async def query(path, budget, targets, cache, stop, send):
    async with stockfish(Path(path), budget) as (engine, profile):
        if profile.key != cache.get("key"):
            cache = {}
        for target in targets:
            if stop.is_set():
                return
            top = cache.get(target.route)
            if not top:
                top = await candidates(engine, target.board, budget)
                send(profile, target.route, top)
            for key, move in target.extra(top):
                if not stop.is_set() and not cache.get(key):
                    send(profile, key, await candidates(engine, target.board, budget, move))


async def interruptible(operation, stop):
    task = asyncio.create_task(operation)
    while not task.done():
        if stop.is_set():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return
        await asyncio.wait({task}, timeout=0.05)
    await task


class Probe(QObject):
    changed = Signal()
    _result = Signal(int, object, str, object)
    _done = Signal(int, str)

    def __init__(self, library, runner, parent):
        super().__init__(parent)
        self.library = library
        self.runner = runner
        self._stop = Event()
        self._thread = None
        self._serial = 0
        self.game_id = 0
        self.targets = []
        self._batch = []
        self._profiles = []
        self.results = {}
        self.auto = library.setting("probe_auto", True)
        self.nodes = library.setting("probe_nodes", 30_000)
        self.busy = False
        self.error = ""
        self.name = ""
        self.cached = False
        self._timer = QTimer(self, interval=190, singleShot=True)
        self._timer.timeout.connect(self._launch)
        self._result.connect(self._receive)
        self._done.connect(self._finish)

    @Property("QVariantMap", notify=changed)
    def state(self):
        top = self.results.get(self.targets[0].route) if self.targets else None
        ev = top[0] if top else None
        checked = {}
        for ply, target in zip(self._batch, self.targets, strict=False):
            lines = self.results.get(target.route)
            if lines and all(key in self.results for key, _ in target.extra(lines)):
                checked[str(ply)] = lines[0].label
        return {
            "checked": checked, "batch": len(self._batch), "completed": len(checked),
            "profiles": self._profiles, "key": self.results.get("key", ""),
            "busy": self.busy, "cached": self.cached, "auto": self.auto, "error": self.error,
            "nodes": self.nodes, "name": self.name, "score": ev.label if ev else "",
            "wdl": list(ev.wdl) if ev else [], "depth": ev.depth if ev else 0,
            "lines": self.targets[0].rows(self.results) if self.targets else [],
            "previous": self.targets[1].rows(self.results) if not self._batch and len(self.targets) > 1 else [],
            "hasPrevious": not self._batch and len(self.targets) > 1,
        }

    def select(self, game_id, study):
        self.game_id = game_id
        self._batch = []
        self._profiles = []
        self.targets = []
        if study.active:
            if study.preview and study.preview.offset:
                board = study.board()
                self.targets.append(Target(board, route_key(board), "", ""))
                parent = board.copy()
                move = parent.pop()
                if study.preview.offset == 1:
                    self.targets.append(Target.at(study, study.index, move.uci()))
                else:
                    self.targets.append(Target(parent, route_key(parent), "", move.uci()))
            else:
                self.targets.append(Target.at(study, study.index))
            self._profiles = self.library.probe_profiles(game_id, self.targets[0].route)
            node = study.nodes[study.index]
            if node.parent >= 0 and len(self.targets) == 1:
                self.targets.append(Target.at(study, node.parent, node.frame.move.uci()))
        self._request()

    def check_losses(self, study, plies, nodes):
        self._batch = plies
        self._profiles = []
        self.targets = [Target.at(study, ply - 1) for ply in plies]
        self.limit(nodes)

    @Slot(int)
    def recall(self, index):
        if not 0 <= index < len(self._profiles):
            return
        self._cancel()
        self.error = ""
        item = self._profiles[index]
        self.nodes = item["budget"]["nodes"]
        self.name = item["name"]
        self.results = {}
        self._retrieve(item["key"])
        self.cached = True
        self.changed.emit()

    def _read_cache(self, budget):
        last = self.library.setting("probe_profile", {})
        if not last or last["path"] != self.runner.path:
            return False
        actual = signature(self.runner.path, last["identity"]["networks"])
        if actual and last["signature"] != actual:
            return False
        profile = Profile(**last["identity"], budget=budget)
        self.name = profile.name
        return self._retrieve(profile.key)

    def _retrieve(self, profile_key):
        self.results["key"] = profile_key
        complete = True
        for target in self.targets:
            top = self.library.probe(self.game_id, target.route, profile_key)
            if top:
                self.results[target.route] = top
            else:
                complete = False
            for key, _ in target.extra(top):
                lines = self.library.probe(self.game_id, key, profile_key)
                if lines:
                    self.results[key] = lines
                else:
                    complete = False
        return complete

    def _request(self, manual=False, force=False):
        self._cancel()
        self.error = self.name = ""
        self.results = {}
        self.cached = False
        if self.targets:
            self.budget = replace(self.runner.budget, nodes=self.nodes)
            self.cached = not force and self._read_cache(self.budget)
            current = self.targets[0]
            if terminal := terminal_eval(current.board):
                self.results[current.route] = [terminal]
            if not self.cached and (self.auto or manual):
                if not self.runner.path:
                    self.error = "Выберите Stockfish в настройках."
                else:
                    self.busy = True
                    self.runner.priority.set()
                    self._timer.start()
        self.changed.emit()

    @Slot(int)
    def limit(self, nodes):
        if 1000 <= nodes <= 10_000_000:
            self.nodes = nodes
            self.library.change(probe_nodes=nodes)
            self._request(manual=True)

    @Slot()
    def refresh(self):
        self._request(manual=True, force=True)

    @Slot(bool)
    def automatic(self, enabled):
        self.auto = enabled
        self.library.change(probe_auto=enabled)
        self._request()

    def _launch(self):
        if self._thread and self._thread.is_alive():
            self._timer.start()
            return
        self._stop = Event()
        self._path = self.runner.path
        self._thread = Thread(target=self._work, daemon=True, name="MultiPV", args=(
            self._serial, self._path, self.budget, list(self.targets), self.results.copy(), self._stop))
        self._thread.start()

    def _work(self, serial, path, budget, targets, cache, stop):
        def send(profile, key, lines):
            if not stop.is_set():
                self._result.emit(serial, profile, key, lines)
        error = ""
        try:
            asyncio.run(interruptible(query(path, budget, targets, cache, stop, send), stop))
        except TimeoutError:
            error = "Движок не ответил вовремя. Повторите поиск."
        except Exception as exc:  # noqa: BLE001 - report worker failures to the Qt event loop.
            error = f"Не удалось рассчитать позицию. {exc}"
        if not stop.is_set():
            self._done.emit(serial, error)

    @Slot(int, object, str, object)
    def _receive(self, serial, profile, key, lines):
        if serial != self._serial:
            return
        if self.results.get("key") != profile.key:
            self.results = {"key": profile.key}
        self.results[key] = lines
        self.name = profile.name
        identity = asdict(profile)
        identity.pop("budget")
        try:
            self.library.save_probe(self.game_id, key, profile, lines)
            if not self._batch and key == self.targets[0].route:
                self._profiles = self.library.probe_profiles(self.game_id, key)
            self.library.change(probe_profile={"path": self._path, "signature": signature(self._path, profile.networks),
                                               "identity": identity})
        except sqlite3.Error as exc:
            self.error = f"Результат не сохранён. {exc}"
        self.changed.emit()

    @Slot(int, str)
    def _finish(self, serial, error):
        if serial != self._serial:
            return
        self.runner.priority.clear()
        self.busy = False
        self.error = error or self.error
        self.changed.emit()

    def _cancel(self):
        self._timer.stop()
        self._stop.set()
        self._serial += 1
        self.busy = False
        self.runner.priority.clear()

    @Slot()
    def stop(self):
        self._cancel()
        self.changed.emit()

    def close(self):
        self._cancel()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
