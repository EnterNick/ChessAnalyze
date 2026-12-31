"""Compare saved reports without moving the replay cursor or choosing a profile."""

import sqlite3
from dataclasses import dataclass

from .check_store import load_checks
from .checks import assess
from .engine import Profile, terminal_eval
from .explanations import legal_line, number, step_title
from .grading import LABELS, RULES


@dataclass(frozen=True)
class Column:
    profile: Profile
    title: str
    drop: str
    score: str
    best: tuple
    reply: tuple
    source: str = ""

    @property
    def limit(self):
        return f"{self.profile.budget.nodes:,}".replace(",", " ")

    @property
    def resources(self):
        budget = self.profile.budget
        return f"{budget.threads} пот. · {budget.hash_mb} МиБ"


def _broken_line(root, score, line):
    if len(line) == len(score.pv):
        return False
    # Stockfish can continue moving kings past a draw by insufficient material.
    # Ignore anything after the result, but never skip an illegal move in play.
    if not line:
        return True
    pos = root.copy()
    for move in line:
        pos.push(move)
    return not pos.is_game_over()


def _column(library, row, review, board, after, active):
    if row["status"] != "complete" or row["count"] != row["total"]:
        return None, "не завершён"
    if row["total"] != len(review.frames):
        return None, "не соответствует партии"
    profile = Profile.from_json(row["profile"], row["profile_key"])
    if not profile:
        return None, "содержит повреждённые настройки"
    values = library.positions(row["id"], review.frames)
    if len(values) != row["total"]:
        return None, "содержит повреждённые оценки или другие позиции"
    ply = review.ply
    a, b = values[ply - 1], values[ply]
    if active and (a != review.evals.get(ply - 1) or b != review.evals.get(ply)):
        return None, "изменился. Откройте его заново"

    checks = load_checks(library.db, row["id"], values) if review.rules == RULES else {}
    if active and checks.get(ply) != review.checks.get(ply):
        return None, "изменился. Откройте его заново"
    decision = assess(board, review.frames[ply].move, a, b,
                      rules=review.rules, checks=checks.get(ply, ()))
    result = decision.result
    a, b = decision.effective.before, decision.effective.after
    best, reply = legal_line(board, a), legal_line(after, b)
    if result.key == "missing" or _broken_line(board, a, best) or _broken_line(after, b, reply):
        return None, "содержит неполную или повреждённую линию"
    # A legitimate search can discover a mate one ply after its own best move.
    # That is still a comparable "Нужна проверка", unlike an impossible result.
    if result.reason == "conflict" and (b.terminal or after.is_game_over()) and b != terminal_eval(after):
        return None, "содержит противоречивые оценки"
    drop = "—" if result.drop is None else number(result.drop) + " п.п."
    source = ""
    if review.rules == RULES:
        source = "По отчёту"
        if result.status == "confirmed":
            source = f"Подтверждена · {decision.effective.nodes:,} узл.".replace(",", " ")
        elif result.status == "neutral":
            source = f"Проверка · {decision.effective.nodes:,} узл.".replace(",", " ")
        elif result.status == "disputed":
            source = "Расхождение · показан отчёт"
    return Column(profile, LABELS[result.category][0], drop, f"{a.label} → {b.label}", best, reply, source), ""


def _difference(root, left, right):
    """Compare only like roots and only the recorded, legally replayed moves."""
    if root.is_stalemate():
        return "Пат. Ответа нет."
    if root.is_checkmate():
        return "Мат. Ответа нет."
    if root.is_game_over():
        return "Партия завершена. Ответа нет."
    if not left or not right:
        return "Недостаточно ходов для сравнения."
    pos = root.copy()
    common = []
    for a, b in zip(left, right):
        if a.uci() != b.uci():
            prefix = "После " + " ".join(common) + " — " if common else ""
            return prefix + step_title(pos, a) + " или " + step_title(pos, b) + "."
        common.append(step_title(pos, a))
        pos.push(a)
    if len(left) == len(right):
        return f"Записанные ходы совпадают до {common[-1]} включительно."
    shorter, longer = ("первом", right) if len(left) < len(right) else ("втором", left)
    return (f"В {shorter} отчёте линия заканчивается на {common[-1]}. "
            f"В другом следует {step_title(pos, longer[len(common)])}.")


