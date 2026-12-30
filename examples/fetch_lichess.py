"""Run from the repository root with python -m examples.fetch_lichess."""

import argparse
import json
from pathlib import Path
from threading import Event

from chess_analyze.archive import ArchiveError
from chess_analyze.game import parse_pgn, time_label
from chess_analyze.lichess import LichessClient, parse_entry, parse_search

FIXTURE = Path(__file__).with_name("lichess-k5TxuPeu.json")


def load(source, month=""):
    if not source:
        if month:
            raise ValueError("Для выбора месяца укажите ник.")
        return (parse_entry(json.loads(FIXTURE.read_text(encoding="utf-8"))),)
    name, game_id = parse_search(source)
    if game_id and month:
        raise ValueError("Выберите либо конкретную игру, либо период по нику.")
    result = LichessClient().get(name, month.replace("-", "/"), Event(), game_id)
    for reason in result.issues:
        print(reason)
    return result.games


def main():
    parser = argparse.ArgumentParser(description="Проверка загрузки Lichess без подключения к библиотеке")
    parser.add_argument("source", nargs="?", help="публичный ник или ссылка. Без аргументов — пример без сети")
    parser.add_argument("--month", default="", help="месяц начала партии в UTC, ГГГГ-ММ")
    parser.add_argument("--game", help="ID из списка с учётом регистра")
    parser.add_argument("--output", type=Path, help="записать выбранную партию в новый PGN")
    args = parser.parse_args()
    try:
        games = load(args.source, args.month)
        if args.game:
            games = [g for g in games if g.external_id == args.game]
        if not games:
            raise ValueError("Не найдено подходящих завершённых партий.")
        for game in games:
            plies = sum(1 for _ in parse_pgn(game.pgn).mainline_moves())
            print(f"{game.external_id}  {game.white} — {game.black}  {game.result}  "
                  f"{time_label(game.control)}  Полуходов — {plies}")
        if args.output:
            if len(games) != 1:
                raise ValueError("Для сохранения выберите одну партию через --game или по ссылке.")
            with args.output.open("x", encoding="utf-8", newline="\n") as out:
                out.write(games[0].pgn.rstrip() + "\n")
            print("Сохранено в", args.output)
    except FileExistsError:
        parser.error("Этот файл уже существует. Выберите другое имя.")
    except (ValueError, ArchiveError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
