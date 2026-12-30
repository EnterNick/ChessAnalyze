"""Показать архив Chess.com за месяц или сохранить одну партию в PGN."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, build_opener

API = "https://api.chess.com/pub/player"
MONTH = r"[0-9]{4}/(?:0[1-9]|1[0-2])"
PLAYER = r"[a-zA-Z0-9_-]+"


class ArchiveRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not re.fullmatch(rf"{re.escape(API)}/{PLAYER}/games/(archives|{MONTH})", newurl):
            raise ValueError("Неожиданный адрес перенаправления Chess.com.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, key):
    client = build_opener(ArchiveRedirects)
    client.addheaders = [("User-Agent", "ChessAnalyzeApp/0.1 (local integration example)")]
    with client.open(url, timeout=25) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise TypeError(f"В ответе Chess.com нет списка {key}.")
    return data[key]


def monthly_games(username, month):
    username = username.strip().lower()
    if not re.fullmatch(PLAYER, username):
        raise ValueError("Введите ник из латинских букв, цифр, дефисов и подчёркиваний.")
    base = f"{API}/{username}/games"
    archives = fetch(f"{base}/archives", "archives")
    months = {
        url.removeprefix(f"{base}/").replace("/", "-")
        for url in archives
        if isinstance(url, str) and re.fullmatch(rf"{re.escape(base)}/{MONTH}", url)
    }
    if not months:
        raise ValueError("У игрока нет доступных архивов.")
    if month is None:
        month = max(months)
    if month not in months:
        raise ValueError("Месяц недоступен. Укажите ГГГГ-ММ или уберите --month.")
    return fetch(f"{base}/{month.replace('-', '/')}", "games")


def finished_games(games):
    for game in games:
        if not isinstance(game, dict) or game.get("rules") != "chess":
            continue
        try:
            pgn = game["pgn"]
            result = re.search(r'^\[Result "(1-0|0-1|1/2-1/2)"\]', pgn, re.MULTILINE)
            link = re.fullmatch(r"https://www\.chess\.com/game/((?:live|daily)/[\w-]+)", game["url"])
            if not link or not result or not pgn.rstrip().endswith(result[1]):
                continue
            end = datetime.fromtimestamp(game["end_time"], UTC)
            white, black = game["white"]["username"], game["black"]["username"]
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue  # Пропускаем только повреждённую запись.
        control = game.get("time_control", "?")
        summary = f"{end:%Y-%m-%d %H:%M} UTC  {white} — {black}  {result[1]}  {control}"
        yield end, link[1], summary, pgn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username", help="ник на Chess.com")
    parser.add_argument("--month", help="ГГГГ-ММ, по умолчанию последний доступный")
    parser.add_argument("--game", help="идентификатор из списка, например daily/29099782")
    parser.add_argument("--output", type=Path, help="новый файл PGN, по умолчанию game.pgn")
    args = parser.parse_args()
    if args.output and not args.game:
        parser.error("Для сохранения укажите --game.")

    games = monthly_games(args.username, args.month)
    entries = sorted(finished_games(games), reverse=True)
    if not entries:
        raise ValueError("В архиве нет завершённых партий в обычные шахматы с PGN.")
    for number, (_, game_id, summary, pgn) in enumerate(entries, start=1):
        if not args.game:
            print(f"{number:3}. {game_id}  {summary}")
        elif game_id == args.game:
            output = args.output or Path("game.pgn")
            with output.open("x", encoding="utf-8", newline="") as file:
                file.write(pgn)
            print(f"{game_id}  {summary}\nСохранено в {output}")
            return
    if args.game:
        raise ValueError("Партия не найдена. Проверьте список без --game и --output.")


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        hint = {404: "Проверьте ник и месяц.", 429: "Повторите запрос позже."}
        raise SystemExit(f"Chess.com вернул HTTP {exc.code}. {hint.get(exc.code, '')}")
    except FileExistsError as exc:
        raise SystemExit(f"Файл {exc.filename} уже существует. Выберите другой --output.")
    except (TypeError, ValueError, OSError) as exc:
        raise SystemExit(f"Не удалось получить партию. {exc}")
