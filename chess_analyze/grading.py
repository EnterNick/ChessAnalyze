"""Deterministic move categories for a single Stockfish report.

Keep these rules separate from the engine profile. Changing a label or a boundary
must not invalidate an expensive search or change the 1.6 loss metrics.
"""

import math
from dataclasses import dataclass, replace

import chess

from .engine import Evaluation, loss

CLASSIC = "1.7-r1"
RULES = "1.10-r1"
# Stable codes for filters. The sign always has an accompanying accessible name.
LABELS = {
    "best": ("Лучший", "★", "#006b63"),
    "excellent": ("Отличный", "!", "#137653"),
    "good": ("Хороший", "✓", "#356686"),
    "inaccuracy": ("Неточность", "?!", "#875900"),
    "mistake": ("Ошибка", "?", "#a64514"),
    "blunder": ("Зевок", "??", "#b52d36"),
    "possible_blunder": ("Возможный зевок", "≈", "#875900"),
    "possible_mistake": ("Возможная ошибка", "≈", "#875900"),
    "possible_inaccuracy": ("Возможная неточность", "≈", "#875900"),
    "allowed": ("Мат допущен", "М?", "#9e294b"),
    "missed": ("Мат упущен", "×М", "#963658"),
    "found": ("Мат найден", "+М", "#135d83"),
    "kept": ("Мат сохранён", "М", "#315b97"),
    "mating": ("Матовая линия", "→М", "#645582"),
    "mate": ("Мат", "#", "#006b63"),
    "forced": ("Вынужденный", "→", "#53677b"),
    "edge": ("Край шкалы", "↘", "#53677b"),
    "disputed": ("Оценки расходятся", "≈", "#635182"),
    "check": ("Нужна проверка", "≈", "#635182"),
    "missing": ("Нет оценки", "–", "#53677b"),
    "pending": ("Ещё не рассчитано", "…", "#53677b"),
}
PROVISIONAL = frozenset(key for key in LABELS if key.startswith("possible_"))
UNRATED = PROVISIONAL | {"missing", "pending", "check", "edge", "disputed"}
ERRORS = frozenset(("inaccuracy", "mistake", "blunder", "allowed", "missed"))
THRESHOLDS = ((1, "excellent"), (3, "good"), (8, "inaccuracy"), (20, "mistake"))
# Strict WDL floors (percentage points), inclusive smooth floors, most severe first.
GATES = ((20, 10, "blunder"), (8, 5, "mistake"), (3, 1, "inaccuracy"))
EDGE_PERCENT = 5
EDGE_CP = 150


def badge(key):
    title, sign, color = LABELS[key]
    return {"key": key, "title": title, "sign": sign, "color": color, "rated": key not in UNRATED}


def _half_points(ev, side):
    return 2 * ev.wdl[0 if side == "w" else 2] + ev.wdl[1]


def expected(ev, side):
    return _half_points(ev, side) / 20


def position_scale(cp):
    """Lichess Win% curve. This is a scale for CP, not a second WDL estimate."""
    # Saturation avoids exp overflow, including on malformed external scores.
    if abs(cp) > 200_000:
        return 100.0 if cp > 0 else 0.0
    return 100 / (1 + math.exp(-0.00368208 * cp))


def mating_side(ev):
    if ev.mate:
        return "w" if ev.mate > 0 else "b"
    return {"1-0": "w", "0-1": "b"}.get(ev.terminal, "")


@dataclass(frozen=True, slots=True)
class Grade:
    key: str
    reason: str = ""
    drop: float | None = None
    smooth: float | None = None
    signed: float | None = None
    status: str = "base"
    rules: str = RULES

    @property
    def category(self):
        """Only settled decisions belong to the main counters and error filters."""
        return "possible_" + self.key if self.status == "provisional" else self.key

    def badge(self):
        return {**badge(self.category), "status": self.status, "candidate": self.key}


def numeric(drop, smooth=None):
    # Compare in percentage points before any presentation rounding.
    if smooth is not None:
        for minimum, floor, key in GATES:
            if drop > minimum and smooth >= floor:
                return key
        return "good" if drop > 1 else "excellent"
    for boundary, key in THRESHOLDS:
        if drop <= boundary:
            return key
    return "blunder"


def _dual_grade(before, after, turn, best):
    # Subtract integer half-points first. Subtracting rounded expectations can
    # put a move on the wrong side of an exact boundary (e.g. 8.00).
    signed = (_half_points(before, turn) - _half_points(after, turn)) / 20
    drop = max(0.0, signed)
    sign = 1 if turn == "w" else -1
    a = before.cp * sign
    # Only a verified board draw can reach this branch without numeric CP.
    b = 0 if after.terminal else after.cp * sign
    smooth = max(0.0, position_scale(a) - position_scale(b))

    if (signed < -8 or (best and signed > 8) or (signed > 8 and smooth < 1)
            or (signed < 0 and smooth >= 10)):
        return Grade("check", "divergent", drop, smooth, signed)
    if best:
        return Grade("best", "", drop, smooth, signed)
    if drop <= 3:
        low, high = sorted((expected(before, turn), expected(after, turn)))
        edge = high <= EDGE_PERCENT or low >= 100 - EDGE_PERCENT
        if edge and (smooth >= 5 or a - b >= EDGE_CP):
            return Grade("edge", "ahead" if low >= 100 - EDGE_PERCENT else "behind",
                         drop, smooth, signed)
        if smooth >= 5:
            return Grade("check", "divergent", drop, smooth, signed)
    key = numeric(drop, smooth)
    reason = "limited" if key != numeric(drop) else ""
    uncertain = drop >= 15 and not (drop > 30 and smooth >= 15)
    return Grade(key, reason, drop, smooth, signed, "provisional" if uncertain else "base")


