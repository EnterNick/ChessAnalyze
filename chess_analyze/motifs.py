"""On-demand evidence for personal examples, outside the main library index."""

import json
import sqlite3
import time
from contextlib import closing
from threading import Event, Thread

import chess
from PySide6.QtCore import QObject, Signal, Slot

from .check_store import check_rows
from .checks import assess
from .engine import Evaluation
from .explanations import explain
from .grading import ERRORS, PROVISIONAL

CHANGED = "Данные отчёта изменились. Обновите статистику."
SCAN_ERRORS = (ValueError, KeyError, TypeError, IndexError, AttributeError, sqlite3.Error)


def read_evidence(db, source):
    """Verify the report snapshot and read either a move's pair or the entire game."""
    record = source.sample.record
    row = db.execute("""SELECT total,profile_key,(SELECT count(*) FROM positions WHERE report_id=r.id)
                        FROM reports r WHERE id=? AND game_id=? AND history=? AND status='complete'""",
                     (record.report_id, source.game_id, record.line.history)).fetchone()
    if (not row or row[0] != len(record.scores) or row[0] != row[2]
            or record.profile_key and row[1] != record.profile_key):
        raise ValueError(CHANGED)
    start, end = (source.ply - 1, source.ply) if source.ply else (0, row[0] - 1)
    raw = dict(db.execute("""SELECT ply,evaluation FROM positions
                            WHERE report_id=? AND ply BETWEEN ? AND ?""", (record.report_id, start, end)))
    if len(raw) != end - start + 1 or any(not record.matches(ply, item) for ply, item in raw.items()):
        raise ValueError(CHANGED)
    if record.check_revision is not None and record.check_revision != hash(check_rows(db, record.report_id)):
        raise ValueError(CHANGED)
    return raw


def scan(db, sources, stop, progress=None):
    """Use only the original full reports. Do not mix in interactive searches."""
    result = {}
    for done, source in enumerate(sources, 1):
        if stop.is_set():
            return {}
        sample = source.sample
        record = sample.record
        if not record.report_id:
            continue
        raw = read_evidence(db, source)
        board = chess.Board(record.line.initial_fen)
        for ply, point in enumerate(record.line.points, 1):
            if stop.is_set():
                return {}
            move = chess.Move.from_uci(point.uci)
            score = record.scores[ply]
            if point.turn == sample.side and (score.category in ERRORS or score.category in PROVISIONAL
                                               or score.mate or score.terminal):
                before = Evaluation.from_dict(json.loads(raw[ply - 1]))
                after = Evaluation.from_dict(json.loads(raw[ply]))
                decision = assess(board, move, before, after, rules=record.rules,
                                  checks=record.checks.get(ply, ()))
                if decision.result.category != score.category:
                    raise ValueError(CHANGED)
                fact = explain(board, move, decision.effective.before, decision.effective.after, decision.result)
                # An empty motif is a checked move with no proven reply event.
                if fact.motif or score.category in ERRORS:
                    result[sample.game.id, ply] = fact.motif
            board.push(move)
        if progress:
            progress(done)
    return result


class MotifIndex(QObject):
    ready = Signal()
    progressChanged = Signal()
    _progress = Signal(object, int)
    _result = Signal(object, object, str)

    def __init__(self, parent, library):
        super().__init__(parent)
        self.library = library
        self._result.connect(self._receive)
        self._progress.connect(self._advance)
        self._stop = None
        self.reset()

    def reset(self):
        if self._stop is not None:
            self._stop.set()
        self._stop = None
        self.busy = False
        self.cancelled = False
        self.done = self.total = 0
        self.values = {}
        self.error = ""

    def cancel(self):
        if self.busy:
            self._stop.set()
            self.busy = False
            self.cancelled = True
            self.ready.emit()

    def stale(self):
        if self._stop is None:
            self._stop = Event()
        self._stop.set()
        self.busy = self.cancelled = False
        self.values = {}
        self.error = CHANGED
        self.ready.emit()

    def ensure(self, sources):
        if self._stop is not None:
            return
        self._stop = Event()
        sources = [source for source in sources if source.sample.record.report_id]
        self.total = len(sources)
        if not sources:
            return
        if self.library.path is None:
            try:
                self.values = scan(self.library.db, sources, self._stop)
                self.done = self.total
            except SCAN_ERRORS:
                self.error = CHANGED
            return
        self.busy = True
        Thread(target=self._read, name="Move explanations", daemon=True,
               args=(self.library.path, sources, self._stop)).start()

    def _read(self, path, sources, stop):
        next_update = 0.0

        def progress(done):
            nonlocal next_update
            now = time.monotonic()
            if now >= next_update and not stop.is_set():
                self._progress.emit(stop, done)
                next_update = now + 0.1

        data, error = {}, ""
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                # Each report is checked against its snapshot. Release the read
                # lock before replay so a filter write can cancel us immediately.
                data = scan(db, sources, stop, progress)
        except SCAN_ERRORS:
            error = CHANGED
        if not stop.is_set():
            self._result.emit(stop, data, error)

    @Slot(object, int)
    def _advance(self, stop, done):
        if self._stop is stop and self.busy:
            self.done = done
            self.progressChanged.emit()

    @Slot(object, object, str)
    def _receive(self, stop, data, error):
        if self._stop is stop and not stop.is_set():
            self.busy = False
            if not error:
                self.done = self.total
            self.values = data
            self.error = error
            self.ready.emit()
