"""Reproduce the 1.10 comparison on public fixtures, without opening a user library."""

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path

import chess

from chess_analyze.check_store import Target
from chess_analyze.checks import assess, checkable, next_budget, run_checks
from chess_analyze.engine import Budget, EngineError, Evaluation, Profile, file_hash
from chess_analyze.grading import CLASSIC, LABELS, RULES, grade

SAMPLE = Path(__file__).resolve().parents[1] / "tests/data/grading-1.7.json"
NUMERIC = {"excellent", "good", "inaccuracy", "mistake", "blunder"}


def pair(row, field):
    board = chess.Board(row["fen"])
    move = board.parse_uci(row["move"])
    source = row[field]
    first = Evaluation.from_dict(dict(source["before"], fen=board.fen()))
    board.push(move)
    second = Evaluation.from_dict(dict(source["after"], fen=board.fen()))
    board.pop()
    return board, move, first, second


def compare(rows):
    changes, replacements, common = Counter(), Counter(), 0
    eligible = {}
    for row in rows:
        a, b = pair(row, "report"), pair(row, "deeper")
        old, new = [(grade(*a, rules=version), grade(*b, rules=version))
                    for version in (CLASSIC, RULES)]
        if (old[0].key, old[1].key) != (row["report"]["category"], row["deeper"]["category"]):
            raise ValueError(f'Изменился исходный расчёт {row["case"]}')
        if old[0].key == "blunder":
            replacements[LABELS[new[0].key][0]] += 1
        if all(x.key in NUMERIC for x in old):
            common += 1
            for first, last in (old, new):
                changes[first.rules] += (first.key == "blunder") != (last.key == "blunder")
        if checkable(new[0]):
            eligible[row["case"]] = a
    print(f"Позиций {len(rows)}, обычных при обоих лимитах {common}.")
    print("Смены категории «Зевок» при углублении", dict(changes))
    print("Исходные зевки по новой шкале до проверки", dict(replacements))
    return eligible


async def verify(path, profile, cases):
    if file_hash(path) != profile.build:
        raise EngineError("Для контрольной выборки нужен тот же файл Stockfish, что и у исходного отчёта.")
    previous = {key: [] for key in cases}
    remaining = list(cases)
    for round_number in (1, 2):
        if not remaining:
            return
        budget = next_budget(profile.budget, previous[remaining[0]])
        targets = [Target(1, cases[key][0], cases[key][1], key) for key in remaining]
        counts = Counter()

        def received(event, data):
            if event == "checked":
                target, check = data
                previous[target.source].append(check)

        print(f"Раунд {round_number} · {len(targets)} позиций по {budget.nodes} узлов", flush=True)
        await run_checks(path, profile, budget, targets, received, None)
        remaining = []
        for target in targets:
            key = target.source
            decision = assess(*cases[key], checks=previous[key])
            if len(decision.readings) != round_number + 1:
                raise ValueError(f"Неполная проверка {key}")
            counts[decision.result.status] += 1
            if decision.result.status == "disputed":
                remaining.append(key)
        print("Подтверждено", counts["confirmed"], "· край шкалы", counts["neutral"],
              "· расхождений", counts["disputed"], flush=True)
    if remaining:
        print("Остались спорными", ", ".join(remaining))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stockfish", type=Path, help="Дополнительно выполнить оба раунда на исходной сборке")
    args = parser.parse_args()
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    cases = compare(data["positions"])
    if args.stockfish:
        raw = data["profile"]
        profile = Profile(**dict(raw, budget=Budget(**raw["budget"]), networks=tuple(raw["networks"])))
        try:
            asyncio.run(verify(args.stockfish, profile, cases))
        except (EngineError, OSError, TimeoutError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
