"""Compact, reproducible main-line data shared by statistics and the opening tree."""

import json
import re
import zlib
from dataclasses import dataclass, field

import chess

from .check_store import check_rows, load_checks
from .checks import assess
from .engine import Evaluation, loss
from .game import fingerprint, parse_pgn
from .grading import RULES, expected, grade_pair, mating_side, valid_score
from .openings import dictionary, position_key

INDEX_VERSION = "2"


@dataclass(frozen=True, slots=True)
class Point:
    key: str
    uci: str
    san: str
    number: int
    turn: str
    clock: float | None
    phase: str

    @property
    def title(self):
        return f"{self.number}{'.' if self.turn == 'w' else '...'} {self.san}"


def stage(board):
    weights = ((chess.KNIGHT, 3), (chess.BISHOP, 3), (chess.ROOK, 5), (chess.QUEEN, 9))
    material = sum((board.pieces_mask(piece, chess.WHITE) | board.pieces_mask(piece, chess.BLACK)).bit_count()
                   * value for piece, value in weights)
    if material <= 26:
        return "Эндшпиль"
    return "Дебют" if board.fullmove_number <= 10 else "Миттельшпиль"


def initial_clock(control, board):
    if board.ply() == 0 and re.fullmatch(r"\d{1,7}(\+\d{1,5})?", control):
        return int(control.partition("+")[0])
    return None


@dataclass(frozen=True, slots=True)
class Line:
    history: str
    points: tuple[Point, ...]
    last: str
    opening: str
    initial_fen: str

    @classmethod
    def read(cls, text, control=""):
        game = parse_pgn(text)
        board = game.board()
        initial = board.fen()
        base = initial_clock(control or game.headers.get("TimeControl", ""), board)
        clocks = {"w": base, "b": base}
        points = []
        names = dictionary()
        opening = ""
        for node in game.mainline():
            turn = "w" if board.turn else "b"
            key = position_key(board)
            opening = names.get(key, opening)
            points.append(Point(key, node.move.uci(), board.san(node.move), board.fullmove_number,
                                turn, clocks[turn], stage(board)))
            # [%clk] belongs to the player who just moved. Never carry an older
            # value over a missing annotation or substitute the opponent's time.
            clocks[turn] = node.clock()
            board.push(node.move)
        last = position_key(board)
        return cls(fingerprint(game), tuple(points), last,
                   names.get(last, opening) or game.headers.get("ECO", ""), initial)

    def encode(self):
        points = [[p.key, p.uci, p.san, p.number, p.turn, p.clock, p.phase] for p in self.points]
        return zlib.compress(json.dumps([points, self.last, self.opening, self.initial_fen], ensure_ascii=False,
                                        separators=(",", ":")).encode(), level=3)

    @classmethod
    def decode(cls, history, data):
        points, last, name, initial = json.loads(zlib.decompress(data))
        return cls(history, tuple(Point(*p) for p in points), last, name, initial)


def mate_change(before, after, turn):
    first, last = mating_side(before), mating_side(after)
    if first == turn and last != turn:
        return "Мат упущен"
    if last and last != turn and first != last:
        return "Мат допущен"
    return "Другие матовые линии" if first or last else ""


@dataclass(frozen=True, slots=True)
class Score:
    expected_white: float
    cp: int | None
    label: str
    drop: float | None
    mate: str
    terminal: str
    category: str = ""
    status: str = ""


@dataclass(frozen=True, slots=True)
class Record:
    line: Line
    report_id: int = 0
    scores: tuple[Score, ...] = ()
    profile_key: str = field(default="", compare=False)
    revisions: tuple[int, ...] = field(default=(), compare=False, repr=False)
    rules: str = RULES
    checks: dict = field(default_factory=dict, compare=False, repr=False)
    check_revision: int | None = field(default=None, compare=False, repr=False)

    def matches(self, ply, raw):
        """In-process snapshot only. A replacement can keep the same report ID and grade."""
        return 0 <= ply < len(self.revisions) and self.revisions[ply] == hash(raw)


def scored(line, report_id, evals, *, profile_key="", revisions=(), rules=RULES,
           checks=None, check_revision=None):
    """Only attach one coherent report, with a value at each position."""
    if len(evals) != len(line.points) + 1 or any(i not in evals for i in range(len(line.points) + 1)):
        return Record(line)
    values = []
    checks = checks or {}
    board = chess.Board(line.initial_fen)
    for ply in range(len(evals)):
        ev = evals[ply]
        key = line.points[ply].key if ply < len(line.points) else line.last
        if not valid_score(ev) or (not ply and ev.fen != line.initial_fen):
            return Record(line)
        mate, drop, category, status = "", None, "", ""
        if ply:
            before, point = evals[ply - 1], line.points[ply - 1]
            move = chess.Move.from_uci(point.uci)
            if ply in checks and rules == RULES:
                result = assess(board, move, before, ev, next_key=key, rules=rules,
                                checks=checks[ply]).result
            else:
                result = grade_pair(board, move, before, ev, next_key=key, rules=rules)
            if result.reason == "position":
                return Record(line)
            category, status = result.category, result.status
            board.push(move)
            mate = mate_change(before, ev, point.turn)
            if not mate:
                drop = loss(before, ev, point.uci, point.turn)
        values.append(Score(expected(ev, "w"), ev.cp, ev.label, drop, mate, ev.terminal, category, status))
    return Record(line, report_id, tuple(values), profile_key, revisions, rules, checks, check_revision)


def load_record(db, row, profile_key, *, rules=RULES):
    saved = None
    line = None
    if row["data"]:
        try:
            line = Line.decode(row["history"], row["data"])
        except (ValueError, KeyError, TypeError, zlib.error):
            # The index is disposable. Rebuild a damaged entry from the original PGN.
            row = db.execute("SELECT id,pgn,control FROM games WHERE id=?", (row["id"],)).fetchone()
    if line is None:
        line = Line.read(row["pgn"], row["control"])
        saved = (row["id"], INDEX_VERSION, line.history, line.encode())
    if not profile_key:
        return Record(line), saved
    report = db.execute("""SELECT id FROM reports WHERE game_id=? AND history=? AND profile_key=?
                       AND status='complete' AND total=?""",
                        (row["id"], line.history, profile_key, len(line.points) + 1)).fetchone()
    if not report:
        return Record(line), saved
    positions = db.execute("SELECT ply,evaluation FROM positions WHERE report_id=? ORDER BY ply", (report[0],))
    try:
        values, revisions = {}, []
        for ply, item in positions:
            values[ply] = Evaluation.from_dict(json.loads(item))
            revisions.append(hash(item))
        rows = check_rows(db, report[0]) if rules == RULES else None
        checks = load_checks(db, report[0], values, rows=rows) if rows else {}
        return scored(line, report[0], values, profile_key=profile_key, revisions=tuple(revisions),
                      rules=rules, checks=checks, check_revision=hash(rows) if rows is not None else None), saved
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return Record(line), saved
