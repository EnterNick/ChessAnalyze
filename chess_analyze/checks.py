"""Comparable searches from the same root. No UI, database or saved labels."""

import asyncio
from dataclasses import dataclass, replace

import chess
import chess.engine

from .engine import Budget, EngineError, Evaluation, Profile, evaluate, stockfish, terminal_eval
from .grading import CLASSIC, RULES, UNRATED, Grade, grade, grade_pair, valid_score


class CheckBudget(Budget):
    # A full report stops at 10M. Explicitly requested checks can go deeper.
    MAX_NODES = 30_000_000


def next_budget(base, previous=(), *, automatic=False):
    """The first control is bounded, the optional tie-break must be deeper."""
    if len(previous) >= 2 or (automatic and previous):
        return None
    if previous:
        nodes = min(CheckBudget.MAX_NODES, 10 * base.nodes)
    elif base.nodes < Budget.MAX_NODES:
        nodes = min(3 * base.nodes, Budget.MAX_NODES)
    elif not automatic:
        nodes = 20_000_000
    else:
        return None
    return CheckBudget(nodes=nodes, threads=1, hash_mb=base.hash_mb)


@dataclass(frozen=True, slots=True)
class Check:
    """Raw, white-oriented scores from a single root, one per distinct move."""
    profile: Profile
    best: Evaluation
    played: Evaluation | None = None

    def valid_for(self, board, move):
        if self.profile.budget.threads != 1 or not board.is_legal(move) or not _usable(board, self.best):
            return False
        if self.best.pv[0] == move.uci():
            return self.played is None
        return _usable(board, self.played) and self.played.pv[0] == move.uci()

    def pair(self, board, move):
        """Adapt root B to an after-move frame for PV navigation and mate distance."""
        best, played = self.best, self.played or self.best
        pos = board.copy()
        pos.push(move)
        if terminal := terminal_eval(pos):
            return best, terminal
        mate = played.mate
        if mate and (mate > 0) == board.turn:
            mate += -1 if board.turn else 1
        after = replace(played, fen=pos.fen(), pv=played.pv[1:], mate=mate)
        return best, after


def _usable(board, ev):
    if (not ev or not valid_score(ev) or ev.terminal or not ev.pv or ev.fen != board.fen()
            or not ev.depth or not ev.nodes):
        return False
    if ev.mate and (ev.wdl[0] - ev.wdl[2]) * ev.mate <= 0:
        return False
    pos = board.copy()
    for index, token in enumerate(ev.pv):
        if pos.is_game_over():
            break  # Some engines extend a drawn PV beyond the board result.
        try:
            if not pos.push_uci(token):
                return False
        except ValueError:
            return False
        if not index and ev.mate == (1 if board.turn else -1) and not pos.is_checkmate():
            return False
    return True


@dataclass(frozen=True, slots=True)
class Measurement:
    result: Grade
    before: Evaluation | None
    after: Evaluation | None
    nodes: int = 0


@dataclass(frozen=True, slots=True)
class Assessment:
    result: Grade
    readings: tuple[Measurement, ...]

    @property
    def effective(self):
        # A disputed pair is not allowed to replace a report's recommendation.
        if self.result.status in ("confirmed", "neutral"):
            return self.readings[-1]
        return self.readings[0]


def checkable(result):
    return result.rules == RULES and result.key not in (
        "forced", "pending", "missing", "mate", "edge") and result.status != "confirmed"


def _root_score(ev, turn):
    # Compare mate distances before adapting the played line to the next ply.
    score = chess.engine.Mate(ev.mate) if ev.mate is not None else chess.engine.Cp(ev.cp)
    return score if turn else -score


