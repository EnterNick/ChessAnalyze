"""Regression cases for the 1.1–1.4 data model. No network or engine is required."""

import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from io import StringIO
from pathlib import Path
from threading import Event

import chess
import chess.pgn

from chess_analyze.analytics import Sample, Source, Statistics, clock_band
from chess_analyze.archive import Cache, Download, endpoint, parse_response
from chess_analyze.catalog import matches
from chess_analyze.engine import Budget, Evaluation, Profile
from chess_analyze.explorer import Book, opening_through
from chess_analyze.export import annotated_pgn
from chess_analyze.game import Entry, parse_pgn
from chess_analyze.importer import multiple, read_batch
from chess_analyze.library import SCHEMA_VERSION, Library
from chess_analyze.openings import dictionary, position_key
from chess_analyze.records import Line, Record, scored
from chess_analyze.review import Review
from chess_analyze.study import Study, route_key

EXAMPLE = """[White "Mainline_Novelty"]
[Black "erik"]
[Result "1-0"]

1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Be3 Bg7 5. Qd2 c6 6. Nf3 Bg4
7. Bc4 b5 8. Bb3 a5 9. a3 Nbd7 10. Ng5 O-O 11. h3 Bh5 12. g4 1-0
"""

GAME = """[White "Alex"]
[Black "Beth"]
[Date "2024.03.12"]
[TimeControl "60+2"]
[Result "0-1"]

1. e4 {[%clk 0:00:25]} e5 {[%clk 0:00:40]} 2. Nf3 Nc6 3. Bc4 Nf6 0-1
"""


def entry(text):
    return Entry.from_pgn(text, parse_pgn(text))


def values(text=GAME):
    """Chosen WDLs have an exactly known loss on either side."""
    review = Review(parse_pgn(text))
    return {i: Evaluation(frame.fen, (wins, 0, 1000 - wins), cp=wins - 500, pv=("other",))
            for i, (frame, wins) in enumerate(zip(review.frames, [900, 850, 900, 700, 800, 800, 900]))}


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.review = Review(parse_pgn(EXAMPLE))
        self.review.select(18)
        self.study = Study(self.review)
        self.study.start(before=True)

    def test_siblings_navigation_notes_and_remove(self):
        study = self.study
        self.assertEqual(study.index, 17)
        study.play(chess.Move.from_uci("g4f3"))
        capture = study.index
        study.arrow(chess.G2, chess.F3)
        study.bookmark()
        study.play(chess.Move.from_uci("g2f3"))
        response = study.index
        study.step(-1)
        study.step(1)
        self.assertEqual(study.index, response)
        study.visit(17)
        study.play(chess.Move.from_uci("e8g8"))
        castle = study.index
        study = Study(self.review, json.loads(json.dumps(study.dump())))
        self.assertEqual(study.nodes[17].children, [18, capture, castle])
        study.visit(capture)
        self.assertTrue(study.state()["marked"])
        self.assertEqual(study.snapshot()["arrows"][0]["path"], [chess.G2, chess.F3])
        study.last()
        self.assertEqual(study.snapshot()["shown"], "10. gxf3")
        study.visit(castle)
        study.remove()
        self.assertEqual(study.nodes[17].children, [18, capture])
        study.visit(18)
        study.remove()
        self.assertIn(18, study.nodes)
        self.assertEqual(self.review.snapshot()["played"], "9... Nbd7")
        study.visit(capture)
        study.remove()
        self.assertNotIn(response, study.nodes)
        self.assertFalse(study.menu())

    def test_pgn_export_of_all_or_current_preserves_original(self):
        study = self.study
        study.play(chess.Move.from_uci("e8g8"))
        study.visit(17)
        study.play(chess.Move.from_uci("g4f3"))
        study.arrow(chess.G2, chess.F3)
        study.bookmark()
        study.play(chess.Move.from_uci("g2f3"))
        original = str(self.review.game)
        for only, count in [(False, 3), (True, 2)]:
            pgn = annotated_pgn(self.review.game, {}, "", study, only)
            game = chess.pgn.read_game(StringIO(pgn))
            self.assertFalse(game.errors)
            self.assertEqual(list(game.mainline_moves()), list(self.review.game.mainline_moves()))
            fork = list(game.mainline())[16]
            self.assertEqual(len(fork.variations), count)
            move = fork.variation(chess.Move.from_uci("g4f3"))
            self.assertEqual(move.next().san(), "gxf3")
            self.assertTrue(move.arrows())
            self.assertIn("Закладка", str(move.comments))
        self.assertEqual(str(self.review.game), original)

    def test_variation_after_resignation_does_not_extend_record(self):
        self.study.visit(self.review.length)
        self.study.play(next(iter(self.study.board().legal_moves)))
        pgn = annotated_pgn(self.review.game, {}, "", self.study)
        result = chess.pgn.read_game(StringIO(pgn))
        self.assertEqual(list(result.mainline_moves()), list(self.review.game.mainline_moves()))
        self.assertEqual(len(list(result.mainline())[-2].variations), 2)
        self.assertFalse(result.errors)

    def test_special_moves_and_rejection(self):
        study = Study(Review(parse_pgn("1. e4 a6 2. e5 d5 3. d4 1-0")))
        study.visit(4)
        before = study.dump()
        with self.assertRaises(ValueError):
            study.play(chess.Move.from_uci("e5g6"))
        self.assertEqual(before, study.dump())
        study.play(chess.Move.from_uci("e5d6"))
        self.assertIsNone(study.board().piece_at(chess.D5))
        self.assertEqual(study.board().piece_at(chess.D6), chess.Piece(chess.PAWN, True))
        self.assertNotIn(chess.D5, [piece["at"] for piece in study.snapshot()["pieces"]])
        self.study.play(chess.Move.from_uci("e8g8"))
        self.assertEqual(self.study.board().piece_type_at(chess.F8), chess.ROOK)

    def test_engine_preview_can_branch_without_changing_report(self):
        evs = {17: Evaluation(self.review.frames[17].fen, (300, 400, 300),
                              cp=0, pv=("g4f3", "g2f3"))}
        self.review.evals = evs
        self.review.refresh_line()
        self.review.compare(1)
        study = Study(self.review)
        self.assertEqual(study.board().peek().uci(), "g4f3")
        study.play(chess.Move.from_uci("g2f3"))
        self.assertEqual(study.board().ply(), 19)
        self.assertEqual(self.review.branch, 1)
        self.assertEqual(self.review.evals, evs)


