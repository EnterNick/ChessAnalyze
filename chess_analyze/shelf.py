"""Archive panel, read-only search results and transactional month previews."""

import sqlite3
import time
from dataclasses import asdict
from threading import Event, Thread
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QObject, Signal, Slot

from .accounts import CHESS, LICHESS, LOCAL, PLATFORMS, account
from .archive import ArchiveClient, ArchiveError, Cancelled, endpoint, normalize_name
from .library import Library, format_date, summary
from .lichess import LichessClient, calendar, parse_search, username
from .staging import Staging


class Shelf(QObject):
    changed = Signal()
    rangeReady = Signal()
    gamesChanged = Signal()
    libraryChanged = Signal()
    _response = Signal(int, object)

    def __init__(self, library: Library, parent=None, client=None):
        super().__init__(parent)
        self.library = library
        self.client = client or ArchiveClient()
        self.lichess = LichessClient()
        self.site = library.setting("remote", CHESS)
        self.local = library.setting("local", False)
        self._restore()
        self.error = ""
        self.notice = ""
        self.busy = False
        self._month_requested = ""
        self._stop = Event()
        self._serial = 0
        self._items = []
        self._preview = None
        self._single = ""
        self._view = ("w", 0)
        self._range_site = self.site
        self._range_name = ""
        self.added = []
        self.import_period = ("", "")
        self._stage = None
        self._clear_range()
        self._response.connect(self._receive)
        self.reload()

    def _restore(self):
        self.name, self.month = self._saved(self.site)
        if self.site == LICHESS and self.name:
            # A recent preview has no selected month until its first game is saved.
            saved = self.library.months(self.name, LICHESS)
            if self.month not in saved:
                self.month = saved[0] if saved else ""

    def _saved(self, site):
        prefix = "lichess_" if site == LICHESS else ""
        return self.library.setting(prefix + "name", ""), self.library.setting(prefix + "month", "")

    def _remember(self):
        prefix = "lichess_" if self.site == LICHESS else ""
        self.library.change(remote=self.site, local=self.local,
                            **{prefix + "name": self.name, prefix + "month": self.month})

    def _range_months(self):
        if self._range_site == LICHESS:
            return calendar()
        name = self._range_name or self._saved(CHESS)[0]
        return self.library.months(name) if name else []

    @Property("QVariantMap", notify=changed)
    def state(self):
        months = self.library.months(self.name, self.site) if self.name else []
        checked = 0
        if self.name and self.month and self._preview is None:
            checked = (self.library.checked(self.name, self.month) if self.site == LICHESS else
                       self.library.cache(endpoint(self.name, self.month)).checked)
        previous, month = self._saved(self._range_site)
        last_range = self.library.setting("range/" + account(self._range_site, self._range_name or previous), {})
        return {
            "site": LOCAL if self.local else self.site, "siteLabel": PLATFORMS[self.site],
            "name": self.name, "month": self.month, "months": months,
            "account": account(self.site, self.name),
            "preview": self._preview is not None, "single": bool(self._single and self._preview),
            "linkSide": self._view[0], "linkPly": self._view[1],
            "linkId": self._single, "players": self.library.players(self.site), "local": self.local,
            "profile": self.library.profile(self.name) if self.name and self.site == CHESS else {},
            "profiling": self.busy and self._month_requested is None,
            "range": {key: value for key, value in self._range.items() if key != "months"},
            "lastRange": last_range, "rangeSite": self._range_site, "rangePlayer": self._range_name or previous,
            "rangeMonths": self._range_months(), "rangeMonth": month,
            "busy": self.busy, "error": self.error, "notice": self.notice,
            "checked": format_date(checked, True),
        }

    @Property("QVariantList", notify=gamesChanged)
    def games(self):
        return self._items

    def _preview_rows(self):
        rows = []
        for i, entry in enumerate(self._preview):
            match = self.library.duplicate(entry)
            reviewed = False
            if match:
                reviewed = any(r["status"] == "complete" for r in self.library.reports(match, entry.line_key))
            row = summary(dict(asdict(entry), id=match or -1 - i, owner=self.name, reviewed=reviewed))
            rows.append(dict(row, previewIndex=i, saved=bool(match), whiteId=entry.white_id, blackId=entry.black_id))
        return rows

    def reload(self):
        if self.local:
            self._items = self.library.list_games()
        elif self._preview is not None:
            self._items = self._preview_rows()
        elif self.name and self.month:
            self._items = self.library.list_games(self.name, self.month, self.site)
        else:
            self._items = []
        self.gamesChanged.emit()
        self.changed.emit()

    @Slot(str)
    def selectSite(self, site):
        if site not in PLATFORMS:
            return
        self.cancel()
        self._preview, self._single = None, ""
        self.error = self.notice = ""
        self.local = site == LOCAL
        if not self.local:
            self.site = site
        self._restore()
        self._range_site = self.site
        self._range_name = ""
        self.library.change(local=self.local, remote=self.site)
        self.reload()

    @Slot(bool)
    def showLocal(self, local):
        self.selectSite(LOCAL if local else self.site)

    @Slot(str)
    def search(self, name):
        self.cancel()
        self._range_name = ""
        self._preview, self._single = None, ""
        try:
            if self.site == LICHESS:
                name_or_link = name
                name, self._single = parse_search(name_or_link)
                if self._single:
                    url = urlsplit(name_or_link.strip())
                    side = "b" if url.path.rstrip("/").endswith("/black") else "w"
                    ply = int(url.fragment) if url.fragment.isdecimal() and len(url.fragment) <= 4 else 0
                    self._view = (side, ply)
            else:
                name = normalize_name(name)
        except ArchiveError as exc:
            self.reload()
            self._fail(str(exc))
            return
        self.name, self.local = name, False
        months = self.library.months(name, self.site) if name else []
        self.month = months[0] if months else ""
        self.reload()
        self._request("", False)

    @Slot(int, str, result=int)
    def saveResult(self, index, side):
        if self.busy or self._preview is None or not 0 <= index < len(self._preview):
            return 0
        entry = self._preview[index]
        owner = self.name
        if self._single:
            owner = {"w": entry.white_id, "b": entry.black_id}.get(side, "")
        try:
            game_id = self.library.save_lichess(entry, owner, remember=True)
            if self._single and side in ("w", "b"):
                self._view = side, self._view[1]
            self.libraryChanged.emit()
        except (ValueError, sqlite3.Error) as exc:
            self._fail(f"Не удалось сохранить партию. {exc}")
            return 0
        self.error = ""
        self.reload()
        return game_id

    @Slot(str)
    def selectMonth(self, month):
        if self.busy or not self.name or month not in self.library.months(self.name, self.site):
            return
        self.month = month
        self._preview, self._single = None, ""
        self.error = self.notice = ""
        self._remember()
        self.reload()
        if self.site == CHESS:
            self._request(month, False)

    @Slot()
    def refresh(self):
        if self.name and not self.busy:
            if self.site == LICHESS:
                self.search(self.name)
            else:
                self._request("", True)

    @Slot()
    def loadProfile(self):
        if self.name and self.site == CHESS and not self.busy:
            self._request(None, False)

    @Slot(str)
    def setRangeSite(self, site):
        if self.busy or site not in (CHESS, LICHESS):
            return
        self._clear_range()
        self._range_site = site
        self._range_name = self.error = self.notice = ""
        self.changed.emit()

    @Slot(str)
    def lookupMonths(self, name):
        """Get just the calendar. Do not silently import the most recent month."""
        if self.busy:
            return
        self._clear_range()
        try:
            self._range_name = username(name) if self._range_site == LICHESS else normalize_name(name)
        except ArchiveError as exc:
            self._fail(str(exc))
            return
        if self._range_site == LICHESS:
            self.error = self.notice = ""
            self.changed.emit()
            return
        self._request("", True)

    @Slot(str, str, bool)
    def requestRange(self, first, last, force):
        name = self._range_name or self._saved(self._range_site)[0]
        if self.busy or not name:
            return
        self._range_name = name
        months = self._range_months()
        if first not in months or last not in months:
            self._fail("Выберите начальный и конечный месяцы.")
            return
        start, end = sorted([first, last])
        chosen = [month for month in months if start <= month <= end]
        self._clear_range()
        try:
            self._stage = Staging()
        except OSError as exc:
            self._fail(f"Не удалось подготовить место для импорта. {exc}")
            return
        self._range = {"months": chosen, "start": start, "end": end, "force": force, "ready": False,
                       "total": len(chosen), "done": 0, "fresh": 0, "duplicates": 0, "skipped": 0,
                       "updates": 0, "conflicts": 0, "issues": [], "retry": False}
        self.notice = self.error = ""
        self._next_month()

    @Slot()
    def retryMonth(self):
        if self.busy or not self._range.get("retry"):
            return
        self._range["retry"] = False
        self.error = ""
        self._next_month()

    def _next_month(self):
        batch = self._range
        while batch["done"] < batch["total"]:
            month = batch["months"][batch["done"]]
            if self._range_site == LICHESS:
                self._request(month, True)
                return
            cache = self.library.cache(endpoint(self._range_name, month))
            if batch["force"] or cache.expires <= time.time():
                self._request(month, batch["force"])
                return
            self._count(month, None)
        self.busy = False
        batch["ready"] = True
        self.changed.emit()
        self.rangeReady.emit()

    def _count(self, month, result):
        batch = self._range
        if result is None or result.games is None:
            batch["duplicates"] += len(self.library.list_games(self._range_name, month))
            batch["skipped"] += self.library.skipped(self._range_name, month)
        if result is not None:
            counts = self._stage.add(month, result, self.library)
            for key, value in counts.items():
                batch[key] += value
            batch["skipped"] += result.skipped
            if result.skipped and len(batch["issues"]) < 3:
                reasons = result.issues or ("Нет ходов, игра не завершена или другой вариант шахмат.",)
                batch["issues"] = (batch["issues"] + list(reasons))[:3]
        batch["done"] += 1

    @Slot(result=bool)
    def commitRange(self):
        if not self._range.get("ready"):
            return False
        try:
            self.added = self.library.store_range(self._range_name, self._stage, self._range_site)
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.error = f"Не удалось сохранить партии. {exc}"
            self.changed.emit()
            return False
        self.site = self._range_site
        self.name, self._range_name = self._range_name, ""
        self._preview, self._single = None, ""
        saved = self.library.months(self.name, self.site)
        self.month = next((month for month in self._range["months"] if month in saved),
                          saved[0] if saved else "")
        self.local = False
        self.import_period = self._range["start"], self._range["end"]
        self._remember()
        self.library.change(**{"range/" + account(self.site, self.name):
                               {"start": self.import_period[0], "end": self.import_period[1]}})
        self.notice = f'Месяцев проверено — {self._range["total"]}. Новых партий — {len(self.added)}.'
        self.error = ""
        self._clear_range()
        self.libraryChanged.emit()
        self.reload()
        return True

    def _clear_range(self):
        if self._stage is not None:
            self._stage.close()
            self._stage = None
        self._range = {}

    @Slot()
    def discardRange(self):
        if self.busy:
            return
        self._range_site = self.site
        self._range_name = ""
        self.error = ""
        self._clear_range()
        self.changed.emit()

    def _request(self, month, force):
        self.error = self.notice = ""
        name = self._range_name or self.name
        site = self._range_site if self._range_name else self.site
        self._month_requested, self._force = month, force
        stop = self._stop = Event()
        if site == CHESS:
            url = endpoint(name, month)
            cached = self.library.cache(url)
            if not self._range and not force and cached.expires > time.time():
                self._advance(month, False)
                return
            get, args = self.client.get, (url, cached, stop)
            kwargs = {"has_data": bool(cached.checked)}
        else:
            get, args = self.lichess.get, (name, month, stop)
            kwargs = {"game_id": "" if self._range else self._single}
        self._serial += 1
        self.busy = True
        self.changed.emit()
        Thread(target=self._download, args=(self._serial, get, args, kwargs),
               daemon=True, name=PLATFORMS[site]).start()

    def _download(self, serial, get, args, kwargs):
        try:
            result = get(*args, **kwargs)
        except (Cancelled, ArchiveError) as exc:
            result = exc
        except Exception as exc:  # noqa: BLE001 - report worker failures to the Qt event loop.
            result = ArchiveError(f"Ошибка загрузки. {exc}")
        if serial == self._serial:
            self._response.emit(serial, result)

    @Slot(int, object)
    def _receive(self, serial, result):
        if serial != self._serial:
            return
        self.busy = False
        if isinstance(result, Cancelled) or self._stop.is_set():
            self.cancel()
            return
        if isinstance(result, ArchiveError):
            self._fail(str(result))
            return
        if self._range:
            if result.cache.gone:
                self._fail(f"Архив за {self._month_requested} больше недоступен.")
                return
            try:
                self._count(self._month_requested, result)
                self._next_month()
            except (OSError, sqlite3.Error, ArchiveError, ValueError) as exc:
                self._fail(f"Не удалось подготовить месяц. {exc}")
            return
        if self.site == LICHESS and not self._range_name:
            self._preview = result.games or ()
            if self.name:
                self._remember()
            self.notice = (f"Подходит {len(self._preview)} из {len(self._preview) + result.skipped}."
                           if result.skipped else "")
            if not self._preview:
                self.notice = (" ".join(result.issues) if result.skipped else
                               "У игрока нет доступных завершённых партий.")
            self.reload()
            return
        try:
            self.library.store_download(self._range_name or self.name, self._month_requested, result)
            if result.games is not None:
                self.libraryChanged.emit()
        except (sqlite3.Error, ValueError) as exc:
            self._fail(f"Не удалось сохранить архив. {exc}")
            return
        if result.cache.gone:
            self._fail("Этот адрес архива больше недоступен.")
            return
        self._advance(self._month_requested, self._force)

    def _advance(self, month, force):
        if self._range_name and month == "":
            if not self.library.months(self._range_name):
                self.notice = "У игрока пока нет доступных партий."
            self.changed.emit()
            return
        if month is None:
            self.changed.emit()
            return
        if not month:
            months = self.library.months(self.name)
            if not months:
                self.month = ""
                self.notice = "У игрока пока нет доступных партий."
                self.reload()
                return
            if not force or self.month not in months:
                self.month = months[0]
            self._remember()
            self.reload()
            self._request(self.month, force)
            return
        self._remember()
        self.reload()
        if not self.library.list_games(self.name, month):
            self.notice = ("Нет завершённых партий в обычные шахматы."
                           if self.library.skipped(self.name, month) else "В этом месяце нет партий.")
            self.changed.emit()

    def _fail(self, text):
        self.error = text
        self.notice = ""
        if self._range and not self._range.get("ready"):
            self._range["retry"] = True
            self.error = f"{self._month_requested} · {text}"
        has_local = self.library.profile(self.name) if self._month_requested is None else self._items
        if has_local and not self.local and not self._range_name and self._preview is None:
            self.error += " Показана локальная копия."
        self.changed.emit()

    @Slot()
    def cancel(self):
        self._serial += 1
        self._stop.set()
        if self.busy:
            self.notice = "Загрузка остановлена."
        self.busy = False
        self._clear_range()
        self.changed.emit()

    def close(self):
        self._serial += 1
        self._stop.set()
        self._clear_range()