def _measure(board, move, check):
    if not check.valid_for(board, move):
        return None
    a, b = check.pair(board, move)
    result = grade(board, move, a, b)
    if result.key in ("missing", "pending"):
        return None
    # The free search may overlook a stronger played move. This round cannot
    # certify a category, even if the bounded difference looks small.
    if check.played and ((result.signed is not None and result.signed < 0)
                         or _root_score(check.played, board.turn) > _root_score(check.best, board.turn)):
        result = replace(result, key="check", status="base", reason="reversed")
    return Measurement(result, a, b, check.profile.budget.nodes)


def assess(board, move, before, after, *, rules=RULES, checks=(), next_key=None, damaged=False):
    """Apply one version of the rules, never average searches or pick a favourite."""
    if damaged:
        base = Grade("missing", "invalid", rules=rules)
    elif next_key is None:
        base = grade(board, move, before, after, rules=rules)
    else:
        base = grade_pair(board, move, before, after, rules=rules, next_key=next_key)
    readings = [Measurement(base, before, after)]
    if rules == CLASSIC or not checks or not checkable(base):
        return Assessment(base, tuple(readings))
    for check in checks:
        reading = _measure(board, move, check)
        if not reading or reading.nodes <= readings[-1].nodes:
            break
        readings.append(reading)
    if len(readings) == 1:
        return Assessment(base, tuple(readings))
    previous, latest = (m.result for m in readings[-2:])
    if latest.key == previous.key and latest.key not in UNRATED:
        result = replace(latest, status="confirmed")
    elif latest.key == previous.key == "edge":
        result = replace(latest, status="neutral")
    else:
        result = Grade("disputed", "disagreement", status="disputed")
    return Assessment(result, tuple(readings))


def automatic_plies(game, values, budget, completed=()):
    """Reserve at most 15% for whole three-search rounds, once per new report."""
    control = next_budget(budget, automatic=True)
    if not control:
        return []
    capacity = (15 * len(values) * budget.nodes) // (100 * 3 * control.nodes)
    if not capacity:
        return []
    board = game.board()
    candidates = []
    for ply, move in enumerate(game.mainline_moves(), 1):
        result = grade(board, move, values.get(ply - 1), values.get(ply))
        if ply not in completed and (result.key == "check" or result.status == "provisional"):
            priority = 0 if result.key == "check" else 1 if result.key == "blunder" else 2
            candidates.append((priority, -(result.drop or 0), ply))
        board.push(move)
    return [ply for _, _, ply in sorted(candidates)[:capacity]]


async def search_root(engine, target, profile, priority=None):
    """Choose freely, then give each alternative the full, fresh node budget."""
    async def yield_to_probe():
        while priority is not None and priority.is_set():
            await asyncio.sleep(0.05)

    async def search(restrict):
        await yield_to_probe()
        value = await evaluate(engine, target.board, profile.budget, fresh=True, restrict=restrict)
        if not _usable(target.board, value) or value.pv[0] != restrict.uci():
            raise EngineError("Stockfish не вернул полную оценку запрошенного хода.")
        return value

    # At a node limit the final bestmove can differ from the last exact PV.
    # Only use the move itself. Never use a bound as either side of the pair.
    await yield_to_probe()
    async with asyncio.timeout(120):
        limit = chess.engine.Limit(nodes=profile.budget.nodes)
        with await engine.analysis(target.board, limit, game=object()) as selection:
            choice = (await selection.wait()).move
    if not choice or not target.board.is_legal(choice):
        raise EngineError("Stockfish не вернул допустимый лучший ход.")
    best = await search(choice)
    played = await search(target.move) if choice != target.move else None
    return Check(profile, best, played)


async def run_checks(path, base, budget, targets, send, priority):
    async with stockfish(path, budget) as (engine, profile):
        if profile.engine_key != base.engine_key:
            raise EngineError("Этот отчёт создан другой сборкой или сетью Stockfish. "
                              "Откройте отчёт текущего движка или разберите партию заново.")
        for target in targets:
            send("checking", target.ply)
            result = await search_root(engine, target, profile, priority)
            send("checked", (target, result))
    return "checked"
