"""Разобрать одну завершённую партию из PGN локальным Stockfish."""

import argparse
import asyncio
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine
import chess.pgn


@dataclass(frozen=True)
class Evaluation:
    text: str
    white_points: int  # Удвоенный ожидаемый результат белых на 1000 партий.
    line: tuple[chess.Move, ...] = ()


def read_game(path):
    with path.open(encoding="utf-8-sig") as file:
        game = chess.pgn.read_game(file)
        if game is None or game.errors or not game.variations:
            raise ValueError("Нет партии с корректной записью ходов.")
        if chess.pgn.read_game(file) is not None:
            raise ValueError("В файле должна быть ровно одна партия.")

    board = game.board()
    if board.uci_variant != "chess" or board.chess960 or not board.is_valid():
        raise ValueError("Нужна корректная начальная позиция обычных шахмат.")
    if game.headers["Result"] not in {"1-0", "0-1", "1/2-1/2"}:
        raise ValueError("Для разбора нужна завершённая партия.")
    for move in game.mainline_moves():
        if board.is_game_over() or not board.is_legal(move):
            raise ValueError("В партии есть недопустимый ход.")
        board.push(move)
    if board.is_game_over() and board.result() != game.headers["Result"]:
        raise ValueError("Результат PGN противоречит конечной позиции.")
    return game


async def evaluate(engine, board, nodes):
    outcome = board.outcome()
    if outcome is not None:
        points = {chess.WHITE: 2000, chess.BLACK: 0, None: 1000}
        return Evaluation(outcome.result(), points[outcome.winner])

    # Оценка, WDL и вариант должны относиться к одной итерации поиска.
    last = None
    async with asyncio.timeout(60):
        with await engine.analysis(board, chess.engine.Limit(nodes=nodes)) as search:
            async for info in search:
                if info.get("upperbound") or info.get("lowerbound"):
                    continue
                if info.get("pv") and "score" in info and "wdl" in info:
                    last = info
    if last is None:
        raise ValueError("Нет полной оценки. Проверьте UCI_ShowWDL и лимит узлов.")

    score = last["score"].white()
    wdl = last["wdl"].white()
    label = f"#{score.mate():+d}" if score.is_mate() else f"{score.score() / 100:+.2f}"
    return Evaluation(label, 2 * wdl.wins + wdl.draws, tuple(last["pv"]))


def loss(before, after, color, move):
    # При совпадении с рекомендацией не штрафуем за колебания между поисками.
    if move == before.line[0]:
        return 0.0
    delta = before.white_points - after.white_points
    return max(0, delta if color == chess.WHITE else -delta) / 20


async def review(game, engine, nodes):
    if "UCI_ShowWDL" not in engine.options:
        raise ValueError("Выберите сборку Stockfish с UCI_ShowWDL.")
    await engine.configure({"Threads": 1, "Hash": 64, "UCI_ShowWDL": True})
    tags = game.headers
    print(f"{tags['White']} — {tags['Black']}  {tags['Result']}  |  {engine.id['name']}")
    print("Оценка за белых до и после хода. Потеря указана для ходившей стороны.")
    board = game.board()
    before = await evaluate(engine, board, nodes)
    for move in game.mainline_moves():
        color = board.turn
        played = board.variation_san([move])
        line = board.variation_san(before.line[:4])
        board.push(move)
        after = await evaluate(engine, board, nodes)
        drop = loss(before, after, color, move)
        print(f"{played:12} {before.text:>6} → {after.text:<6}  "
              f"потеря {drop:5.2f} п.п.  |  вариант {line}")
        before = after


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pgn", type=Path, help="файл одной партии")
    parser.add_argument("--engine", required=True, type=Path, help="путь к Stockfish")
    parser.add_argument("--nodes", type=int, default=100_000, help="узлов на позицию")
    args = parser.parse_args()
    if args.nodes <= 0:
        parser.error("--nodes должен быть положительным")
    game = read_game(args.pgn)
    async with asyncio.timeout(15):
        transport, engine = await chess.engine.popen_uci(str(args.engine.resolve(strict=True)))
    try:
        await review(game, engine, args.nodes)
    finally:
        try:
            async with asyncio.timeout(5):
                await engine.quit()
        finally:
            transport.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TimeoutError:
        raise SystemExit("Stockfish не ответил вовремя.")
    except (ValueError, OSError, chess.engine.EngineError) as exc:
        raise SystemExit(f"Не удалось разобрать партию. {exc}")
