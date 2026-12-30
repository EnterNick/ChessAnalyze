"""Library selection, recovery and preferences that stay outside imported databases."""

import json
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import Property, QLockFile, QObject, QUrl, Signal, Slot

from .library import SCHEMA_VERSION, Library, copy_database
from .localfiles import atomic_file

FILENAME = "library.sqlite3"
BUSY = "Эта библиотека уже открыта. Закройте другое окно ChessAnalyze и повторите."
ERRORS = (OSError, sqlite3.Error, ValueError)


class Preferences:
    """Small per-user file, written atomically. No engine paths or URLs from a backup."""

    def __init__(self, path):
        self.path = path
        self.values = {}
        if path is not None and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise TypeError()
                self.values = data
            except (ValueError, TypeError, RecursionError) as exc:
                raise ValueError("Повреждён файл настроек. Выберите папку с библиотекой.") from exc

    def change(self, **fields):
        data = {**self.values, **fields}
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with atomic_file(self.path) as out:
            out.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        self.values = data


def stamp(path):
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).astimezone().strftime("%d.%m.%Y  %H:%M")


def _connect(path, *, exclusive=False, snapshot=False):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("Не найден файл библиотеки ChessAnalyze или он пуст.")
    # A standalone backup has no live WAL. Immutable mode avoids writing -wal/-shm next to it.
    if snapshot and any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise ValueError("Выберите отдельную резервную копию. Действующую библиотеку можно открыть из папки.")
    # WAL may need a temporary shared-memory file even for an exclusive read.
    mode = "rw" if exclusive else "ro"
    url = path.resolve().as_uri() + "?mode=" + mode + ("&immutable=1" if snapshot else "")
    db = sqlite3.connect(url, uri=True, timeout=0.25)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        if exclusive:
            # 1.8 knows nothing about QLockFile, but its WAL connection holds a shared lock.
            db.execute("PRAGMA locking_mode=EXCLUSIVE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ValueError("Эта библиотека создана в более новой версии ChessAnalyze. Обновите программу.")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        columns = {r[1] for r in db.execute("PRAGMA table_info(games)")}
        if (not {"games", "settings", "reports", "positions"} <= tables
                or not {"id", "source", "pgn", "white", "black"} <= columns
                or db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone()):
            raise ValueError("Это не библиотека ChessAnalyze. Выберите другую папку или копию.")
        if snapshot and (db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                         or db.execute("PRAGMA foreign_key_check").fetchone()):
            raise ValueError("Копия не прошла проверку целостности.")
    except Exception as exc:
        db.close()
        if isinstance(exc, sqlite3.OperationalError) and getattr(exc, "sqlite_errorcode", None) in (
                sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ValueError(BUSY) from exc
        raise
    return db


def details(path, *, snapshot=False, exclusive=False):
    with closing(_connect(path, snapshot=snapshot, exclusive=exclusive)) as db:
        count = db.execute("SELECT count(*) FROM games WHERE source!='demo'").fetchone()[0]
        return {"path": str(path), "games": count, "date": stamp(path), "snapshot": snapshot,
                "schema": db.execute("PRAGMA user_version").fetchone()[0]}


def restore(path, destination):
    """Create a fresh sibling directory. Never replace a live DB, its WAL or an older recovery."""
    with closing(_connect(path, snapshot=True)) as source:
        destination.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(destination).free < path.stat().st_size * 2:
            raise ValueError("Недостаточно места для восстановления копии.")
        prefix = time.strftime("ChessAnalyze-%Y%m%d-%H%M%S-")
        folder = Path(tempfile.mkdtemp(dir=destination, prefix=prefix))
        try:
            copy_database(source, folder / FILENAME)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return folder


def open_library(directory, *, allow_new=False):
    path = directory / FILENAME
    if not allow_new and not path.is_file():
        raise ValueError("Файл библиотеки не найден. Проверьте подключение диска или выберите другую папку.")
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / ".chessanalyze.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if lock.error() == QLockFile.LockError.LockFailedError:
            raise ValueError(BUSY)
        raise ValueError("Не удалось заблокировать библиотеку. Проверьте права на запись в папку.")
    try:
        if path.exists():
            details(path, exclusive=True)
        elif not allow_new or any(Path(str(path) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
            raise ValueError("Отсутствует основной файл библиотеки. Восстановите её из копии.")
        library = Library(path)
        library.lock = lock
        return library
    except Exception:
        lock.unlock()
        raise


class Libraries(QObject):
    changed = Signal()
    requested = Signal()

    def __init__(self, directory, preferences, *, standard=None, explicit=False):
        super().__init__()
        self.directory = directory
        self.standard = standard or directory
        self.preferences = preferences
        self.explicit = explicit
        self.desktop = None
        self.next_directory = None
        self._selection = {}
        self._error = ""
        self._recent = []
        self._backups = []

    def attach(self, desktop):
        self.desktop = desktop
        if not self.explicit:
            known = self.recent_paths()
            current = str(self.directory)
            paths = [current] + [path for path in known if path != current]
            if paths[:6] != known or self.preferences.values.get("directory") != current:
                self.preferences.change(directory=current, recent=paths[:6])

    def recent_paths(self):
        values = self.preferences.values.get("recent", [])
        return [s for s in values if isinstance(s, str) and Path(s).is_absolute()] if isinstance(values, list) else []

    @Slot()
    def refresh(self):
        self._selection = {}
        self._error = ""
        self._backups = []
        self._recent = []
        try:
            path = self.directory
            files = sorted(path.glob("library.*-*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)
            self._backups = [{"path": str(p), "date": stamp(p), "name": p.name} for p in files[:8]]
        except OSError:
            self._error = "Не удалось показать копии. Выберите файл вручную."
        for item in dict.fromkeys([str(self.standard), *self.recent_paths()]):
            if item == str(self.directory):
                continue
            try:
                self._recent.append(details(Path(item) / FILENAME))
            except ERRORS:
                continue
        self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        games = 0
        if self.desktop is not None:
            games = self.desktop.library.db.execute("SELECT count(*) FROM games WHERE source!='demo'").fetchone()[0]
        return {"path": str(self.directory), "count": games, "preview": self._selection,
                "destination": str(self.standard.parent), "backups": self._backups, "recent": self._recent,
                "explicit": self.explicit, "error": self._error}

    @Slot(QUrl, bool)
    def inspect(self, url, snapshot):
        if not url.isLocalFile():
            self._error = "Выберите локальный файл или папку."
            self.changed.emit()
            return
        path = Path(url.toLocalFile()).resolve()
        self.select(str(path if snapshot else path / FILENAME), snapshot)

    @Slot(str, bool)
    def select(self, filename, snapshot):
        self._selection = {}
        self._error = ""
        try:
            path = Path(filename).resolve()
            if self.desktop is not None and path == self.desktop.library.path.resolve():
                raise ValueError("Эта библиотека уже открыта.")
            self._selection = details(path, snapshot=snapshot, exclusive=not snapshot)
        except ERRORS as exc:
            self._error = str(exc)
        self.changed.emit()

    @Slot()
    def confirm(self):
        if not self._selection:
            return
        try:
            if self.desktop and (self.desktop.in_progress or self.desktop.updates.busy):
                raise ValueError("Завершите анализ, импорт и загрузки перед сменой библиотеки.")
            path = Path(self._selection["path"])
            snapshot = self._selection["snapshot"]
            if self._selection != details(path, snapshot=snapshot, exclusive=not snapshot):
                raise ValueError("Содержимое изменилось. Выберите файл ещё раз.")
            self.next_directory = restore(path, self.standard.parent) if snapshot else path.parent
            self.requested.emit()
        except ERRORS as exc:
            self._error = str(exc)
            self.changed.emit()

    @Slot()
    def retry(self):
        self.next_directory = self.directory
        self.requested.emit()
