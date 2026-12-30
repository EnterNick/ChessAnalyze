"""Serial Chess.com PubAPI client. Disk storage and Qt live outside this module."""

import json
import re
import time
from dataclasses import dataclass, replace
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from threading import Event
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__
from .game import Entry, archive_entry, fingerprint, parse_pgn

API = "https://api.chess.com/pub/player"
PLAYER = r"[a-z0-9_-]{1,64}"
MONTH = r"[0-9]{4}/(?:0[1-9]|1[0-2])"
MAX_BYTES = 64 * 1024 * 1024


class ArchiveError(Exception):
    pass


class Cancelled(Exception):
    pass


def normalize_name(value: str) -> str:
    name = value.strip().lower()
    if not re.fullmatch(PLAYER, name):
        raise ArchiveError("Введите ник Chess.com латиницей, без ссылки на профиль.")
    return name


def endpoint(name: str, month: str | None = "") -> str:
    """An empty month selects the index. None selects the public profile."""
    if month is None:
        return f"{API}/{normalize_name(name)}"
    tail = month or "archives"
    if month and not re.fullmatch(MONTH, month):
        raise ArchiveError("Неверный месяц.")
    return f"{API}/{normalize_name(name)}/games/{tail}"


def check_url(url: str) -> str:
    pattern = rf"{re.escape(API)}/{PLAYER}(?:/games/(?:archives|{MONTH}))?"
    if not re.fullmatch(pattern, url, re.ASCII | re.IGNORECASE):
        raise ArchiveError("Chess.com вернул неожиданный адрес.")
    return url


class ArchiveRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, check_url(newurl))


@dataclass(frozen=True)
class Cache:
    target: str = ""
    checked: int = 0
    expires: int = 0
    etag: str = ""
    modified: str = ""
    gone: bool = False


@dataclass(frozen=True)
class Download:
    cache: Cache
    months: tuple[str, ...] | None = None
    games: tuple[Entry, ...] | None = None
    skipped: int = 0
    profile: dict | None = None
    issues: tuple[str, ...] = ()


def parse_profile(payload: dict) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("username"), str):
        raise ArchiveError("Не удалось прочитать профиль Chess.com.")
    normalize_name(payload["username"])
    country = re.fullmatch(r"https://api\.chess\.com/pub/country/([A-Za-z]{2})", str(payload.get("country")))
    result = {"username": payload["username"], "country": country[1].upper() if country else ""}
    for field in ("name", "title"):
        value = payload.get(field)
        result[field] = value.strip()[:100] if isinstance(value, str) else ""
    for field in ("joined", "followers"):
        value = payload.get(field)
        result[field] = value if type(value) is int and 0 <= value < 10**11 else None
    return result


def parse_response(payload, target: str, cache: Cache, stop: Event) -> Download:
    if "/games/" not in target:
        return Download(cache, profile=parse_profile(payload))
    index = target.endswith("/archives")
    field = "archives" if index else "games"
    if not isinstance(payload, dict) or not isinstance(payload.get(field), list):
        raise ArchiveError("Неверный формат архива Chess.com. Повторите позже.")
    if index:
        prefix = target.removesuffix("archives")
        months = {url[len(prefix):] for url in payload[field] if isinstance(url, str)
                  and url.lower().startswith(prefix.lower()) and re.fullmatch(MONTH, url[len(prefix):])}
        if payload[field] and not months:
            raise ArchiveError("В ответе нет подходящих ссылок на архивы.")
        return Download(cache, months=tuple(sorted(months, reverse=True)))
    games = []
    for item in payload[field]:
        if stop.is_set():
            raise Cancelled
        try:
            entry = archive_entry(item)
            # Validate the actual line on the network worker, including forfeits
            # with a result but no moves. Preview counts must match the import.
            game = parse_pgn(entry.pgn)
            games.append(replace(entry, line_key=fingerprint(game)))
        except (ValueError, KeyError, TypeError, OSError, OverflowError):
            continue
    return Download(cache, games=tuple(games), skipped=len(payload[field]) - len(games))


