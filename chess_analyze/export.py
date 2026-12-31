"""Create a separate PGN from the analysed main line. Never mutate the source."""

import chess
import chess.engine
import chess.pgn

from .checks import assess
from .engine import Evaluation
from .explanations import explain, explanation_version, legal_line
from .grading import LABELS, RULES


def add_score(node: chess.pgn.GameNode, ev: Evaluation | None):
    if not ev or ev.terminal:
        return
    score = chess.engine.Mate(ev.mate) if ev.mate is not None else chess.engine.Cp(ev.cp)
    node.set_eval(chess.engine.PovScore(score, chess.WHITE), ev.depth or None)


def annotated_pgn(game: chess.pgn.Game, positions: dict[int, Evaluation], engine: str,
                  study=None, only_current=False, *, with_comments=False, rules=RULES, checks=None) -> str:
    output = chess.pgn.Game(headers=game.headers)
    output.headers["Annotator"] = "ChessAnalyze" + (" / " + engine if engine else "")
    if with_comments:
        output.headers["Annotator"] += f" / правила {rules} / пояснения {explanation_version(rules)}"
        if not positions.get(0):
            raise ValueError("Для пояснений нужен полный разбор.")
    board = game.board()
    current = output
    add_score(current, positions.get(0))
    for ply, original in enumerate(game.mainline(), 1):
        parent = current
        current = parent.add_variation(original.move)
        if (time := original.clock()) is not None:
            current.set_clock(time)
        before, after = positions.get(ply - 1), positions.get(ply)
        if with_comments:
            decision = assess(board, original.move, before, after, rules=rules,
                              checks=(checks or {}).get(ply, ()))
            result = decision.result
            if result.key == "pending" or result.reason in ("position", "invalid"):
                raise ValueError("Не все позиции отчёта доступны. Завершите разбор.")
            before = decision.effective.before
            info = explain(board, original.move, before, decision.effective.after, result)
            title = LABELS[result.category][0]
            if result.status == "confirmed":
                title += f" (подтверждено из одной позиции, {decision.effective.nodes} узлов)"
            elif result.status == "neutral":
                title += f" (проверено из одной позиции, {decision.effective.nodes} узлов)"
            elif result.status == "provisional":
                title += " (предварительно)"
            elif result.status == "disputed":
                title += " (" + " / ".join(LABELS[m.result.key][0] for m in decision.readings) + ")"
            drop = None if result.key in ("best", "check", "edge") else result.drop
            current.comments.append(f"{title}. {info.comment(drop)}")
        add_score(current, after)

        if before and before.pv and before.pv[0] != original.move.uci() and (moves := legal_line(board, before)):
            parent.add_line(moves)
        board.push(original.move)

    if study is not None:
        study.annotate(output, only_current)
    return output.accept(chess.pgn.StringExporter(columns=96)) + "\n"
