"""Deterministic move categories for a single Stockfish report.

Keep these rules separate from the engine profile. Changing a label or a boundary
must not invalidate an expensive search or change the 1.6 loss metrics.
"""

from dataclasses import dataclass

import chess

from .engine import Evaluation, loss

RULES = "1.7-r1"
# Stable codes for filters. The sign always has an accompanying accessible name.
LABELS = {
    "best": ("Лучший", "★", "#006b63"),
    "excellent": ("Отличный", "!", "#137653"),
    "good": ("Хороший", "✓", "#356686"),
    "inaccuracy": ("Неточность", "?!", "#875900"),
    "mistake": ("Ошибка", "?", "#a64514"),
    "blunder": ("Зевок", "??", "#b52d36"),
    "allowed": ("Мат допущен", "М?", "#9e294b"),
    "missed": ("Мат упущен", "×М", "#963658"),
    "found": ("Мат найден", "+М", "#135d83"),
    "kept": ("Мат сохранён", "М", "#315b97"),
    "mating": ("Матовая линия", "→М", "#645582"),
    "mate": ("Мат", "#", "#006b63"),
    "forced": ("Вынужденный", "→", "#53677b"),
    "check": ("Нужна проверка", "≈", "#635182"),
    "missing": ("Нет оценки", "–", "#53677b"),
    "pending": ("Ещё не рассчитано", "…", "#53677b"),
}
UNRATED = frozenset(("missing", "pending", "check"))
ERRORS = frozenset(("inaccuracy", "mistake", "blunder", "allowed", "missed"))
THRESHOLDS = ((1, "excellent"), (3, "good"), (8, "inaccuracy"), (20, "mistake"))
EDGE_PERCENT = 5
EDGE_CP = 150


def badge(key):
    title, sign, color = LABELS[key]
    return {"key": key, "title": title, "sign": sign, "color": color, "rated": key not in UNRATED}


def expected(ev, side):
    return (2 * ev.wdl[0 if side == "w" else 2] + ev.wdl[1]) / 20


def mating_side(ev):
    if ev.mate:
        return "w" if ev.mate > 0 else "b"
    return {"1-0": "w", "0-1": "b"}.get(ev.terminal, "")


@dataclass(frozen=True, slots=True)
class Grade:
    key: str
    reason: str = ""
    drop: float | None = None


def numeric(drop):
    # Compare in percentage points before any presentation rounding.
    for boundary, key in THRESHOLDS:
        if drop <= boundary:
            return key
    return "blunder"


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
          after: Evaluation | None) -> Grade:
    """Evaluate the mover's decision. Never consume a move from the caller's board."""
    if before is None or after is None:
        return Grade("pending")
    if not valid_score(before) or not valid_score(after):
        return Grade("missing", "invalid")
    if before.fen != board.fen():
        return Grade("missing", "position")
    return grade_pair(board, move, before, after)


def grade_pair(board, move, before, after, *, next_key=None):
    """Both values are typed and the starting FEN is verified by the caller.

    A replay can reuse the four EPD fields already indexed from the same
    history. Still check the move counters, the ending and the actual PV.
    """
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
    drop = loss(before, after, move.uci(), turn)
    if drop is None:
        return Grade("missing", "line")
    if best:
        return Grade("best", drop=drop)
    # Near either extreme, WDL can barely change despite a large decline in cp.
    if drop <= 3:
        a, b = expected(before, turn), expected(after, turn)
        edge = max(a, b) <= EDGE_PERCENT or min(a, b) >= 100 - EDGE_PERCENT
        if edge and (after.cp is None or (before.cp - after.cp) * (1 if board.turn else -1) >= EDGE_CP):
            return Grade("check", "saturated", drop)
    return Grade(numeric(drop), drop=drop)