def updated_cache(target, headers, previous: Cache | None = None) -> Cache:
    if previous is None:
        previous = Cache()
    now = int(time.time())
    control = headers.get("Cache-Control", "").lower()
    age = re.search(r"\bmax-age=(\d{1,9})", control)
    ttl = int(age[1]) if age else 0
    if "no-cache" in control or "no-store" in control:
        ttl = 0
    age_seconds = headers.get("Age", "0")
    if age_seconds.isdecimal() and len(age_seconds) < 10:
        ttl = max(0, ttl - int(age_seconds))
    return Cache(check_url(target), now, now + ttl,
                 headers.get("ETag", previous.etag), headers.get("Last-Modified", previous.modified))


def retry_delay(value: str | None, attempt: int) -> float:
    if value:
        if value.isdecimal() and len(value) < 10:
            return max(1, int(value))
        try:
            return max(1, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    return 2 ** (attempt + 1)


class ArchiveClient:
    """One instance used by one worker. A 429 pauses subsequent requests too."""

    def __init__(self):
        self.opener = build_opener(ArchiveRedirects)
        self.resume_at = 0.0

    def get(self, url: str, previous: Cache, stop: Event, has_data: bool = True) -> Download:
        if previous.gone:
            raise ArchiveError("Этот архив больше недоступен.")
        target = check_url(previous.target or url)
        headers = {"User-Agent": f"ChessAnalyze/{__version__} (desktop; local game review)"}
        if has_data:
            if previous.etag:
                headers["If-None-Match"] = previous.etag
            if previous.modified:
                headers["If-Modified-Since"] = previous.modified
        for attempt in range(3):
            pause = self.resume_at - time.monotonic()
            if pause > 10:
                raise ArchiveError(f"Chess.com ограничил запросы. Повторите через {int(pause)+1} с.")
            if stop.wait(max(0, pause)):
                raise Cancelled
            try:
                result = self._request(target, headers, stop)
                if (url.endswith("/games/archives") != (result.months is not None)
                        or ("/games/" not in url) != (result.profile is not None)):
                    raise ArchiveError("Chess.com изменил тип запрошенных данных.")
                return result
            except HTTPError as exc:
                exc.close()
                if exc.code == 304:
                    if has_data:
                        return Download(updated_cache(target, exc.headers, previous))
                    if attempt < 2:
                        continue
                    raise ArchiveError("Не удалось обновить пустой кэш.") from exc
                if exc.code == 404:
                    if url.endswith("/games/archives") or "/games/" not in url:
                        raise ArchiveError("Игрок не найден. Проверьте ник.") from exc
                    raise ArchiveError("Месяц недоступен. Выберите другой архив.") from exc
                if exc.code == 410:
                    return Download(Cache(target=target, gone=True))
                if exc.code == 429:
                    delay = retry_delay(exc.headers.get("Retry-After"), attempt)
                    self.resume_at = time.monotonic() + delay
                    if attempt == 2:
                        raise ArchiveError("Слишком много запросов. Повторите позже.") from exc
                    continue
                if not 500 <= exc.code < 600:
                    raise ArchiveError(f"Не удалось загрузить архив. Chess.com вернул HTTP {exc.code}.") from exc
            except (OSError, HTTPException, TimeoutError):
                pass
            if attempt < 2 and stop.wait(2 ** attempt):
                raise Cancelled
        raise ArchiveError("Нет ответа от Chess.com. Проверьте подключение и повторите запрос.")

    def _request(self, url, headers, stop):
        with self.opener.open(Request(url, headers=headers), timeout=12) as res:
            target = check_url(res.geturl())
            cache = updated_cache(target, res.headers)
            body = bytearray()
            while chunk := res.read(128 * 1024):
                if stop.is_set():
                    raise Cancelled
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    raise ArchiveError("Архив слишком большой. Попробуйте другой месяц.")
        try:
            return parse_response(json.loads(body), target, cache, stop)
        except (ValueError, RecursionError) as exc:
            raise ArchiveError("Chess.com вернул повреждённый архив.") from exc
