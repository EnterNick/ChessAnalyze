"""Preview multiple games before committing them to the local library."""

import sqlite3
from threading import Event, Thread

from PySide6.QtCore import Property, QObject, Signal, Slot

from .importer import read_batch


class ImportManager(QObject):
    changed = Signal()
    ready = Signal()
    committed = Signal(int)
    notice = Signal(str, bool)
    _response = Signal(int, object)

    def __init__(self, library, parent):
        super().__init__(parent)
        self.library = library
        self.batch = None
        self.busy = False
        self._stop = Event()
        self._serial = 0
        self._response.connect(self._receive)

    @Property("QVariantMap", notify=changed)
    def state(self):
        batch = self.batch
        return {"busy": self.busy, "total": batch.size if batch else 0,
                "fresh": len(batch.games) if batch else 0, "issues": batch.issues if batch else [],
                "skipped": batch.skipped if batch else 0, "duplicates": batch.duplicates if batch else 0}

    def prepare(self, text):
        self.cancel()
        self._stop = Event()
        self.busy = True
        self.changed.emit()
        known = self.library.aliases()
        self.ready.emit()
        Thread(target=self._read, args=(self._serial, text, known, self._stop),
               daemon=True, name="PGN").start()

    def _read(self, serial, text, known, stop):
        try:
            result = read_batch(text, known, stop)
        except Exception as exc:  # noqa: BLE001 - report worker failures to the Qt event loop.
            result = exc
        if not stop.is_set():
            self._response.emit(serial, result)

    @Slot(int, object)
    def _receive(self, serial, batch):
        if serial != self._serial:
            return
        self.busy = False
        if isinstance(batch, Exception):
            self.notice.emit(str(batch), True)
        else:
            try:
                batch.verify_aliases(self.library)
                self.batch = batch
            except sqlite3.Error as exc:
                self.notice.emit(f"Не удалось проверить совпадения. {exc}", True)
        self.changed.emit()

    @Slot()
    def commit(self):
        if not self.batch or self.busy:
            return
        try:
            ids = self.library.add_games(self.batch.games)
        except (ValueError, sqlite3.Error) as exc:
            self.notice.emit(f"Не удалось сохранить партии. {exc}", True)
            return
        self.cancel()
        if ids:
            self.committed.emit(ids[0])
            self.notice.emit(f"Добавлено партий в библиотеку — {len(ids)}.", False)

    @Slot()
    def cancel(self):
        self._serial += 1
        self._stop.set()
        self.busy = False
        self.batch = None
        self.changed.emit()
