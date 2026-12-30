"""Read-only public Lichess exports. No cookies, tokens, HTML requests or redirects."""

import json
import math
import re
import time
from collections import Counter
from datetime import UTC, datetime
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import chess

from . import __version__
from .accounts import GAME_ID, LICHESS, USERNAME, lichess_id, origin
from .archive import (
    MAX_BYTES,
    MONTH,
    ArchiveError,
    Cache,
    Cancelled,
    Download,
    retry_delay,
)
from .game import CATEGORIES, Entry, InvalidGame, fingerprint, parse_pgn, rating

HOST = "https://lichess.org"
PARAMS = {"pgnInJson": "true", "tags": "true", "moves": "true", "clocks": "true",
          "evals": "false", "opening": "true"}
FINISHED = {"mate", "resign", "timeout", "draw", "stalemate", "outoftime", "cheat",
            "insufficientMaterialClaim"}
RECENT_LIMIT = 20
MAX_LINE = 4 * 1024 * 1024
MAX_GAMES = 10_000


def username(value):
    name = value.strip()
    if name.startswith(HOST + "/@/"):
        name = urlsplit(name).path.removeprefix("/@/").rstrip("/")
    if not USERNAME.fullmatch(name):
        raise ArchiveError("Введите ник Lichess или публичную ссылку на завершённую партию.")
    return name.lower()


def parse_search(value):
    value = value.strip()
    if gid := lichess_id(value):
        return "", gid
    return username(value), ""


def calendar():
    now = datetime.now(UTC)
    return [f"{year}/{month:02}" for year in range(now.year, 2009, -1)
            for month in range(now.month if year == now.year else 12, 0, -1)]


def bounds(month):
    """Client-side UTC interval [start, end), measured in Unix milliseconds."""
    if not re.fullmatch(MONTH, month):
        raise ArchiveError("Выберите месяц из списка.")
    y, m = map(int, month.split("/"))
    if not 2010 <= y < 9999:
        raise ArchiveError("Неверный год.")
    a = datetime(y, m, 1, tzinfo=UTC)
    b = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=UTC)
    return int(a.timestamp()) * 1000, int(b.timestamp()) * 1000


def export_url(name="", month="", game_id=""):
    if game_id:
        if not re.fullmatch(GAME_ID, game_id):
            raise ArchiveError("Нужна публичная ссылка на партию Lichess.")
        return f"{HOST}/game/export/{game_id}?{urlencode(PARAMS)}"
    params = {**PARAMS, "finished": "true", "ongoing": "false", "sort": "dateDesc"}
    if month:
        start, end = bounds(month)
        # Cover exclusive as well as inclusive API boundaries. Filter locally too.
        params.update(since=start - 1, until=end)
    else:
        params.update(max=RECENT_LIMIT)
    return f"{HOST}/api/games/user/{username(name)}?{urlencode(params)}"


def _player(item, tag):
    if not isinstance(item, dict):
        raise InvalidGame("Нет данных об участнике.")
    user = item.get("user") or {}
    if not isinstance(user, dict):
        raise InvalidGame("Не удалось распознать игрока.")
    uid = user.get("id", "")
    if uid and (not isinstance(uid, str) or not USERNAME.fullmatch(uid)):
        raise InvalidGame("Некорректный ID игрока.")
    name = user.get("name") or tag
    if not isinstance(name, str) or not name or len(name) > 128:
        raise InvalidGame("Нет имени участника.")
    if uid and tag not in ("", "?", "-") and tag.casefold() not in (name.casefold(), uid.casefold()):
        raise InvalidGame("В PGN указаны другие игроки.")
    return name, (uid or "").casefold(), rating(item.get("rating"))


