"""PGN validation, import metadata and main-line positions, independent of Qt."""

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from io import StringIO

import chess
import chess.pgn

from .accounts import CHESS, LICHESS, LOCAL, identity_for_pgn, origin

RESULTS = {"1-0", "0-1", "1/2-1/2"}
SCORES = {"1-0": "1–0", "0-1": "0–1", "1/2-1/2": "½–½"}
CATEGORIES = {"ultraBullet": "Ультрапуля", "bullet": "Пуля", "blitz": "Блиц", "rapid": "Рапид",
              "classical": "Классика", "daily": "Заочные"}
MAX_PGN = 2_000_000
MAX_PLIES = 2048


class InvalidGame(ValueError):
    """The record cannot be safely analysed as a completed standard game."""


class MainlineBuilder(chess.pgn.GameBuilder):
    def begin_variation(self):
        # read_game pairs SKIP with end_variation(), which pops this frame.
        super().begin_variation()
        return chess.pgn.SKIP

    def visit_result(self, result):
        header = self.game.headers.get("Result", "*")
        if result not in RESULTS or header not in (result, "*"):
            raise InvalidGame("Результат партии отсутствует или не совпадает с записью.")
        super().visit_result(result)

    def handle_error(self, error):
        raise InvalidGame("Повреждённая запись PGN или недопустимый ход.") from error


