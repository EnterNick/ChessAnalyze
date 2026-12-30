"""On-demand repeats over frozen reports. No engine, user archive or network."""

import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

import chess
from PySide6.QtCore import QCoreApplication
from test_calibration import POSITIONS
from test_categories import reports
from test_desktop import tick
from test_insights import PROFILE, add_report
from test_platforms import sample_game
from test_variations import GAME, entry

from chess_analyze.accounts import CHESS, LICHESS
from chess_analyze.analytics import Repetitions, Sample, Statistics
from chess_analyze.catalog import matches
from chess_analyze.desktop import Desktop
from chess_analyze.engine import Evaluation
from chess_analyze.game import parse_pgn
from chess_analyze.grading import ERRORS
from chess_analyze.library import Library
from chess_analyze.motifs import CHANGED, read_evidence
from chess_analyze.records import Line, scored
from main import application


def example(lib, case):
    """Put the mover in a personal archive without changing the saved positions."""
    row = next(item for item in POSITIONS if item["case"] == case)
    board = chess.Board(row["fen"])
    who = ("Alex", case) if board.turn else (case, "Alex")
    move = board.parse_uci(row["move"])
    notation = board.variation_san([move])
    board.push(move)
    result = board.result() if board.is_game_over() else "1/2-1/2"
    pgn = (f'[White "{who[0]}"]\n[Black "{who[1]}"]\n[SetUp "1"]\n[FEN "{row["fen"]}"]\n'
           f'[Result "{result}"]\n\n{notation} {result}\n')
    game_id = lib.add_game(entry(pgn))
    scores = {0: Evaluation.from_dict(dict(row["report"]["before"], fen=row["fen"])),
              1: Evaluation.from_dict(dict(row["report"]["after"], fen=board.fen()))}
    add_report(lib, game_id, pgn, scores)
    return game_id


class RepetitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or application()

    def setUp(self):
        self.open_db(":memory:")

    def open_db(self, path):
        self.lib = Library(path)
        self.desk = Desktop(self.lib)
        self.addCleanup(self.desk.close)
        self.desk.probe.automatic(False)
        self.lab = self.desk.lab
        self.insights = self.lab.insights

    def show(self, player="Alex"):
        self.lab.suggest(player)
        self.lab.visit(2)
        self.wait_for(lambda: not self.lab.status["busy"])

    @property
    def view(self):
        return self.insights.view

    @staticmethod
    def wait_for(ready):
        deadline = time.monotonic() + 6
        while not ready():
            if time.monotonic() > deadline:
                raise TimeoutError("Statistics did not finish")
            tick(10)

    def test_count_moves_and_distinct_games_before_hiding_single_events(self):
        self.lib.add_game(entry(GAME))
        game = matches(self.lib.db)[0]
        record = scored(Line.read(GAME), 1, reports())
        own = Statistics([Sample(game, "b", record), Sample(replace(game, id=22), "b", record)],
                         5, 80, "").own[:4]
        events = {(source.game_id, source.ply): key for source, key in
                  zip(own, ("attack", "attack", "capture", "attack"))}
        for toggle in (False, True):
            result = Repetitions(own, events, repeat_only=toggle)
            self.assertEqual((result.total, result.games), (4, 2))
            expected = [("attack", 3, 2)] if toggle else [("attack", 3, 2), ("capture", 1, 1)]
            self.assertEqual([(r["key"], r["total"], r["games"]) for r in result.rows], expected)
        # Two attacks in the first game alone do not constitute a repeat.
        self.assertFalse(Repetitions(own[:3], events, repeat_only=True).rows)

    def test_groups_filters_and_category_counts_share_one_checked_snapshot(self):
        ids = {case: example(self.lib, case) for case in
               ("C07", "C33", "C41", "C12", "C79", "C21", "C44", "C02", "C19", "C11")}
        self.lib.add_game(entry(GAME))
        self.show()
        before = self.lab.stats
        self.assertEqual((before["complete"], before["size"]), (10, 11))
        self.assertFalse(self.insights.evidence.values)
        self.insights.switchTab("repeats")
        self.assertFalse(self.view["scanError"])
        self.assertEqual((self.view["scanDone"], self.view["scanTotal"]), (10, 10))
        self.assertEqual(self.view["repeatTotal"], 10)
        self.assertEqual(sum(r["total"] for r in self.view["rows"]), 10)
        self.assertEqual([r["key"] for r in self.view["rows"]],
                         ["discovery", "allowed", "missed", "fork", "material", "attack", "unknown"])
        self.assertEqual(self.view["scale"], 3)
        self.assertEqual(self.insights.evidence.values[ids["C79"], 1], "")
        with patch("chess_analyze.motifs.scan", side_effect=AssertionError):
            self.insights.select("unknown")
            self.assertCountEqual([row["id"] for row in self.lab.detail["rows"]],
                                  [ids["C79"], ids["C21"], ids["C44"]])
            self.insights.setRepeatOnly(True)
            self.assertEqual([r["key"] for r in self.view["rows"]], ["discovery"])
            self.assertEqual((self.view["repeatTotal"], self.view["repeatGames"]), (10, 10))
            self.insights.setPhase("Дебют")
            self.assertEqual(self.view["current"]["total"], 2)
            self.insights.toggleError("blunder")
            self.assertFalse(self.view["rows"])
            self.assertGreater(self.view["repeatTotal"], 0)
            for key in ("allowed", "missed", "inaccuracy", "mistake"):
                self.insights.toggleError(key)
            self.assertCountEqual(self.view["errors"], ERRORS)
            self.insights.resetRepeats()
            self.assertEqual(self.view["phase"], "")
            self.assertFalse(self.view["repeatOnly"])
            self.insights.switchTab("categories")
            self.insights.filterMotif("attack")
            self.assertEqual([r["id"] for r in self.lab.detail["rows"]], [ids["C19"]])
            self.insights.filterMotif("mate")
            self.assertEqual(self.lab.detail["total"], 2)
        self.assertEqual(self.lab.stats, before)
        self.assertFalse(self.desk.runner.job)

    def test_order_grouping_paging_and_open_exact_played_move(self):
        for day in range(1, 4):
            for i in range(18):
                text = GAME.replace("Beth", f"Beth-{day}-{i}").replace("03.12", f"03.{day:02}")
                add_report(self.lib, self.lib.add_game(entry(text)), text, reports())
        self.show()
        self.insights.switchTab("repeats")
        self.assertEqual(self.view["repeatTotal"], 108)
        self.assertEqual(self.view["repeatGames"], 54)
        self.assertEqual([r["ply"] for r in self.lab.detail["rows"][:4]], [1, 3, 1, 3])
        self.assertIn("Beth-3", self.lab.detail["rows"][0]["opponent"])
        self.insights.group(True)
        self.assertEqual(self.lab.detail["count"], 54)
        self.assertEqual(self.view["current"]["total"], 108)
        self.insights.group(False)
        self.assertEqual(len(self.lab.detail["rows"]), 100)
        self.insights.more()
        row = self.lab.detail["rows"][104]
        self.assertTrue(self.lab.openExample(104))
        self.assertEqual((self.desk.game_id, self.desk.report_id), (row["id"], row["reportId"]))
        self.assertEqual(self.desk.position["ply"], 1)
        self.lab.adjacent(1)
        self.assertEqual(self.desk.position["ply"], 3)
        self.lab.adjacent(-1)
        self.lab.visit(2)
        self.assertEqual(self.lab.origin["index"], 104)
        self.assertEqual(self.lab.detail["rows"][104], row)

    def test_report_replacement_same_id_same_grade_and_deletion(self):
        game_id = self.lib.add_game(entry(GAME))
        scores = reports()
        report_id = add_report(self.lib, game_id, scores=scores)
        self.show()
        self.insights.switchTab("repeats")
        source = self.insights.examples.shown[0]
        self.assertEqual(set(read_evidence(self.lib.db, source)), {0, 1})
        self.lib.save_position(report_id, 1, replace(scores[1], pv=("g8f6",)))
        self.assertFalse(self.lab.openExample(0))
        self.assertEqual(self.view["scanError"], CHANGED)
        self.assertFalse(self.view["rows"])
        self.lab.refresh()
        self.assertFalse(self.view["scanError"])
        self.assertEqual(self.view["repeatTotal"], 2)
        self.lab.invalidate(report_id)
        self.assertEqual(self.view["scanError"], CHANGED)
        self.lab.refresh()
        self.desk.remove(game_id)
        self.assertFalse(self.lab.detail["rows"])
        self.assertEqual(self.view["scanError"], CHANGED)

    def test_switch_profile_reject_partial_and_ambiguous_side(self):
        text = GAME.replace("Beth", "Alex")
        game_id = self.lib.add_game(entry(text))
        add_report(self.lib, game_id, text, reports())
        other = replace(PROFILE, name="Second")
        scores = reports()
        scores[0] = replace(scores[0], pv=("e2e4",), wdl=scores[1].wdl)
        report_id = add_report(self.lib, game_id, text, scores, other)
        self.show()
        self.insights.switchTab("repeats")
        self.assertEqual(self.view["repeatTotal"], 0)
        self.lab.assign(game_id, "w")
        self.assertEqual(self.view["repeatTotal"], 1)
        self.lab.setFilter("profile", PROFILE.key)
        self.assertEqual(self.view["repeatTotal"], 2)
        self.lab.assign(game_id, "b")
        self.assertEqual(self.view["repeatTotal"], 3)
        self.lab.setFilter("profile", other.key)
        self.insights.switchTab("loss")
        self.lib.db.execute("DELETE FROM positions WHERE report_id=? AND ply=5", (report_id,))
        self.lab.refresh()
        self.insights.switchTab("repeats")
        self.assertEqual(self.lab.stats["complete"], 0)
        self.assertEqual(self.view["repeatTotal"], 0)

    def test_removed_profile_does_not_fall_back_to_another_complete_report(self):
        game_id = self.lib.add_game(entry(GAME))
        add_report(self.lib, game_id, scores=reports())
        other = replace(PROFILE, name="Second")
        removed = add_report(self.lib, game_id, scores=reports(), profile=other)
        self.show()
        self.insights.switchTab("repeats")
        self.assertEqual(self.lab.filters["profile"], other.key)
        with self.lib.db:
            self.lib.db.execute("DELETE FROM reports WHERE id=?", (removed,))
        self.lab.refresh()
        self.assertEqual(self.lab.filters["profile"], other.key)
        self.assertEqual(self.lib.setting("stats_profile"), other.key)
        self.assertIn("недоступен", self.lab.status["error"])
        self.assertFalse(self.lab.detail["rows"])
        self.assertEqual(self.lab.stats["complete"], 0)
        self.lab.setFilter("profile", PROFILE.key)
        self.assertFalse(self.lab.status["error"])
        self.assertEqual(self.view["repeatTotal"], 2)

    def test_platform_link_reimport_and_unlink(self):
        for site, count in ((CHESS, 2), (LICHESS, 1)):
            data, scores = sample_game(site, 1, count, 4)
            moves = list(parse_pgn(data.pgn).mainline_moves())
            for i, ev in scores.items():
                legal = chess.Board(ev.fen).legal_moves
                other = next(m for m in legal if i == len(moves) or moves[i] != m)
                scores[i] = replace(ev, pv=(other.uci(),))
            game_id = self.lib.add_game(data)
            add_report(self.lib, game_id, data.pgn, scores)
            self.assertEqual(self.lib.add_game(data), game_id)
        self.show("chess:rooklight")
        self.insights.switchTab("repeats")
        self.assertEqual((self.view["repeatTotal"], self.view["repeatGames"]), (2, 1))
        self.assertTrue(self.lab.linkAccounts("chess:rooklight", "lichess:nightfile"))
        self.assertEqual((self.view["repeatTotal"], self.view["repeatGames"]), (3, 2))
        self.lab.setFilter("platform", LICHESS)
        self.assertEqual((self.view["repeatTotal"], self.view["repeatGames"]), (1, 1))
        self.lab.reset()
        self.assertTrue(self.lab.unlinkAccounts())
        self.assertEqual((self.view["repeatTotal"], self.view["repeatGames"]), (2, 1))

    def test_cancel_background_progress_filter_and_refresh(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.open_db(Path(temp.name) / "library.sqlite3")
        for opponent in ("Beth", "Bob"):
            text = GAME.replace("Beth", opponent)
            add_report(self.lib, self.lib.add_game(entry(text)), text, reports())
        self.show()
        stopped = Event()

        def pending(db, sources, stop, progress):
            read_evidence(db, sources[0])
            progress(1)
            if stop.wait(5):
                stopped.set()
            return {}

        with patch("chess_analyze.motifs.scan", pending):
            self.insights.switchTab("repeats")
            snapshots = []
            progress = []
            self.insights.changed.connect(lambda: snapshots.append(self.view["tab"]))
            self.insights.scanProgressChanged.connect(lambda: progress.append(self.insights.scanProgress))
            self.wait_for(lambda: self.view["scanDone"] == 1)
            self.assertEqual(progress, [1])
            self.assertFalse(snapshots, "A progress tick must not rebind the whole statistics screen")
            self.assertTrue(self.view["scanning"])
            self.assertEqual(self.view["scanTotal"], 2)
            self.assertFalse(self.view["rows"])
            self.insights.cancelScan()
            self.wait_for(stopped.is_set)
            self.assertFalse(self.view["scanning"])
            self.assertTrue(self.view["scanCancelled"])
        self.lab.refresh()
        self.wait_for(lambda: not self.lab.status["busy"] and not self.view["scanning"])
        self.assertEqual(self.view["repeatTotal"], 4)
        self.assertFalse(self.view["scanCancelled"])
        stopped.clear()
        with patch("chess_analyze.motifs.scan", pending):
            self.lab.refresh()
            self.wait_for(lambda: self.view["scanning"] and self.view["scanDone"] == 1)
        # A long SQLite read transaction would block saving the new filter.
        self.lib.db.execute("PRAGMA busy_timeout=100")
        self.lab.setFilter("opponent", "Bob")
        self.wait_for(lambda: stopped.is_set() and not self.view["scanning"])
        self.assertEqual((self.view["repeatTotal"], self.view["repeatGames"]), (2, 1))
        self.assertFalse(self.view["scanError"])