def _control(data, fallback):
    clock = data.get("clock")
    if isinstance(clock, dict):
        start, bonus = clock.get("initial"), clock.get("increment")
        if type(start) is int and type(bonus) is int and 0 <= start < 10**7 and 0 <= bonus < 10**5:
            return f"{start}+{bonus}"
    days = data.get("daysPerTurn")
    if type(days) is int and 1 <= days < 1000:
        return f"1/{days * 86400}"
    return fallback if fallback not in ("-", "?") else ""


def _check_line(game, moves, fen):
    board = game.board()
    if fen and (not isinstance(fen, str) or chess.Board(fen).fen() != board.fen()):
        raise InvalidGame("Начальная позиция отличается от PGN.")
    if not isinstance(moves, str) or not moves.strip():
        raise InvalidGame("Нет записи ходов.")
    tokens = moves.split()
    line = list(game.mainline_moves())
    if len(line) != len(tokens):
        raise InvalidGame("Разное число ходов в PGN и ответе Lichess.")
    for move, san in zip(line, tokens):
        if board.parse_san(san) != move:
            raise InvalidGame("Ходы в PGN и ответе Lichess различаются.")
        board.push(move)
    return board


def parse_entry(data, expected_id="", player=""):
    if not isinstance(data, dict):
        raise InvalidGame("Повреждённая запись Lichess.")
    gid = data.get("id")
    if not isinstance(gid, str) or not re.fullmatch(GAME_ID, gid) or (expected_id and gid != expected_id):
        raise InvalidGame("Неверный идентификатор партии.")
    if data.get("variant") != "standard":
        raise InvalidGame("Другой вариант шахмат.")
    status = data.get("status")
    if not isinstance(status, str) or status not in FINISHED:
        raise InvalidGame("Завершение партии не подтверждено.")
    stamp, last = data.get("createdAt"), data.get("lastMoveAt")
    if type(stamp) is not int or type(last) is not int or not 0 < stamp <= last < 10**13:
        raise InvalidGame("Некорректное время партии.")
    pgn = data.get("pgn")
    if not isinstance(pgn, str):
        raise InvalidGame("Нет записи PGN.")
    game = parse_pgn(pgn)
    tags = game.headers
    source = "lichess:" + gid
    origin(source, tags)
    result = tags["Result"]
    winner = data.get("winner")
    if (winner != {"1-0": "white", "0-1": "black"}.get(result)
            or (status in ("draw", "stalemate", "insufficientMaterialClaim") and winner)
            or (status in ("mate", "resign") and not winner)):
        raise InvalidGame("Результат PGN расходится с ответом Lichess.")
    final = _check_line(game, data.get("moves"), data.get("initialFen"))
    if (status == "mate" and not final.is_checkmate()) or (status == "stalemate" and not final.is_stalemate()):
        raise InvalidGame("Конечная позиция не подтверждает результат.")
    players = data.get("players")
    if not isinstance(players, dict):
        raise InvalidGame("Нет данных об участниках.")
    white, wid, wr = _player(players.get("white"), tags.get("White", "?"))
    black, bid, br = _player(players.get("black"), tags.get("Black", "?"))
    if (wid and wid == bid) or (player and player.casefold() not in (wid, bid)):
        raise InvalidGame("Игрок не участвовал в партии.")
    speed = data.get("speed")
    category = "daily" if speed == "correspondence" else speed if speed in CATEGORIES else ""
    return Entry(source, pgn, white, black, result, stamp // 1000,
                 _control(data, tags.get("TimeControl", "")), category, wr, br,
                 rated=data.get("rated") if isinstance(data.get("rated"), bool) else None,
                 platform=LICHESS, external_id=gid, white_id=wid, black_id=bid,
                 created_at=stamp, last_move_at=last, line_key=fingerprint(game))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read_stream(response, stop, *, player, month, game_id):
    start, end = bounds(month) if month else (0, 0)
    size = count = 0
    games, issues = [], Counter()
    seen = {}
    deadline = time.monotonic() + (300 if month else 60)
    content_length = response.headers.get("Content-Length", "")
    if content_length.isdecimal() and int(content_length) > MAX_BYTES:
        raise ArchiveError("Слишком большой ответ Lichess. Сократите период.")
    while True:
        if stop.is_set():
            raise Cancelled
        if time.monotonic() > deadline:
            raise ArchiveError("Истекло время ожидания Lichess. Повторите загрузку месяца.")
        line = response.read(MAX_LINE + 1) if game_id else response.readline(MAX_LINE + 1)
        if not line:
            break
        size += len(line)
        if len(line) > MAX_LINE or size > MAX_BYTES:
            raise ArchiveError("Слишком большой ответ Lichess. Сократите период.")
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise ArchiveError("Повреждённый ответ Lichess. Загрузите данные заново.") from exc
        if not isinstance(item, dict) or "error" in item:
            raise ArchiveError("Не удалось прочитать ответ Lichess.")
        if month and type(ts := item.get("createdAt")) is int and not start <= ts < end:
            continue
        count += 1
        if count > (1 if game_id else MAX_GAMES if month else RECENT_LIMIT):
            raise ArchiveError("Превышен лимит партий Lichess. Неполные данные не сохранены.")
        try:
            entry = parse_entry(item, game_id, player)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            reason = str(exc) if isinstance(exc, InvalidGame) else "Противоречивые данные партии."
            if game_id:
                raise ArchiveError(reason) from exc
            issues[reason] += 1
            continue
        if entry.external_id in seen:
            if seen[entry.external_id].conflicts_with(entry):
                raise ArchiveError("Один ID относится к разным партиям Lichess.")
            continue
        seen[entry.external_id] = entry
        games.append(entry)
    if stop.is_set():
        raise Cancelled
    if content_length.isdecimal() and size != int(content_length):
        raise ArchiveError("Ответ Lichess оборвался. Повторите загрузку.")
    if game_id and not games:
        raise ArchiveError("Партия Lichess недоступна.")
    return Download(Cache(checked=int(time.time())), games=tuple(games), skipped=sum(issues.values()),
                    issues=tuple(f"{why} × {n}" for why, n in issues.most_common(4)))


