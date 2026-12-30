"""Bridge the single background engine process and the main-thread SQLite connection."""

import asyncio
import shutil
import sqlite3
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path, PureWindowsPath
from threading import Event, Thread

from PySide6.QtCore import Property, QObject, Signal, Slot

from .delivery import binary_dir
from .engine import Budget, EngineError, Profile, analyse, signature
from .library import Library

BUNDLED_ENGINES = {
    "win32": ("stockfish-windows-x86-64-universal.exe", "stockfish-windows-x86-64.exe"),
    "darwin": ("stockfish-macos-universal",),
    "linux": ("stockfish-linux-x86-64-universal",),
}


def bundled_engine():
    root = binary_dir()
    names = BUNDLED_ENGINES.get(sys.platform, ())
    candidates = [folder / "stockfish" / filename for folder in (root, root / ".runtime")
                  for filename in names]
    return next((str(path) for path in candidates if path.is_file()), "")


def old_bundle(selected):
    # AppImage mount points change. Resolve the saved *kind*, never launch an old bundle.
    path = PureWindowsPath(selected)
    names = {name for files in BUNDLED_ENGINES.values() for name in files}
    return path.parent.name == "stockfish" and path.name in names


def detected_engine() -> str:
    if bundled := bundled_engine():
        return bundled
    candidates = [binary_dir() / ".runtime/usr/games/stockfish"]
    if sys.platform != "win32":
        candidates.extend(Path(p) for p in ("/usr/games/stockfish", "/opt/homebrew/bin/stockfish",
                                             "/usr/local/bin/stockfish"))
    for path in candidates:
        if path.is_file():
            return str(path)
    return shutil.which("stockfish") or ""


def restored_engine(selected: str | None) -> str:
    if not selected:
        return detected_engine()
    # A library can move between systems with a shared filesystem.
    name = PureWindowsPath(selected).name
    if any(name in files and platform != sys.platform for platform, files in BUNDLED_ENGINES.items()):
        return detected_engine()
    if name.startswith("stockfish-") and not Path(selected).is_file():
        return detected_engine() or selected
    return selected


@dataclass
class Job:
    serial: int
    path: str
    budget: Budget
    game_id: int = 0
    history: str = ""
    total: int = 0
    report_id: int = 0
    count: int = 0
    error: str = ""
    task_id: int = 0
    quiet: bool = False
    expected_key: str = ""
    saved: dict[str, int] = field(default_factory=dict)