def only_move(board):
    moves = board.generate_legal_moves()
    return next(moves, None) is not None and next(moves, None) is None


def valid_score(ev):
    if (not isinstance(ev.wdl, (tuple, list)) or len(ev.wdl) != 3
            or any(type(n) is not int or n < 0 for n in ev.wdl) or sum(ev.wdl) != 1000
            or not isinstance(ev.fen, str) or not isinstance(ev.terminal, str)
            or not isinstance(ev.pv, (tuple, list)) or not all(isinstance(m, str) for m in ev.pv)
            or type(ev.depth) is not int or ev.depth < 0 or type(ev.nodes) is not int or ev.nodes < 0):
        return False
    if ev.terminal:
        return ev.terminal in ("1-0", "0-1", "1/2-1/2") and ev.cp is ev.mate is None
    if ev.mate is not None:
        return type(ev.mate) is int and ev.mate != 0 and ev.cp is None
    return type(ev.cp) is int


def _mate_grade(before, after, turn, best):
    first, last = mating_side(before), mating_side(after)
    if after.terminal and last == turn:
        return Grade("mate")
    if last and last != turn and first != last:
        if best:
            return Grade("check", "conflict")
        return Grade("allowed", "reversal" if first == turn else "")
    if first == turn and last != turn:
        return Grade("check", "conflict") if best else Grade("missed")
    if last == turn:
        return Grade("kept" if first == turn else "found")
    if first:
        return Grade("mating", "remains" if last else "disappeared")
    return None


def grade(board: chess.Board, move: chess.Move, before: Evaluation | None,
          after: Evaluation | None, *, rules=RULES) -> Grade:
    """Evaluate the mover's decision. Never consume a move from the caller's board."""
    if before is None or after is None:
        return Grade("pending", rules=rules)
    if not valid_score(before) or not valid_score(after):
        return Grade("missing", "invalid", rules=rules)
    if before.fen != board.fen():
        return Grade("missing", "position", rules=rules)
    return grade_pair(board, move, before, after, rules=rules)


def grade_pair(board, move, before, after, *, next_key=None, rules=RULES):
    """Both values are typed and the starting FEN is verified by the caller.

    A replay can reuse the four EPD fields already indexed from the same
    history. Still check the move counters, the ending and the actual PV.
    """
    if rules not in (CLASSIC, RULES):
        raise ValueError("Неизвестная версия правил оценки ходов.")
    result = _grade_pair(board, move, before, after, next_key, rules)
    return replace(result, rules=rules) if rules == CLASSIC else result


def _grade_pair(board, move, before, after, next_key, rules):
    if not board.is_legal(move) or before.terminal:
        return Grade("missing", "position")
    turn = "w" if board.turn else "b"
    board.push(move)
    try:
        fen = (board.fen() if next_key is None else
               f"{next_key} {board.halfmove_clock} {board.fullmove_number}")
        if after.fen != fen:
            return Grade("missing", "position")
        outcome = board.outcome()
        if (outcome.result() if outcome else "") != after.terminal:
            return Grade("check", "conflict")
        if outcome:
            wdl = {True: (1000, 0, 0), False: (0, 0, 1000), None: (0, 1000, 0)}
            if after.wdl != wdl[outcome.winner]:
                return Grade("check", "conflict")
    finally:
        board.pop()
    best = bool(before.pv and move.uci() == before.pv[0])
    if before.pv and not best:
        try:
            if not board.parse_uci(before.pv[0]):
                return Grade("missing", "line")
        except ValueError:
            return Grade("missing", "line")
    for ev in (before, after):
        if ev.mate and (ev.wdl[0] - ev.wdl[2]) * ev.mate <= 0:
            return Grade("check", "conflict")
    if only_move(board):
        return Grade("forced")
    if special := _mate_grade(before, after, turn, best):
        return special
    if not before.pv:
        return Grade("missing", "line")
    if rules == RULES:
        return _dual_grade(before, after, turn, best)
    drop = loss(before, after, move.uci(), turn)
    if best:
        return Grade("best", drop=drop)
    # Near either extreme, WDL can barely change despite a large decline in cp.
    if drop <= 3:
        a, b = expected(before, turn), expected(after, turn)
        edge = max(a, b) <= EDGE_PERCENT or min(a, b) >= 100 - EDGE_PERCENT
        if edge and (after.cp is None or (before.cp - after.cp) * (1 if board.turn else -1) >= EDGE_CP):
            return Grade("check", "saturated", drop)
    return Grade(numeric(drop), drop=drop)
