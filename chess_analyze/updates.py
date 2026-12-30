"""Qt-facing update state. Only the GUI thread coordinates a clean shutdown."""

import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot

from . import __version__, delivery
from .releases import MANAGED, RELEASES, Cancelled, GitHub, ReleaseError, order

LABELS = {"linux": "AppImage", "win": "Установка Windows", "osx": "Приложение macOS",
          "deb": "Пакет Ubuntu", "linux-archive": "Архив Linux", "win-archive": "Архив Windows",
          "dmg": "Тестовая сборка macOS", "source": "Исходный код"}


class Updates(QObject):
    changed = Signal()
    requested = Signal()
    _result = Signal(str, object)
    _progress = Signal(int)

    def __init__(self, desktop, preferences, cache, provider=None):
        super().__init__(desktop)
        self.desktop = desktop
        self.preferences = preferences
        self.cache = cache
        self.target = delivery.distribution()
        self.provider = provider or GitHub()
        self.phase = "idle"
        self.message = ""
        self.error = False
        self.banner = False
        self.progress = 0
        self.release = None
        self.installation = None
        self._local = None
        self._background = False
        self._downloaded = None
        self._stopped = Event()
        self._closed = False
        self._running = False
        self._schedule = QTimer(self, singleShot=True)
        self._schedule.timeout.connect(self._automatic)
        self._wait = QTimer(self, interval=300)
        self._wait.timeout.connect(self._try_install)
        self._result.connect(self._received)
        self._progress.connect(self._advance)
        desktop.runner.settled.connect(self._settled)
        self.blocked = False

    @property
    def busy(self):
        return self._running or self.phase in ("waiting", "preparing", "restarting")

    @property
    def beta(self):
        return self.preferences.values.get("beta") is True

    @Property("QVariantMap", notify=changed)
    def state(self):
        prefs = self.preferences.values
        when = prefs.get("checked", 0)
        checked = datetime.fromtimestamp(when, UTC).astimezone().strftime("%d.%m.%Y  %H:%M") if type(when) is int and 0 < when < 2**32 else ""
        release = self.release
        return {"phase": self.phase, "busy": self.busy, "message": self.message,
                "error": self.error, "label": LABELS.get(self.target, "Другая платформа"),
                "managed": self.target in MANAGED, "banner": self.banner, "checked": checked,
                "automatic": prefs.get("automatic") is True, "download": prefs.get("download") is True,
                "beta": self.beta, "progress": self.progress, "history": RELEASES,
                "page": release.page if release else RELEASES, "version": release.version if release else "",
                "notes": list(release.notes) if release else [], "file": release.filename if release else "",
                "size": f"{release.size / (1024 ** 2):.1f} МиБ" if release else ""}

    def _set(self, phase, message="", error=False):
        self.phase, self.message, self.error = phase, message, error
        self.changed.emit()

    def _save(self, **fields):
        try:
            self.preferences.change(**fields)
        except OSError:
            self._set(self.phase, "Не удалось сохранить параметры обновлений.", True)
            return False
        return True

    @Slot(str, bool)
    def option(self, name, value):
        if self.busy or name not in ("automatic", "download", "beta"):
            return
        if not self._save(**{name: value}):
            return
        if name == "automatic":
            if value:
                self._schedule.start(5000)
            else:
                self._schedule.stop()
        if name == "beta":
            self._downloaded = self.release = self._local = None
            self.banner = False
            self._set("idle")
        else:
            self.changed.emit()

    @Slot()
    def start(self):
        if not self.busy and not self._closed and self.phase == "idle":
            self._receipt()
            self._background = True
            self._launch("resuming", lambda: delivery.cached(self.cache, self.target, self.beta))

    def _receipt(self):
        record = self.preferences.values.get("pendingUpdate")
        if not isinstance(record, dict) or record.get("target") != self.target:
            return
        try:
            applied = order(__version__) >= order(record.get("version"))
            self.preferences.change(pendingUpdate=None)
        except (ReleaseError, OSError):
            return
        if applied:
            self.desktop.notice.emit(f"ChessAnalyze обновлён до {__version__}.", False)
        else:
            self.desktop.notice.emit("Обновление не завершено. Откройте настройки обновлений и повторите.", True)

    def _no_offer(self, message, error=False):
        if self._downloaded:
            self.release = self._downloaded
            self._set("ready", message + " Скачанное обновление по-прежнему доступно.", error)
        else:
            self._set("idle", message, error)

    def _automatic(self):
        prefs = self.preferences.values
        if self._closed or prefs.get("automatic") is not True:
            return
        self._schedule.start(3600 * 1000)
        if self.busy or self.phase == "ready":
            return
        last = prefs.get("attempt", 0)
        if type(last) is not int or not 0 <= time.time() - last < 86400:
            self._background = True
            self._check()

    @Slot()
    def check(self):
        if not self.busy:
            self._background = False
            self._check()

    def _check(self):
        if self.target not in LABELS:
            self._set("idle", "Для этой платформы нет готовой сборки.", True)
            return
        if not self._save(attempt=int(time.time())):
            return
        self._local = None
        self.release = None
        self.banner = False
        beta = self.beta
        self._launch("checking", lambda: self.provider.check(self.target, beta, __version__))

    @Slot(QUrl)
    def inspect(self, url):
        if self.busy or not url.isLocalFile():
            return
        path = Path(url.toLocalFile())
        self._background = self.banner = False
        self.release = None
        self._local = path.parent
        self._launch("reading", lambda: delivery.local_release(path, self.target))

    @Slot()
    def download(self):
        if self.busy or self.phase != "available" or not self.release or self.target not in MANAGED:
            return
        self.progress = 0
        self._launch("loading", lambda: delivery.stage(self.cache, self.release, self.provider, self._local,
                                                       self._progress.emit, self._stopped))

    @Slot()
    def later(self):
        if self.phase in ("waiting", "preparing"):
            return
        self.banner = False
        self.changed.emit()

    @Slot()
    def cancel(self):
        if self.phase == "loading":
            self._stopped.set()
        elif self.phase == "waiting":
            self._abort("Установка отложена.")

    def _launch(self, phase, work):
        self._stopped = Event()
        self._running = True
        self._set(phase)
        Thread(target=self._worker, args=(phase, work), name="ChessAnalyze update", daemon=True).start()

    def _worker(self, phase, work):
        try:
            result = work()
        except Exception as exc:  # noqa: BLE001 - marshal worker errors to the GUI thread.
            result = exc
        if not self._closed:
            self._result.emit(phase, result)

    @Slot(int)
    def _advance(self, value):
        if not self._closed and value != self.progress:
            self.progress = value
            self.changed.emit()

    @Slot(str, object)
    def _received(self, phase, result):
        self._running = False
        if self._closed:
            return
        if self.phase != phase:
            self.changed.emit()
            return
        if isinstance(result, Exception):
            if isinstance(result, Cancelled):
                self._set("available", "Загрузка отменена.")
                return
            if isinstance(result, ReleaseError):
                reason = str(result)
            elif phase == "checking":
                reason = "Не удалось подключиться к GitHub. Проверьте соединение и повторите."
            elif phase == "loading":
                reason = "Загрузка прервалась. Проверьте сеть и свободное место."
            elif phase == "reading":
                reason = "Не удалось прочитать выпуск. Нужны updates.json и updates.json.sig."
            else:
                reason = "Не удалось проверить пакет обновления. Загрузите его ещё раз."
            if phase == "preparing":
                self._downloaded = None
                self._abort(reason, error=True)
            elif phase == "loading":
                self._set("available", reason, True)
            else:
                self._no_offer(reason, True)
                if phase == "resuming":
                    self._automatic()
            return
        if phase == "preparing":
            self.installation = result
            self._try_install()
            return
        if phase == "loading":
            self._ready()
            return
        if phase == "resuming" and not result:
            self._set("idle")
            self._automatic()
            return
        if phase == "checking":
            version, result = result
            if not self._save(checked=int(time.time())):
                self._no_offer(self.message, True)
                return
            if not result:
                if self._downloaded:
                    self._no_offer("На GitHub нет более свежего выпуска.")
                else:
                    self._set("idle", "Установлена последняя версия." if version else
                              "На GitHub пока нет опубликованных выпусков этого канала.")
                return
        self._offer(result, phase == "resuming")

    def _offer(self, release, cached):
        if order(release.version) <= order(__version__):
            self._no_offer("Эта или более новая версия уже установлена.")
            return
        if "-" in release.version and not self.beta:
            self._no_offer("Для предварительных выпусков включите бета-канал.", True)
            return
        key = "seenBeta" if self.beta else "seenStable"
        try:
            seen = order(self.preferences.values.get(key, __version__))
        except ReleaseError:
            seen = order(__version__)
        if order(release.version) < seen:
            self._no_offer("Уже найден более новый подписанный выпуск. Установка отменена.", True)
            return
        if not self._save(**{key: release.version}):
            self._no_offer(self.message, True)
            return
        self.release = release
        self.banner = self._background
        if cached or release == self._downloaded:
            self._ready()
        else:
            self._downloaded = None
            self._set("available")
            if self._background and self.preferences.values.get("download") is True:
                self.download()

    def _ready(self):
        self._downloaded = self.release
        self.progress = 100
        self._set("ready", "Подпись и файл проверены. Можно перезапустить приложение.")

    @Slot(bool)
    def blockRestart(self, value):
        self.blocked = value

    @Slot()
    def install(self):
        if self.phase != "ready" or self.busy or not self.release or self.target not in MANAGED:
            return
        self.desktop.queue.defer(True)
        self.banner = True
        self._set("waiting", "Дождёмся завершения текущей работы и сохраним очередь.")
        self._wait.start()

    @Slot(int, str, str)
    def _settled(self, _task, result, detail):
        if self.phase in ("waiting", "preparing") and result not in ("complete", "verified", "cached"):
            self._abort(detail or "Разбор прерван. Перезапуск отложен.", error=True)

    def _abort(self, message, error=False):
        self._wait.stop()
        self.desktop.queue.defer(False)
        self.installation = None
        self._set("ready" if self._downloaded else "available", message, error)

    def _try_install(self):
        if self._closed or self._running or self.blocked or self.desktop.in_progress:
            return
        if self.phase == "waiting":
            self._launch("preparing", lambda: delivery.prepare(self.cache, self.release))
            return
        if self.phase != "preparing" or self.installation is None:
            return
        self._wait.stop()
        try:
            self.desktop.save_session()
            self.desktop.library.backup("before-" + self.release.version)
            self.preferences.change(pendingUpdate={"version": self.release.version, "target": self.target})
        except (OSError, sqlite3.Error, ValueError):
            self._abort("Не удалось сохранить сессию и копию библиотеки. Перезапуск отменён.", True)
            return
        self._set("restarting")
        self.requested.emit()

    def close(self):
        self._closed = True
        self._schedule.stop()
        self._wait.stop()
        self._stopped.set()
