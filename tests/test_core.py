import asyncio
import tempfile
import unittest
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import chess

from chess_analyze.archive import Cache, Download, endpoint
from chess_analyze.engine import (
    Budget,
    Evaluation,
    Profile,
    candidates,
    loss,
    terminal_eval,
)
from chess_analyze.game import (
    Entry,
    InvalidGame,
    fingerprint,
    parse_pgn,
    side_of,
    time_label,
)
from chess_analyze.library import Library
from chess_analyze.review import Review

SAMPLE = (Path(__file__).parents[1] / "examples/fools-mate.pgn").read_text(encoding="utf-8")
PROFILE = Profile("Stockfish", "binary", ("net",), Budget())


class GameTests(unittest.TestCase):
    def test_only_one_completed_standard_game(self):
        for invalid in ("", "1. e4 *", SAMPLE + "\n\n" + SAMPLE, "1. e4 -- 1-0",
                        "1. f3 e5 2. g4 Qh4# 1-0", "1. e4 e5 2. Nf4 1-0",
                        '[Variant "Chess960"]\n\n1. e4 1-0', '[Result "0-1"]\n\n1. e4 1-0'):
            with self.subTest(text=invalid[:45]), self.assertRaises(InvalidGame):
                parse_pgn(invalid)

    def test_corner_cases_and_piece_identities(self):
        for text in (
            SAMPLE, "1. e4 Nf6 2. e5 d5 3. exd6 1-0",
            "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. O-O Nf6 5. d3 O-O 1-0",
            '[SetUp "1"]\n[FEN "4k3/P7/8/8/8/8/8/4K3 w - - 0 17"]\n\n17. a8=Q+ 1-0',
            '[SetUp "1"]\n[FEN "r3k3/8/8/8/8/8/8/4K3 b q - 0 20"]\n\n20... O-O-O 0-1',
        ):
            review = Review(parse_pgn(text))
            for frame in review.frames:
                actual = {sq: piece for sq, piece in frame.pieces if sq != -1}
                expected = {sq: p.symbol() for sq, p in chess.Board(frame.fen).piece_map().items()}
                self.assertEqual(expected, actual)
        self.assertEqual(review.timeline()["rows"][0]["number"], 20)
        self.assertIsNone(review.timeline()["rows"][0]["w"])
        self.assertEqual(review.frames[1].title, "20... O-O-O")

    def test_clock_and_comments_not_used_for_history(self):
        plain = parse_pgn("1. e4 e5 2. Nf3 1-0")
        annotated = parse_pgn("1. e4 {[%clk 0:09:58]} (1. d4) e5 2. Nf3 1-0")
        self.assertEqual(fingerprint(plain), fingerprint(annotated))
        self.assertEqual(Review(annotated).frames[2].clocks["w"], "9:58")
        self.assertNotEqual(fingerprint(plain), fingerprint(parse_pgn("1. d4 d5 1-0")))

    def test_colour_and_control(self):
        self.assertEqual(side_of("ErIk", "Me", "erik"), "b")
        self.assertEqual(side_of("erik", "erik", "erik"), "")
        self.assertEqual(side_of("X", "erik", "abc"), "")
        self.assertEqual(time_label("180+2"), "3+2")
        self.assertEqual(time_label("1/259200"), "3 дн./ход")

    def test_terminal_vs_resignation(self):
        complete = parse_pgn(SAMPLE).end().board()
        self.assertEqual(terminal_eval(complete).wdl, (0, 0, 1000))
        self.assertEqual(terminal_eval(complete).label, "0–1")
        self.assertIsNone(terminal_eval(parse_pgn("1. e4 e5 1-0").end().board()))
        draw = chess.Board("k7/2Q5/2K5/8/8/8/8/8 b - - 0 1")
        self.assertEqual(terminal_eval(draw).wdl, (0, 1000, 0))

    def test_loss_sign_and_matched_move(self):
        before = Evaluation("", (6, 989, 5), cp=1, pv=("g4f3",))
        after = Evaluation("", (949, 51, 0), cp=149)
        self.assertEqual(loss(before, after, "b8d7", "b"), 47.40)
        self.assertEqual(loss(before, after, "b8d7", "w"), 0)
        self.assertEqual(loss(before, after, "g4f3", "b"), 0)
        self.assertIsNone(loss(before, None, "b8d7", "b"))

    def test_variation_starts_before_move_and_has_separate_cursor(self):
        review = Review(parse_pgn(SAMPLE))
        review.evals = {2: Evaluation("", (0, 744, 256), cp=-73, pv=("b1c3", "b8c6")),
                        3: Evaluation("", (0, 0, 1000), mate=-1, pv=("d8h4",)),
                        4: terminal_eval(review.game.end().board())}
        self.assertEqual(review.largest("w"), 3)
        self.assertEqual(review.largest("b"), 0)
        review.select(3)
        original = review.snapshot()
        self.assertEqual(original["loss"], 37.2)
        self.assertEqual(original["after"], "#-1")
        review.compare(0)
        self.assertEqual(review.snapshot()["fen"], review.frames[2].fen)
        self.assertEqual(len(review.snapshot()["arrows"]), 2)
        review.step(99)
        self.assertEqual(review.snapshot()["shown"], "2... Nc6")
        self.assertEqual(review.ply, 3)
        review.compare(-1)
        self.assertEqual(review.snapshot(), original)
        review.select(4)
        review.compare(0)
        self.assertEqual(len(review.snapshot()["arrows"]), 1)