class LichessClient:
    """A cancelled worker must leave the network before its successor can start."""

    def __init__(self):
        self.opener = build_opener(NoRedirect)
        self._lock = Lock()
        self.resume_at = 0.0

    def get(self, name, month, stop, game_id=""):
        url = export_url(name, month, game_id)
        headers = {"Accept": "application/json" if game_id else "application/x-ndjson",
                   "User-Agent": f"ChessAnalyze/{__version__} (desktop; local game review)"}
        with self._lock:
            if stop.is_set():
                raise Cancelled
            if self.resume_at > time.monotonic():
                raise self._limited()
            try:
                with self.opener.open(Request(url, headers=headers), timeout=15) as response:
                    if response.geturl() != url or getattr(response, "status", 200) != 200:
                        raise ArchiveError("Неожиданный ответ Lichess.")
                    return _read_stream(response, stop, player=name if not game_id else "",
                                        month=month, game_id=game_id)
            except HTTPError as exc:
                exc.close()
                if exc.code == 429:
                    wait = retry_delay(exc.headers.get("Retry-After") if exc.headers else None, 0)
                    self.resume_at = time.monotonic() + max(60, wait)
                    raise self._limited() from exc
                if exc.code == 404:
                    raise ArchiveError("Партия не найдена." if game_id else
                                       "Игрок Lichess не найден. Проверьте ник.") from exc
                raise ArchiveError(f"Lichess вернул HTTP {exc.code}. Повторите позже.") from exc
            except (OSError, HTTPException) as exc:
                raise ArchiveError("Нет ответа от Lichess. Проверьте сеть или откройте «На устройстве».") from exc

    def _limited(self):
        delay = max(1, math.ceil(self.resume_at - time.monotonic()))
        return ArchiveError(f"Lichess ограничил запросы. Повторите через {delay} с. Локальные партии доступны.")