def _conditions(left, right):
    different = [name for name, a, b in (
        ("движок", left.name, right.name),
        ("сборка", left.build, right.build),
        ("сети", left.networks, right.networks),
        ("метод поиска", left.method, right.method),
        ("лимит узлов", left.budget.nodes, right.budget.nodes),
        ("потоки", left.budget.threads, right.budget.threads),
        ("память", left.budget.hash_mb, right.budget.hash_mb),
    ) if a != b]
    if not different:
        return "Условия поиска совпадают."
    if len(different) == 1:
        return "Различие в условиях поиска — " + different[0] + "."
    return "Различия в условиях поиска — " + ", ".join(different) + "."


def _first(root, line):
    return step_title(root, line[0]) if line else "—"


def _networks(profile):
    labels = []
    for saved in profile.networks:
        name, _, digest = saved.partition(":")
        labels.append(f"{name} · {digest[:8]}" if digest else name)
    return ", ".join(labels) or "—"


def _table(board, after, left, right):
    rows = [
        ["", "Открытый", "Для сравнения"],
        ["Категория", left.title, right.title],
        ["Потеря белых" if board.turn else "Потеря чёрных", left.drop, right.drop],
        ["За белых", left.score, right.score],
        ["Рекомендация", _first(board, left.best), _first(board, right.best)],
        ["Ответ", _first(after, left.reply), _first(after, right.reply)],
    ]
    if left.source or right.source:
        rows.append(["Основание", left.source, right.source])
    return rows


def _settings(left, right):
    rows = [
        ["Движок", left.profile.name, right.profile.name],
        ["Сборка", left.profile.build[:12], right.profile.build[:12]],
        ["Лимит узлов", left.limit, right.limit],
        ["Потоки и память", left.resources, right.resources],
    ]
    if left.profile.method != right.profile.method:
        rows.append(["Метод поиска", str(left.profile.method), str(right.profile.method)])
    if left.profile.networks != right.profile.networks:
        rows.append(["Сети", _networks(left.profile), _networks(right.profile)])
    return rows


def compare_reports(library, game_id, report_id, review, other_id=0):
    """Revalidate both reports on each request. Only an initial choice may default."""
    if not 0 < review.ply <= review.length or not report_id:
        return {"error": "Выберите ход в готовом отчёте."}
    board = review.game.board()
    for frame in review.frames[1:review.ply]:
        board.push(frame.move)
    played = review.frames[review.ply]
    if played.side != ("w" if board.turn else "b") or not board.is_legal(played.move):
        return {"error": "Ход не соответствует позиции."}
    after = board.copy()
    after.push(played.move)

    columns, rejected = {}, {}
    try:
        for row in library.reports(game_id, review.history):
            key = row["id"]
            column, reason = _column(library, row, review, board, after, key == report_id)
            if column:
                columns[key] = column
            else:
                rejected[key] = reason
    except sqlite3.Error:
        return {"selected": other_id, "error": "Не удалось прочитать отчёты. Повторите попытку."}

    unavailable = "удалён или не соответствует истории партии"
    left = columns.pop(report_id, None)
    if not left:
        return {"selected": other_id, "error": f"Открытый отчёт {rejected.get(report_id, unavailable)}."}
    if not other_id:
        other_id = next(iter(columns), 0)
    items = [{"id": key, "label": f"№{key} · {col.limit} узл. · {col.profile.name} · {col.resources}"}
             for key, col in columns.items()]
    data = {"items": items, "selected": other_id}
    right = columns.get(other_id)
    if not right:
        if other_id == report_id:
            data["error"] = "Этот отчёт уже открыт. Выберите другой для сравнения."
        elif other_id:
            data["error"] = f"Второй отчёт {rejected.get(other_id, unavailable)}."
        else:
            data["error"] = "Для этого хода нужен второй полный отчёт той же партии."
            if rejected:
                report, reason = next(iter(rejected.items()))
                data["error"] += f" Отчёт №{report} {reason}."
        return data
    if rejected:
        data["notice"] = " ".join(f"Отчёт №{rid} {reason}." for rid, reason in rejected.items())
    data.update(rows=_table(board, after, left, right),
                settings=_settings(left, right),
                conditions=_conditions(left.profile, right.profile),
                reply=_difference(after, left.reply, right.reply),
                instead=_difference(board, left.best, right.best))
    return data
