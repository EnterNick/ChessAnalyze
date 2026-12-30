"""Create a separate PGN from the analysed main line. Never mutate the source."""

import chess
import chess.engine
import chess.pgn

from .engine import Evaluation
from .explanations import EXPLANATION_RULES, explain, legal_line
from .grading import LABELS, RULES, grade


def add_score(node: chess.pgn.GameNode, ev: Evaluation | None):
    if not ev or ev.terminal:
        return
    score = chess.engine.Mate(ev.mate) if ev.mate is not None else chess.engine.Cp(ev.cp)
    node.set_eval(chess.engine.PovScore(score, chess.WHITE), ev.depth or None)


def annotated_pgn(game: chess.pgn.Game, positions: dict[int, Evaluation], engine: str,
                  study=None, only_current=False, *, with_comments=False) -> str:
    output = chess.pgn.Game(headers=game.headers)
    output.headers["Annotator"] = "ChessAnalyze" + (" / " + engine if engine else "")
    if with_comments:
        output.headers["Annotator"] += f" / правила {RULES} / пояснения {EXPLANATION_RULES}"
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
            result = grade(board, original.move, before, after)
            if result.key == "pending" or result.reason in ("position", "invalid"):
                raise ValueError("Не все позиции отчёта доступны. Завершите разбор.")
            info = explain(board, original.move, before, after, result)
            current.comments.append(f"{LABELS[result.key][0]}. {info.comment(result.drop)}")
        add_score(current, after)

        if before and before.pv and before.pv[0] != original.move.uci() and (moves := legal_line(board, before)):
            parent.add_line(moves)
        board.push(original.move)

    if study is not None:
        study.annotate(output, only_current)
    return output.accept(chess.pgn.StringExporter(columns=96)) + "\n"
