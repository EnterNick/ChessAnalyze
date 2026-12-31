"""Store raw root searches apart from reports, interactive lines and labels."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256

import chess

from .checks import Check, CheckBudget, automatic_plies, next_budget
from .engine import Evaluation, Profile
from .game import fingerprint, parse_pgn

PROTOCOL = "single-root-1"


def _source(history, key, ply, a, b):
    # The history covers the initial board and every UCI move. A report id can
    # survive a repair of either position, so bind both exact evaluations too.
    data = [PROTOCOL, history, key, ply, asdict(a), asdict(b)]
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Target:
    ply: int
    board: chess.Board
    move: chess.Move
    source: str


def targets(game, history, key, values, plies):
    board = game.board()
    wanted = set(plies)
    result = {}
    for ply, move in enumerate(game.mainline_moves(), 1):
        if ply in wanted:
            stamp = _source(history, key, ply, values[ply - 1], values[ply])
            result[ply] = Target(ply, board.copy(), move, stamp)
        if len(result) == len(wanted):
            break
        board.push(move)
    return tuple(result[p] for p in plies)


def check_rows(db, report):
    return tuple(tuple(row) for row in db.execute("""
        SELECT ply,source,profile_key,profile,searches FROM move_checks
        WHERE report_id=? ORDER BY ply,profile_key""", (report,)))


def _compatible(base, profile):
    return (profile.engine_key == base.engine_key and profile.budget.hash_mb == base.budget.hash_mb
            and profile.budget.threads == 1 and profile.budget.nodes > base.budget.nodes)


def load_checks(db, report, values, *, rows=None):
    rows = check_rows(db, report) if rows is None else rows
    if not rows:
        return {}
    header = db.execute("""SELECT history,profile_key,profile,total FROM reports
                           WHERE id=? AND status='complete'""", (report,)).fetchone()
    if not header or header[3] != len(values):
        return {}
    history, key, raw, _ = header
    base = Profile.from_json(raw, key)
    if not base:
        return {}
    return _decode(rows, history, base, values)


def _decode(rows, history, base, values):
    grouped = {}
    for ply, source, check_key, profile_text, data in rows:
        if type(ply) is not int or ply not in values or ply - 1 not in values:
            continue
        if source != _source(history, base.key, ply, values[ply - 1], values[ply]):
            continue
        profile = Profile.from_json(profile_text, check_key, budget_type=CheckBudget)
        if not profile or not _compatible(base, profile):
            continue
        try:
            items = json.loads(data)
            if not isinstance(items, list) or len(items) != 2 or items[0] is None:
                continue
            check = Check(profile, *(Evaluation.from_dict(item) if item is not None else None
                                     for item in items))
            board = chess.Board(values[ply - 1].fen)
            move = board.parse_uci((check.played or check.best).pv[0])
            if not check.valid_for(board, move):
                continue
            board.push(move)
            if board.fen() != values[ply].fen:
                continue
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
            continue
        grouped.setdefault(ply, []).append(check)
    result = {}
    for ply, checks in grouped.items():
        valid = []
        for check in sorted(checks, key=lambda c: c.profile.budget.nodes):
            if check.profile.budget == next_budget(base.budget, valid):
                valid.append(check)
        if valid:
            result[ply] = tuple(valid)
    return result


def save_check(db, game_id, report, target, check):
    """Late results cannot overwrite an unrelated, replaced or partial report."""
    if not check.valid_for(target.board, target.move):
        return False
    row = db.execute("""
        SELECT r.history,r.profile_key,r.profile,a.evaluation,b.evaluation,g.pgn
        FROM reports r JOIN positions a ON r.id=a.report_id AND a.ply=?-1
        JOIN positions b ON r.id=b.report_id AND b.ply=?
        JOIN games g ON g.id=r.game_id
        WHERE r.id=? AND r.game_id=? AND r.status='complete'""",
                     (target.ply, target.ply, report, game_id)).fetchone()
    if not row:
        return False
    history, key, raw, a, b, text = row
    base = Profile.from_json(raw, key)
    if not base or not _compatible(base, check.profile):
        return False
    try:
        game = parse_pgn(text)
        if history != fingerprint(game):
            return False
        values = {target.ply - 1: Evaluation.from_dict(json.loads(a)),
                  target.ply: Evaluation.from_dict(json.loads(b))}
        expected, = targets(game, history, key, values, [target.ply])
        if (target.source != expected.source or target.move != expected.move or
                target.board.fen() != expected.board.fen() or target.board.move_stack != expected.board.move_stack):
            return False
    except (ValueError, KeyError, TypeError, RecursionError):
        return False
    previous = _decode(check_rows(db, report), history, base, values).get(target.ply, ())
    if check.profile.budget != next_budget(base.budget, previous):
        return False
    scores = [asdict(ev) if ev else None for ev in (check.best, check.played)]
    with db:
        # A broken cache row is replaceable. A valid round would have advanced
        # the required budget above, so cannot be counted twice or overwritten.
        cursor = db.execute("INSERT OR REPLACE INTO move_checks VALUES(?,?,?,?,?,?)",
                            (report, target.ply, target.source, check.profile.key,
                             check.profile.as_json(), json.dumps(scores)))
    return bool(cursor.rowcount)


@dataclass(frozen=True, slots=True)
class Plan:
    base: Profile
    budget: CheckBudget
    targets: tuple[Target, ...]
    automatic: bool


def plan_checks(library, game_id, report, *, review=None):
    """Snapshot exactly the selected report on the GUI thread before searching."""
    entry = library.get_game(game_id)
    if not entry:
        raise ValueError("Партия удалена.")
    game = parse_pgn(entry.pgn)
    history = fingerprint(game)
    row = next((r for r in library.reports(game_id, history) if r["id"] == report), None)
    if not row or row["status"] != "complete" or row["count"] != row["total"]:
        raise ValueError("Для проверки хода завершите разбор партии.")
    base = Profile.from_json(row["profile"], row["profile_key"])
    values = library.positions(report)
    if (not base or row["total"] != sum(1 for _ in game.mainline_moves()) + 1
            or set(values) != set(range(row["total"]))):
        raise ValueError("Отчёт повреждён. Повторите разбор.")
    checks = load_checks(library.db, report, values)
    if review is None:
        plies = automatic_plies(game, values, base.budget, checks)
        if not plies:
            return None
        budget = next_budget(base.budget, automatic=True)
    else:
        ply = review.ply
        if not 0 < ply < len(values) or review.history != history or values != review.evals:
            raise ValueError("Позиции изменились. Откройте отчёт заново.")
        if checks.get(ply) != review.checks.get(ply):
            raise ValueError("Проверки изменились. Откройте отчёт заново.")
        budget = next_budget(base.budget, checks.get(ply, ()))
        if not budget or not review.can_check:
            raise ValueError("Для этого хода проверка недоступна.")
        plies = [ply]
    selected = targets(game, history, base.key, values, plies)
    return Plan(base, budget, selected, review is None)
