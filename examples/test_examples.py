"""Проверки примеров без сетевых запросов и установленного Stockfish."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import call, patch

import chess
from analyze_game import Evaluation, loss, read_game
from fetch_game import finished_games, monthly_games
from fetch_lichess import load
from fetch_lichess import main as lichess_main

SAMPLE = Path(__file__).with_name("fools-mate.pgn")


class ArchiveTests(unittest.TestCase):
    def test_lichess_offline(self):
        with patch("fetch_lichess.LichessClient") as client:
            game, = load("")
            self.assertEqual(game.external_id, "k5TxuPeu")
            self.assertEqual(game.pgn.count("[%clk"), 77)
            client.assert_not_called()

    def test_lichess_explicit_month_and_id(self):
        with patch("fetch_lichess.LichessClient") as client:
            load("Test", "2024-01")
            load("https://lichess.org/k5TxuPeu/black#54")
            requests = client.return_value.get.call_args_list
            self.assertEqual(requests[0].args[:2], ("test", "2024/01"))
            self.assertEqual(requests[1].args[3], "k5TxuPeu")

    def test_lichess_link_from_command_line(self):
        link = "https://lichess.org/k5TxuPeu/black#54"
        with patch("sys.argv", ["fetch_lichess", link]), patch("builtins.print"), \
                patch("fetch_lichess.LichessClient") as client:
            client.return_value.get.return_value.games = load("")
            lichess_main()
            request = client.return_value.get.call_args.args
            self.assertEqual(request[1], "")
            self.assertEqual(request[3], "k5TxuPeu")

    def test_select_month(self):
        base = "https://api.chess.com/pub/player/erik/games"
        archives = [f"{base}/2025/03", f"{base}/2024/12", "https://other.invalid/2026/10"]
        for month, expected in [(None, "2025/03"), ("2024-12", "2024/12")]:
            with self.subTest(month=month), patch("fetch_game.fetch") as fetch:
                fetch.side_effect = [archives, []]
                self.assertEqual(monthly_games(" Erik ", month), [])
                self.assertEqual(fetch.call_args_list, [
                    call(f"{base}/archives", "archives"),
                    call(f"{base}/{expected}", "games"),
                ])

    def test_only_completed_standard_games(self):
        game = {
            "url": "https://www.chess.com/game/live/42",
            "rules": "chess",
            "end_time": 1700000000,
            "white": {"username": "ExampleWhite"},
            "black": {"username": "ExampleBlack"},
            "pgn": SAMPLE.read_text(encoding="utf-8"),
        }
        entries = [
            {"rules": "chess"},
            dict(game, rules="chess960"),
            dict(game, pgn='[Result "*"]\n\n1. e4 *'),
            game,
        ]
        self.assertEqual([entry[1] for entry in finished_games(entries)], ["live/42"])


class ReviewTests(unittest.TestCase):
    def test_checkmate(self):
        game = read_game(SAMPLE)
        self.assertEqual(game.headers["Result"], "0-1")
        self.assertTrue(game.end().board().is_checkmate())

    def test_unfinished_or_incorrect_result(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "game.pgn"
            for result, moves in [("*", "1. e4"), ("1-0", "1. f3 e5 2. g4 Qh4#")]:
                path.write_text(f'[Result "{result}"]\n\n{moves} {result}', encoding="utf-8")
                with self.subTest(result=result), self.assertRaises(ValueError):
                    read_game(path)

    def test_loss_from_movers_perspective(self):
        for color, best, played, points in [
            (chess.WHITE, "e2e4", "f2f3", 800),
            (chess.BLACK, "e7e5", "f7f6", 1200),
        ]:
            with self.subTest(color=color):
                move = chess.Move.from_uci(played)
                recommended = chess.Move.from_uci(best)
                before = Evaluation("", 1000, (recommended,))
                after = Evaluation("", points)
                self.assertEqual(loss(before, after, color, move), 10.0)
                self.assertEqual(loss(before, after, not color, move), 0.0)
                self.assertEqual(loss(before, after, color, recommended), 0.0)