class CandidateTests(unittest.TestCase):
    def test_partial_last_iteration_does_not_mix_multipv_depths(self):
        class Engine:
            async def analysis(self, *args, **kwargs):
                return nullcontext(self.events())

            async def events(self):
                for depth, rank, move in ((10, 1, "e2e4"), (10, 2, "d2d4"), (10, 3, "g1f3"), (11, 1, "c2c4")):
                    yield {"depth": depth, "multipv": rank, "score": 0, "wdl": (0, 1000, 0), "pv": (move,)}

        def evaluation(board, info):
            return Evaluation(board.fen(), info["wdl"], cp=0, pv=info["pv"], depth=info["depth"])

        with patch("chess_analyze.engine.from_info", side_effect=evaluation):
            lines = asyncio.run(candidates(Engine(), chess.Board(), Budget()))
        self.assertEqual([(ev.depth, ev.pv[0]) for ev in lines], [(10, "e2e4"), (10, "d2d4"), (10, "g1f3")])


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "база с пробелами.sqlite3"
        self.lib = Library(self.path)
        self.addCleanup(lambda: self.lib.close())
        self.entry = replace(Entry.from_pgn(SAMPLE, parse_pgn(SAMPLE)),
                             source="https://www.chess.com/game/live/12", uuid="game-uuid")
        self.cache = Cache(endpoint("examplewhite", "2024/01"), checked=100, etag="v1")

    def test_archives_reuse_ids_and_cascade_on_delete(self):
        for _ in range(2):
            self.lib.store_download("examplewhite", "2024/01", Download(self.cache, games=(self.entry,)))
        gid = self.lib.list_games("examplewhite", "2024/01")[0]["id"]
        alt = replace(self.entry, source="https://www.chess.com/game/live/changed")
        self.lib.store_download("exampleblack", "2024/01", Download(self.cache, games=(alt,)))
        self.assertEqual(len(self.lib.list_games()), 1)
        self.assertEqual(self.lib.list_games("exampleblack", "2024/01")[0]["id"], gid)
        report = self.lib.begin_report(gid, "h", PROFILE, 5)
        self.lib.save_position(report, 0, Evaluation("", (1, 999, 0), cp=10))
        self.lib.delete_game(gid)
        self.assertEqual(self.lib.list_games(), [])
        self.assertEqual(self.lib.months("examplewhite"), [])
        self.assertEqual(self.lib.positions(report), {})
        self.assertEqual(self.lib.cache(self.cache.target), Cache())

    def test_restart_partial_resume_and_versioned_reports(self):
        gid = self.lib.add_game(self.entry)
        report = self.lib.begin_report(gid, "h", PROFILE, 2)
        ev = Evaluation("fen", (5, 994, 1), cp=1, pv=("e2e4",), depth=12, nodes=100003)
        self.lib.save_position(report, 0, ev)
        self.assertFalse(self.lib.finish_report(report))
        self.lib.close()
        self.lib = Library(self.path)
        self.assertEqual(self.lib.completed(gid, "h"), {PROFILE.key: {0}})
        self.assertEqual(self.lib.begin_report(gid, "h", PROFILE, 2), report)
        self.lib.save_position(report, 1, ev)
        self.assertTrue(self.lib.finish_report(report))
        for changed in (replace(PROFILE, budget=Budget(200_000)), replace(PROFILE, build="other"),
                        replace(PROFILE, networks=("different.nnue",)), replace(PROFILE, method=2)):
            self.assertNotEqual(report, self.lib.begin_report(gid, "h", changed, 2))
        self.assertEqual(len(self.lib.reports(gid, "h")), 5)
        self.assertEqual(self.lib.reports(gid, "other-history"), [])
        self.assertEqual(self.lib.positions(report), {0: ev, 1: ev})

    def test_clear_http_cache_preserves_saved_games(self):
        self.lib.store_download("examplewhite", "2024/01", Download(self.cache, games=(self.entry,)))
        self.lib.store_download("examplewhite", "2024/01", Download(replace(self.cache, checked=200)))
        self.assertEqual(self.lib.cache(self.cache.target).checked, 200)
        self.lib.clear_cache()
        self.assertEqual(self.lib.cache(self.cache.target), Cache())
        self.assertEqual(self.lib.months("examplewhite"), ["2024/01"])
        self.assertEqual(len(self.lib.list_games()), 1)
