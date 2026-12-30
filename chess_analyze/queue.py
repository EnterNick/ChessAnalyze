"""Persistent FIFO analysis. Each job keeps the engine and budget it was given."""

import json
import sqlite3
from dataclasses import asdict

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .accounts import PLATFORMS
from .engine import Budget
from .game import parse_pgn
from .review import Review


class AnalysisQueue(QObject):
    changed = Signal()
    notice = Signal(str, bool)

    def __init__(self, library, runner, parent):
        super().__init__(parent)
        self.library = library
        self.db = library.db
        self.runner = runner
        self.paused = True
        self.deferred = False
        self._timer = QTimer(self, singleShot=True, interval=20)
        self._timer.timeout.connect(self._pump)
        self._rows = []
        self._counts = {}
        # A previous process may have exited in the middle of any ply.
        with self.db:
            self.db.execute("UPDATE tasks SET state='pending' WHERE state='running'")
        self.runner.reportStarted.connect(self._started)
        self.runner.settled.connect(self._finished)
        self.reload()

    def reload(self):
        rows = self.db.execute("""
            SELECT t.*, g.white, g.black, g.platform, r.total,
                (SELECT count(*) FROM positions p WHERE p.report_id=t.report_id) AS saved
            FROM tasks t JOIN games g ON g.id=t.game_id
            LEFT JOIN reports r ON r.id=t.report_id
            ORDER BY CASE t.state WHEN 'running' THEN 0 WHEN 'pending' THEN 1
                     WHEN 'failed' THEN 2 ELSE 3 END, t.id""")
        self._rows = []
        self._counts = {"pending": 0, "running": 0, "done": 0, "failed": 0}
        for row in rows:
            self._counts[row["state"]] += 1
            self._rows.append({"gameId": row["game_id"], "site": PLATFORMS[row["platform"]],
                               "title": f'{row["white"]} — {row["black"]}',
                               "id": row["id"], "state": row["state"], "detail": row["detail"],
                               "saved": row["saved"], "total": row["total"] or 0,
                               "budget": json.loads(row["budget"])})
        self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        return {**self._counts, "paused": self.paused, "deferred": self.deferred, "items": self._rows,
                "total": len(self._rows), "remaining": self._counts["pending"] + self._counts["running"]}

    def enqueue(self, game_ids):
        if not self.runner.path:
            self.notice.emit("Сначала выберите Stockfish в настройках.", True)
            return
        path = self.runner.path
        budget = json.dumps(asdict(self.runner.budget))
        key = self.runner.verified_key
        with self.db:
            self.db.executemany("""
                INSERT INTO tasks(game_id,path,budget,state,profile_key)
                SELECT id,?,?,'pending',? FROM games WHERE id=? AND source!='demo'
                ON CONFLICT(game_id) DO UPDATE SET state='pending', path=excluded.path,
                    budget=excluded.budget, detail='', report_id=NULL, profile_key=excluded.profile_key
                WHERE tasks.state IN ('done','failed')""",
                                ((path, budget, key, i) for i in dict.fromkeys(game_ids)))
        self.resume()

    @Slot()
    def pause(self):
        self.paused = True
        self._timer.stop()
        if self.runner.job and self.runner.job.task_id:
            self.runner.stop()
        self.changed.emit()

    def defer(self, enabled):
        """Hold the next job while letting the current report commit normally."""
        self.deferred = enabled
        if enabled:
            self._timer.stop()
        elif not self.paused:
            self._timer.start()
        self.changed.emit()

    @Slot()
    def resume(self):
        self.paused = False
        self.reload()
        self._timer.start()

    @Slot()
    def retry(self):
        if not self.runner.path:
            self.notice.emit("Выберите Stockfish в настройках.", True)
            return
        with self.db:
            self.db.execute("""UPDATE tasks SET state='pending', detail='', path=?,
                            profile_key='', report_id=NULL WHERE state='failed'""", (self.runner.path,))
        self.resume()

    @Slot(int)
    def discard(self, task_id):
        with self.db:
            self.db.execute("DELETE FROM tasks WHERE id=? AND state!='running'", (task_id,))
        self.reload()

    @Slot()
    def clearDone(self):
        with self.db:
            self.db.execute("DELETE FROM tasks WHERE state='done'")
        self.reload()

    def _set(self, task_id, status, detail=""):
        with self.db:
            self.db.execute("UPDATE tasks SET state=?,detail=? WHERE id=?", (status, detail, task_id))

    def _pump(self):
        if self.paused or self.deferred or self.runner.job:
            return
        try:
            row = self.db.execute("SELECT * FROM tasks WHERE state='pending' ORDER BY id LIMIT 1").fetchone()
            if not row:
                self.paused = True
                self.reload()
                self.notice.emit(f'Очередь завершена. Готово — {self._counts["done"]}, '
                                 f'ошибок — {self._counts["failed"]}.', bool(self._counts["failed"]))
                return
            try:
                entry = self.library.get_game(row["game_id"])
                review = Review(parse_pgn(entry.pgn))
                budget = Budget(**json.loads(row["budget"]))
                path = self.runner.task_path(row["path"])
                self._set(row["id"], "running")
                self.runner.start_queued(row["id"], row["game_id"], review, path, budget, row["profile_key"])
            except (ValueError, KeyError, OSError) as exc:
                self._set(row["id"], "failed", str(exc))
                self._timer.start()
            self.reload()
        except sqlite3.Error as exc:
            self.pause()
            self.notice.emit(f"Не удалось сохранить очередь. {exc}", True)

    @Slot(int, int)
    def _started(self, game_id, report_id):
        job = self.runner.job
        if not job or not job.task_id:
            return
        with self.db:
            self.db.execute("""UPDATE tasks SET report_id=?,profile_key=(
                    SELECT profile_key FROM reports WHERE id=?) WHERE id=? AND game_id=?""",
                            (report_id, report_id, job.task_id, game_id))
        self.reload()

    @Slot(int, str, str)
    def _finished(self, task_id, result, detail):
        if task_id:
            if result == "stopped":
                self._set(task_id, "pending")
                self.paused = True
            elif result in ("complete", "cached"):
                self._set(task_id, "done", "Из кэша" if result == "cached" else "")
            else:
                self._set(task_id, "failed", detail or "Получены не все оценки.")
            self.reload()
        if not self.paused and not self.deferred:
            self._timer.start()

    def close(self):
        self.pause()
        with self.db:
            self.db.execute("UPDATE tasks SET state='pending' WHERE state='running'")