def parse_pgn(text: str) -> chess.pgn.Game:
    if len(text) > MAX_PGN:
        raise InvalidGame("Слишком большой PGN. Выберите файл с одной партией.")
    stream = StringIO(text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    try:
        game = chess.pgn.read_game(stream, Visitor=MainlineBuilder)
        if not game or not game.variations:
            raise InvalidGame("В PGN не найдены ходы партии.")
        if chess.pgn.read_headers(stream) is not None:
            raise InvalidGame("Выберите PGN с одной партией.")
        board = game.board()
    except InvalidGame:
        raise
    except (ValueError, KeyError, IndexError, AssertionError, RecursionError) as exc:
        raise InvalidGame("Не удалось прочитать партию. Проверьте формат PGN.") from exc

    if board.uci_variant != "chess" or board.chess960 or not board.is_valid():
        raise InvalidGame("Нужна корректная начальная позиция обычных шахмат.")
    if game.headers["Result"] not in RESULTS:
        raise InvalidGame("Для разбора нужна завершённая партия.")
    for i, move in enumerate(game.mainline_moves(), 1):
        if i > MAX_PLIES:
            raise InvalidGame(f"Поддерживаются партии до {MAX_PLIES} полуходов.")
        if not board.is_legal(move) or board.is_game_over():
            raise InvalidGame(f"Невозможный ход в PGN. Номер полухода — {i}.")
        board.push(move)
    if board.is_game_over() and board.result() != game.headers["Result"]:
        raise InvalidGame("Результат PGN противоречит конечной позиции.")
    return game


def fingerprint(game: chess.pgn.Game) -> str:
    sequence = " ".join(move.uci() for move in game.mainline_moves())
    return sha256(f"{game.board().fen()} {sequence}".encode()).hexdigest()


def side_of(username: str, white: str, black: str) -> str:
    match_w = white.casefold() == username.casefold()
    match_b = black.casefold() == username.casefold()
    if not username or match_w == match_b:
        return ""
    return "w" if match_w else "b"


def time_label(raw: str) -> str:
    if re.fullmatch(r"\d{1,2}/\d{1,9}", raw):
        moves, seconds = map(int, raw.split("/"))
        if moves == 1 and seconds % 86400 == 0:
            return f"{seconds // 86400} дн./ход"
    if re.fullmatch(r"\d{1,7}(\+\d{1,5})?", raw):
        seconds, _, increment = raw.partition("+")
        minutes, sec = divmod(int(seconds), 60)
        base = f"{minutes}:{sec:02}" if sec else str(minutes)
        return f"{base}+{increment}" if increment else f"{base} мин"
    return raw if raw and raw not in ("?", "-") else "—"


def clock_label(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes, s = divmod(int(seconds), 60)
    h, m = divmod(minutes, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def game_date(headers) -> int:
    date = headers.get("UTCDate") or headers.get("Date", "")
    time = headers.get("UTCTime", "12:00:00")
    try:
        return int(datetime.strptime(f"{date} {time}", "%Y.%m.%d %H:%M:%S")
                   .replace(tzinfo=UTC).timestamp())
    except (ValueError, OverflowError, OSError):
        return 0


def rating(value) -> str:
    return str(value) if value and str(value).isdigit() and len(str(value)) <= 5 else ""


def pgn_keys(text):
    """Match the same game across newline conventions and Chess.com URL aliases."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    keys = ["pgn:" + sha256(normalized.encode()).hexdigest()]
    try:
        site, external = origin("", header_fields(normalized))
    except ValueError:
        return keys
    if site == CHESS:
        keys.append("https://www.chess.com/game/" + external)
    elif site == LICHESS:
        keys.append("lichess:" + external)
    return keys


def header_fields(text):
    """Read identity tags from the header only, never from a comment or variation."""
    tags = {}
    for line in StringIO(text.lstrip("\ufeff \r\n\t")):
        if not line.startswith("["):
            break
        match = re.fullmatch(r'\[(Link|Site|GameId)\s+"([^"]+)"\s*\]', line.strip())
        if match:
            tags[match[1]] = match[2]
    return tags


@dataclass(frozen=True)
class Entry:
    source: str
    pgn: str
    white: str
    black: str
    result: str
    end_time: int
    control: str = ""
    category: str = ""
    white_rating: str = ""
    black_rating: str = ""
    uuid: str = ""
    white_result: str = ""
    black_result: str = ""
    rated: bool | None = None
    platform: str = LOCAL
    external_id: str = ""
    white_id: str = ""
    black_id: str = ""
    created_at: int = 0
    last_move_at: int = 0
    line_key: str = ""

    def identified(self, tags=None):
        site, external = origin(self.source, header_fields(self.pgn) if tags is None else tags, self.uuid)
        if self.platform == LICHESS and self.source.startswith("lichess:"):
            # Only the API can distinguish a registered player from a guest with a name.
            return self
        return replace(self, platform=site, external_id=external,
                       white_id=identity_for_pgn(site, self.white),
                       black_id=identity_for_pgn(site, self.black))

    def conflicts_with(self, entry):
        if self.result != entry.result:
            return True
        if self.platform != LOCAL and entry.platform != LOCAL:
            if self.platform != entry.platform:
                return True
            for old, new in ((self.white_id, entry.white_id), (self.black_id, entry.black_id)):
                if old and new and old != new:
                    return True
        if self.pgn == entry.pgn:
            return False
        try:
            old_key = self.line_key or fingerprint(parse_pgn(self.pgn))
            new_key = entry.line_key or fingerprint(parse_pgn(entry.pgn))
        except ValueError:
            return True
        return old_key != new_key

    def aliases(self):
        keys = [self.source, self.uuid, *pgn_keys(self.pgn)]
        if self.platform == LICHESS and self.external_id:
            keys.insert(0, "lichess:" + self.external_id)
        return list(dict.fromkeys(key for key in keys if key))

    @classmethod
    def from_pgn(cls, text: str, game: chess.pgn.Game):
        tags = game.headers
        return cls(pgn_keys(text)[0], text, tags.get("White", "?"), tags.get("Black", "?"),
                   tags["Result"], game_date(tags), tags.get("TimeControl", ""),
                   white_rating=rating(tags.get("WhiteElo")), black_rating=rating(tags.get("BlackElo")),
                   line_key=fingerprint(game)).identified(tags)


def archive_entry(data: dict) -> Entry:
    if not isinstance(data, dict) or data.get("rules") != "chess":
        raise InvalidGame("Неподдерживаемый вариант.")
    pgn, url = data["pgn"], data["url"]
    if not isinstance(pgn, str) or not pgn or len(pgn) > MAX_PGN:
        raise InvalidGame("Отсутствует запись ходов.")
    if not re.fullmatch(r"https://www\.chess\.com/game/(live|daily)/[\w-]+", url):
        raise InvalidGame("Неизвестный адрес партии.")
    match = re.search(r'^\[Result "(1-0|0-1|1/2-1/2)"\]', pgn, re.MULTILINE)
    if not match or not pgn.rstrip().endswith(match[1]):
        raise InvalidGame("Нужна завершённая партия.")
    white, black = data["white"], data["black"]
    if not all(isinstance(player["username"], str) and player["username"].strip()
               for player in (white, black)):
        raise InvalidGame("Неверные данные игроков.")
    end = int(data["end_time"])
    datetime.fromtimestamp(end, UTC)
    return Entry(url, pgn, white["username"], black["username"], match[1], end,
                 str(data.get("time_control") or ""), str(data.get("time_class") or ""),
                 rating(white.get("rating")), rating(black.get("rating")),
                 str(data.get("uuid") or ""), str(white.get("result") or ""),
                 str(black.get("result") or ""), data.get("rated") if isinstance(data.get("rated"), bool) else None).identified()