class Runner(QObject):
    changed = Signal()
    settled = Signal(int, str, str)
    configured = Signal()
    reportStarted = Signal(int, int)
    positionReady = Signal(int, int, int, object)
    reportFinished = Signal(int, int)
    notice = Signal(str, bool)
    _event = Signal(int, str, object)

    def __init__(self, library: Library, parent=None, *, preferences=None):
        super().__init__(parent)
        self.library = library
        selected = library.setting("engine")
        self.preferences = preferences
        self.bundled = bundled_engine()
        self.pending_path = ""
        kind = library.setting("engine_kind", "")
        if kind == "bundled" or (selected and not kind and old_bundle(selected)):
            self.path = self.bundled
        elif selected and preferences and selected != preferences.values.get("trustedEngine"):
            self.path = ""
            self.pending_path = selected
        else:
            self.path = restored_engine(selected) if not preferences else (selected or self.bundled)
        self.engine_name = library.setting("engine_name", "") if self.path == selected else ""
        self.identity = library.setting("identity", {}) if self.path == selected else {}
        self.budget = Budget(**library.setting("budget", {}))
        self.priority = Event()
        self._serial = 0
        self._stop = Event()
        self._thread = None
        self.job = None
        self._event.connect(self._receive)

    @property
    def verified_key(self):
        stamp = signature(self.path, self.identity.get("networks", ()))
        if self.identity and stamp and stamp == self.library.setting("engine_signature", []):
            return Profile(**self.identity, budget=self.budget).key
        return ""

    @Property("QVariantMap", notify=changed)
    def state(self):
        j = self.job
        return {
            "path": self.path, "pendingPath": self.pending_path, "bundledPath": self.bundled,
            "builtin": bool(self.path and self.bundled == self.path),
            "name": self.engine_name, "budget": asdict(self.budget),
            "key": Profile(**self.identity, budget=self.budget).key if self.identity else "",
            "queued": bool(j and j.task_id), "busy": bool(j), "testing": bool(j and not j.game_id),
            "stopping": bool(j and self._stop.is_set()), "gameId": j.game_id if j else 0,
            "count": j.count if j else 0, "total": j.total if j else 0
        }

    def start(self, game_id, review):
        if not self.path:
            self.notice.emit("Выберите Stockfish в настройках.", True)
            return
        self._launch(self.path, self.budget, game_id, review)

    def verify_builtin(self):
        if self.bundled and not self.job and not self.verified_key:
            self._launch(self.bundled, self.budget)
            self.job.quiet = True

    @Slot(str)
    def verify(self, path):
        if not path.strip():
            self.notice.emit("Сначала выберите файл Stockfish.", True)
            return
        self._launch(str(Path(path.strip()).expanduser().absolute()), self.budget)

    @Slot(int, int, int)
    def setLimits(self, nodes, threads, memory):
        if self.job:
            return
        try:
            self.budget = Budget(nodes, threads, memory)
        except ValueError as exc:
            self.notice.emit(str(exc), True)
            return
        self.library.change(budget=asdict(self.budget))
        self.configured.emit()
        self.changed.emit()

    def task_path(self, path):
        if path == self.path and path:
            return path
        if self.bundled and old_bundle(path):
            return self.bundled
        if self.preferences and path != self.preferences.values.get("trustedEngine"):
            raise ValueError("Подтвердите свой движок в настройках и повторите задание.")
        return path

    def start_queued(self, task_id, game_id, review, path, budget, key):
        self._launch(path, budget, game_id, review, task_id, key)

    def _launch(self, path, budget, game_id=0, review=None, task_id=0, expected_key=""):
        if self.job:
            self.notice.emit("Сначала завершите текущую задачу.", True)
            return
        self._serial += 1
        self._stop = Event()
        self.job = Job(self._serial, path, budget, game_id, task_id=task_id, expected_key=expected_key)
        completed = {}
        if review:
            self.job.history = review.history
            self.job.total = review.length + 1
            completed = self.library.completed(game_id, review.history, review.frames)
            self.job.saved = {key: len(rows) for key, rows in completed.items()}
        self._thread = Thread(target=self._work, daemon=True, name="Stockfish",
                              args=(self._serial, path, budget, review.game if review else None,
                                    completed, self._stop))
        self.changed.emit()
        self._thread.start()

    def _work(self, serial, path, budget, game, completed, stop):
        def send(key, data):
            if serial == self._serial:
                self._event.emit(serial, key, data)

        try:
            status = asyncio.run(analyse(Path(path), budget, game, completed, stop, send, self.priority))
        except EngineError as exc:
            send("error", str(exc))
        except Exception as exc:  # noqa: BLE001 - report worker failures to the Qt event loop.
            send("error", f"Ошибка анализа. {exc}")
        else:
            send("finished", status)

    @Slot(int, str, object)
    def _receive(self, serial, event, data):
        job = self.job
        if serial != self._serial or not job or job.serial != serial:
            return
        try:
            if event == "profile":
                self._opened(job, data)
            elif event == "position" and not job.error:
                ply, ev = data
                self.library.save_position(job.report_id, ply, ev)
                job.count += 1
                self.positionReady.emit(job.game_id, job.report_id, ply, ev)
            elif event in ("error", "finished"):
                self._finish(job, data, event == "error")
        except sqlite3.Error as exc:
            job.error = f"Не удалось сохранить отчёт. {exc}"
            self._stop.set()
            if event in ("error", "finished"):
                self.job = None
                self.settled.emit(job.task_id, "failed", job.error)
                self.notice.emit(job.error, True)
        self.changed.emit()

    def _opened(self, job, profile):
        if job.expected_key and job.expected_key != profile.key:
            job.error = "Сборка Stockfish изменилась. Повторите задание с текущим движком."
            self._stop.set()
            return
        if not job.task_id or job.path == self.path:
            self.engine_name, self.path = profile.name, job.path
            self.identity = asdict(profile)
            self.identity.pop("budget")
            self.pending_path = ""
            mode = "bundled" if job.path == self.bundled else "custom"
            if mode == "custom" and self.preferences and self.preferences.values.get("trustedEngine") != job.path:
                try:
                    self.preferences.change(trustedEngine=job.path)
                except OSError:
                    self.notice.emit("Не удалось запомнить свой движок. Подтвердите его при следующем запуске.", True)
            self.library.change(engine=job.path, engine_kind=mode, engine_name=profile.name, identity=self.identity,
                                engine_signature=signature(job.path, profile.networks))
            if not job.game_id:
                self.configured.emit()
        if job.game_id:
            job.report_id = self.library.begin_report(job.game_id, job.history, profile, job.total)
            job.count = job.saved.get(profile.key, 0)
            self.reportStarted.emit(job.game_id, job.report_id)

    def _finish(self, job, result, failed):
        if job.report_id and job.count == job.total:
            self.library.finish_report(job.report_id)
        self.job = None
        if job.report_id:
            self.reportFinished.emit(job.game_id, job.report_id)
        if job.error or failed:
            self.settled.emit(job.task_id, "failed", job.error or result)
            if not job.task_id:
                self.notice.emit(job.error or result, True)
            return
        self.settled.emit(job.task_id, result, "")
        if job.task_id or (job.quiet and result == "verified"):
            return
        messages = {
            "verified": self.engine_name + " готов к работе.",
            "cached": "Открыт сохранённый отчёт с этими параметрами.",
            "complete": "Разбор завершён. Отчёт сохранён на устройстве.",
            "stopped": "Поиск остановлен. Рассчитанные позиции сохранены." if job.game_id else "Проверка остановлена.",
            "incomplete": "Для части позиций нет полной оценки. Повторите поиск."
        }
        self.notice.emit(messages[result], result == "incomplete")

    @Slot()
    def stop(self):
        self._stop.set()
        self.changed.emit()

    def close(self):
        self._stop.set()
        self._serial += 1
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