class ImportTests(unittest.TestCase):
    def test_preview_skip_duplicate_cross_platform(self):
        pgn = GAME + "\n\n" + GAME.replace("\n", "\r\n") + "\n1. e4 *\n\n" + EXAMPLE
        self.assertTrue(multiple(pgn))
        batch = read_batch(pgn, {})
        self.assertEqual((len(batch.games), batch.duplicates, batch.skipped), (2, 1, 1))
        self.assertEqual(batch.size, 4)
        self.assertFalse(multiple(EXAMPLE))
        self.assertEqual(read_batch(EXAMPLE, {entry(EXAMPLE).source: 20}).duplicates, 1)
        stopped = Event()
        stopped.set()
        self.assertIsNone(read_batch(pgn, {}, stopped))

    def test_api_forfeit_missing_or_illegal_moves(self):
        item = {"rules": "chess", "url": "https://www.chess.com/game/daily/1",
                "white": {"username": "Alex"}, "black": {"username": "Beth"},
                "end_time": 1254670734, "pgn": GAME}
        no_moves = '[Result "0-1"]\n\n0-1'
        result = parse_response({"games": [dict(item, pgn=no_moves), item,
                                dict(item, pgn=no_moves.replace("\n\n", "\n\n1. e5 "))]},
                                endpoint("alex", "2024/03"), Cache(), Event())
        self.assertEqual(result.skipped, 2)
        self.assertEqual(len(result.games), 1)

    def test_import_of_downloaded_month_and_reverse(self):
        source = "https://www.chess.com/game/live/421"
        pgn = f'[Link "{source}"]\n' + GAME
        for download_first in (True, False):
            library = Library(":memory:")
            self.addCleanup(library.close)
            local = entry(pgn)
            remote = replace(local, source=source, uuid="fixture")
            result = Download(Cache(), games=(remote,))
            if not download_first:
                library.add_game(local)
            library.store_download("alex", "2024/03", result)
            gid = library.list_games("alex", "2024/03")[0]["id"]
            self.assertEqual(read_batch(library.month_pgn("alex", "2024/03"), library.aliases()).duplicates, 1)
            self.assertEqual(library.add_game(local), gid)
            self.assertEqual(library.get_game(gid).source, source)
            self.assertEqual(len(library.list_games()), 1)
            library.delete_game(gid)
            self.assertEqual(library.aliases(), {})

    def test_repeated_sync_preserves_first_pgn_but_updates_the_index(self):
        lib = Library(":memory:")
        self.addCleanup(lib.close)
        source = "https://www.chess.com/game/live/443"
        original = (f'[Link "{source}"]\n' + GAME).replace("\n", "\r\n")
        game_id = lib.add_game(entry(original))
        for control in ("60+2", "120+1", "120+1"):
            remote = replace(entry(GAME), source=source, uuid="fixture", control=control)
            lib.store_download("alex", "2024/03", Download(Cache(), games=(remote,)))
            self.assertEqual(lib.get_game(game_id).pgn, GAME)
            self.assertEqual(lib.original_pgn(game_id), original)
            self.assertEqual(lib.get_game(game_id).control, control)
        lib.delete_game(game_id)
        self.assertEqual(lib.original_pgn(game_id), "")
        self.assertFalse(lib.db.execute("SELECT * FROM originals").fetchall())

    def test_migration_backs_up_once_and_keeps_study_reports_and_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Данные.sqlite3"
            lib = Library(path)
            gid = lib.add_game(entry(GAME))
            lib.change(active={"id": gid}, motion=False)
            profile = Profile("Test", "v1", (), Budget())
            review = Review(parse_pgn(GAME))
            rid = lib.begin_report(gid, review.history, profile, 7)
            for ply, ev in values().items():
                lib.save_position(rid, ply, ev)
            lib.finish_report(rid)
            lib.db.executescript("DROP TABLE game_refs; DROP TABLE studies; PRAGMA user_version=0;")
            lib.close()
            lib = Library(path)
            self.assertTrue(lib.migration_backup.is_file())
            snapshot = sqlite3.connect(lib.migration_backup)
            self.assertEqual(snapshot.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(snapshot.execute("SELECT COUNT(*) FROM positions").fetchone()[0], 7)
            snapshot.close()
            self.assertEqual(lib.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(lib.positions(rid), values())
            self.assertFalse(lib.setting("motion"))
            self.assertEqual(lib.get_game(gid).pgn, GAME)
            self.assertEqual(lib.duplicate(entry(GAME)), gid)
            self.assertTrue(lib.backup().exists())
            lib.close()
            lib = Library(path)
            self.assertIsNone(lib.migration_backup)
            lib.close()


class MetricsTests(unittest.TestCase):
    def setUp(self):
        lib = Library(":memory:")
        lib.add_game(entry(GAME))
        self.match = matches(lib.db)[0]
        lib.close()
        self.line = Line.read(GAME)
        self.record = scored(self.line, 10, values())

    def test_time_before_own_move_and_round_trip(self):
        self.assertEqual(Line.decode(self.line.history, self.line.encode()), self.line)
        self.assertEqual([p.clock for p in self.line.points], [60, 60, 25, 40, None, None])
        self.assertEqual([clock_band(v) for v in [9, 10, 30, 60, 180, None]],
                         ["До 10 с", "10–29 с", "30–59 с", "1–3 мин", "От 3 мин", "Без часов"])

    def test_only_own_moves_strict_threshold_coverage_and_periods(self):
        earlier = replace(self.match, id=22, month="2023/11")
        stats = Statistics([Sample(self.match, "w", self.record),
                            Sample(earlier, "w", Record(self.line))], 5, 80, "2024/03")
        self.assertEqual(stats.summary["size"], 2)
        self.assertEqual(stats.summary["complete"], 1)
        self.assertEqual([s.ply for s in stats.own], [1, 3, 5])
        self.assertEqual([s.drop for s in stats.own], [5, 20, 0])
        self.assertEqual(stats.summary["total"]["median"], 5)
        self.assertEqual(stats.summary["total"]["above"], 1)
        self.assertEqual(stats.summary["total"]["share"], 33.33)
        self.assertEqual(stats.summary["missingTime"], 1)
        self.assertEqual(stats.summary["reached"]["defeats"], 1)
        self.assertEqual(stats.links["all/above"][1][0].row()["ply"], 3)
        self.assertEqual(stats.links["unreviewed"][1][0].game_id, 22)
        other = Statistics([Sample(self.match, "w", self.record), Sample(earlier, "b", self.record)],
                           5, 80, "2024/03")
        self.assertEqual(len(other.groups["period"]), 2)
        self.assertEqual([s.ply for s in other.groups["color"]["Чёрные"]], [2, 4, 6])
        self.assertEqual(other.summary["reached"]["games"], 1)

    def test_missing_and_mate_are_separate_from_numeric_loss(self):
        scores = values()
        self.assertFalse(scored(self.line, 5, {0: scores[0]}).report_id)
        scores[0] = replace(scores[0], mate=3, cp=None)
        scores[3] = replace(scores[3], mate=-4, cp=None)
        scores[4] = replace(scores[4], pv=())
        stats = Statistics([Sample(self.match, "w", scored(self.line, 1, scores))], 5, 85, "")
        self.assertEqual(stats.summary["mateCount"], 2)
        self.assertEqual(stats.summary["mates"][0]["total"], 1)
        self.assertEqual(stats.summary["mates"][1]["total"], 1)
        self.assertEqual(stats.summary["missing"], 1)
        self.assertIsNone(stats.summary["total"]["median"])
        self.assertIsNone(stats.summary["total"]["share"])

    def test_openings_transpositions_repetitions_roles_and_outcomes(self):
        lines = [
            "1. Nf3 Nf6 2. g3 g6 3. Bg2 Bg7 1-0",
            "1. g3 g6 2. Nf3 Nf6 3. d4 d5 0-1",
            "1. Nf3 Nf6 2. Ng1 Ng8 3. e4 e5 1/2-1/2",
        ]
        samples = []
        for i, text in enumerate(lines):
            game = replace(self.match, id=i+1, score=text.split()[-1])
            samples.append(Sample(game, "b" if i == 1 else "w", Record(Line.read(text))))
        book = Book(samples, 5)
        first = chess.Board()
        root = book.describe(first)
        self.assertEqual((root["count"], root["visits"]), (3, 3))
        self.assertEqual([(r["san"], r["count"]) for r in root["rows"]], [("Nf3", 2), ("g3", 1)])
        self.assertEqual((root["wins"], root["draws"], root["defeats"]), (2, 1, 0))
        self.assertEqual(book.describe(first, "opponent")["count"], 1)
        second = chess.Board()
        for board, moves in ((first, "Nf3 Nf6 g3 g6"), (second, "g3 g6 Nf3 Nf6")):
            for san in moves.split():
                board.push_san(san)
        self.assertEqual(position_key(first), position_key(second))
        self.assertNotEqual(route_key(first), route_key(second))
        self.assertIn(position_key(first), dictionary())
        self.assertEqual(book.describe(first)["count"], 2)
        self.assertEqual({row["san"] for row in book.describe(second)["rows"]}, {"Bg2", "d4"})
        self.assertEqual(book.links["d2d4"][1][0].row()["ply"], 5)
        self.assertIsNone(book.describe(first)["rows"][0]["loss"])

    def test_opening_label_stops_at_the_selected_move(self):
        line = Line.read("1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. f4 Bg7 5. Nf3 O-O 6. Bd3 1-0")
        sample = Sample(self.match, "b", Record(line))
        self.assertIn("B07", opening_through(Source(sample, 6)))
        self.assertNotIn("Austrian", opening_through(Source(sample, 6)))
        self.assertIn("Austrian", opening_through(Source(sample, 11)))
        custom = Line.read('[SetUp "1"]\n[FEN "k7/8/K7/8/8/8/8/R7 b - - 34 71"]\n\n71... Kb8 1-0')
        self.assertEqual(Line.decode(custom.history, custom.encode()).initial_fen, "k7/8/K7/8/8/8/8/R7 b - - 34 71")

    def test_position_identity_legal_en_passant_turn_and_castling(self):
        initial = chess.Board()
        changed = initial.copy()
        changed.halfmove_clock = 10
        changed.fullmove_number = 25
        self.assertEqual(position_key(initial), position_key(changed))
        changed.turn = chess.BLACK
        self.assertNotEqual(position_key(initial), position_key(changed))
        changed.turn = chess.WHITE
        changed.castling_rights = 0
        self.assertNotEqual(position_key(initial), position_key(changed))
        for san in ["e4", "e5", "Nf3"]:
            initial.push_san(san)
            changed = initial.copy()
            changed.ep_square = None
            self.assertEqual(position_key(initial), position_key(changed))
        board = chess.Board()
        for san in ["e4", "a6", "e5", "d5"]:
            board.push_san(san)
        changed = board.copy()
        changed.ep_square = None
        self.assertNotEqual(position_key(board), position_key(changed))

    def test_repeated_loss_only_for_the_same_players_move(self):
        games = [Sample(replace(self.match, id=i), side, self.record)
                 for i, side in enumerate(["w", "w", "b"])]
        book = Book(games, 5)
        self.assertEqual(len(book.problems), 1)
        self.assertEqual(book.problems[0][1], "g1f3")
        board = chess.Board()
        board.push_san("e4")
        board.push_san("e5")
        row = book.describe(board)["rows"][0]
        self.assertEqual((row["count"], row["own"], row["lossCount"]), (3, 2, 2))
        self.assertEqual(row["loss"], 20.0)
        self.assertEqual(row["frequency"], 100)
        self.assertEqual(row["cpCount"], 3)
        self.assertEqual(len(book.links["issue-0"][1]), 2)
        other = book.links["g1f3"][1][-1].row()
        self.assertEqual(other["color"], "Чёрные")
        self.assertIsNone(other["loss"])
        self.assertEqual(other["timeBefore"], "")
        self.assertAlmostEqual(other["expected"], 30)
