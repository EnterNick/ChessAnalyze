"""Drive manual and automatic move checks through the desktop and worker thread."""

import asyncio
import random
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

import chess
import chess.pgn
from PySide6.QtCore import Qt
from test_checks import TEXT, control
from test_desktop import ENGINE, DesktopCase, tick, visible_child
from test_grading_v2 import evaluation, position
from test_insights import PROFILE, add_report
from test_report_comparison import DATA, POSITIONS, saved_pair
from test_variations import entry

from chess_analyze.check_store import check_rows
from chess_analyze.engine import file_hash
from chess_analyze.grading import CLASSIC, RULES


class DesktopCheckTests(DesktopCase):
    def setUp(self):
        super().setUp()
        self.desk.probe.automatic(False)

    def open_sample(self):
        d = self.desk
        d.setGradingV2(True)
        d.runner.path = "test-engine"
        _, _, before, after = position()
        gid = d.library.add_game(entry(TEXT))
        report = add_report(d.library, gid, TEXT, {0: before, 1: after})
        d.open_source(gid, "", report, ply=1)
        self.assertEqual(d.position["grade"]["key"], "possible_inaccuracy")
        return gid, report

    def test_settings_switch_all_labels_and_remember_selection_without_starting_search(self):
        d = self.desk
        self.assertFalse(d.gradingV2)
        d.select(8)
        self.assertEqual(d.position["grade"]["rules"], CLASSIC)
        graph, loss = d.timeline["graph"], d.position["loss"]
        self.click("settingsOpen")
        self.click("gradingV2")
        self.assertTrue(d.gradingV2)
        self.assertTrue(d.automaticChecks)
        self.click("automaticChecks")
        self.key(Qt.Key_Escape)
        self.assertFalse(d.automaticChecks)
        self.assertIsNone(d.runner.job)
        self.assertEqual(d.position["grade"]["key"], "possible_blunder")
        self.assertEqual(d.timeline["rows"][3]["b"]["grade"]["key"], "possible_blunder")
        self.assertEqual((d.timeline["graph"], d.position["loss"]), (graph, loss))
        self.shutdown()
        self.launch()
        d = self.desk
        self.assertTrue(d.gradingV2)
        self.assertFalse(d.automaticChecks)
        self.assertIsNone(d.runner.job)
        d.select(8)
        self.assertEqual(d.position["grade"]["rules"], RULES)
        d.setGradingV2(False)
        self.assertEqual(d.position["grade"]["key"], "blunder")
        self.assertIsNone(d.runner.job)

    async def confirm(self, path, profile, budget, targets, send, priority):
        self.assertEqual(profile, PROFILE)
        self.assertEqual(budget, control().profile.budget)
        send("checked", (targets[0], control()))
        return "checked"

    def test_confirm_from_dialog_restore_and_change_rules_without_another_engine_call(self):
        gid, report = self.open_sample()
        d = self.desk
        with patch("chess_analyze.runner.run_checks", side_effect=self.confirm) as run:
            self.click("gradeDetails")
            self.click("verifyMove")
            self.until(lambda: not d.runner.job)
            self.assertIn("Подтверждено", self.item("checkStatus").property("text"))
            self.assertIsNotNone(self.item("checkReading_1"))
            self.assertIsNone(visible_child(self.window.contentItem(), "verifyMove"))
            self.key(Qt.Key_Escape)
            self.assertEqual(d.position["grade"]["key"], "inaccuracy")
            self.assertEqual(d.timeline["rows"][0]["w"]["grade"]["status"], "confirmed")
            d.setGradingV2(False)
            self.assertEqual(d.position["grade"]["key"], "blunder")
            d.setGradingV2(True)
            self.assertEqual(d.position["grade"]["status"], "confirmed")
            self.shutdown()
            self.launch()
            d = self.desk
            d.open_source(gid, "", report, ply=1)
            self.assertEqual(d.position["grade"]["status"], "confirmed")
            self.assertEqual(d.position["loss"], 22.7)
            d.checkMove()
            run.assert_awaited_once()
            self.assertIsNone(d.runner.job)

    def test_cancel_from_dialog_and_ignore_late_result(self):
        gid, report = self.open_sample()
        d = self.desk
        started = Event()

        async def hold(path, profile, budget, targets, send, priority):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                send("checked", (targets[0], control()))

        with patch("chess_analyze.runner.run_checks", side_effect=hold):
            self.click("gradeDetails")
            self.click("verifyMove")
            self.until(started.is_set)
            self.assertTrue(d.runner.state["checking"])
            self.assertEqual(self.item("verifyMove").property("text"), "Остановить")
            d.setGradingV2(False)
            self.assertTrue(d.gradingV2)
            self.click("verifyMove")
            self.until(lambda: not d.runner.job)
        self.assertEqual(check_rows(d.library.db, report), ())
        self.assertEqual(d.position["grade"]["key"], "possible_inaccuracy")
        self.assertEqual((d.game_id, d.report_id), (gid, report))
        self.assertIn("остановлена", self.notes[-1][0])

    def test_running_check_stays_with_its_source_after_a_game_switch(self):
        gid, report = self.open_sample()
        d = self.desk
        release = Event()

        async def hold(*args):
            while not release.is_set():
                await asyncio.sleep(.01)
            return await self.confirm(*args)

        with patch("chess_analyze.runner.run_checks", side_effect=hold):
            d.checkMove()
            self.assertTrue(d.runner.state["checking"])
            d.openDemo()
            other = d.position
            release.set()
            self.until(lambda: not d.runner.job)
        self.assertEqual(d.position, other)
        self.assertEqual(check_rows(d.library.db, d.report_id), ())
        d.open_source(gid, "", report, ply=1)
        self.assertEqual(d.position["grade"]["status"], "confirmed")

    def test_cancel_during_engine_shutdown_discards_already_received_pair(self):
        _, report = self.open_sample()
        d = self.desk

        async def hold(*args):
            await self.confirm(*args)
            await asyncio.Event().wait()

        with patch("chess_analyze.runner.run_checks", side_effect=hold):
            d.checkMove()
            self.until(lambda: d.runner.job.pending_check is not None)
            d.runner.stop()
            self.until(lambda: not d.runner.job)
        self.assertEqual(check_rows(d.library.db, report), ())
        self.assertEqual(d.position["grade"]["key"], "possible_inaccuracy")

    def test_personal_statistics_show_coverage_and_keep_unrated_filters_readable(self):
        self.open_sample()
        lab = self.desk.lab
        lab.suggest("Alice")
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.until(lambda: not lab.status["busy"])
        tick(75)
        self.click("topic_categories")
        self.assertEqual(self.item("categoryShare").property("text"), "0%")
        for width in (1390, 420):
            self.window.resize(width, 810)
            tick(70)
            label = self.item("categoryTitle_possible_inaccuracy")
            self.assertFalse(label.property("truncated"))
            self.assertGreaterEqual(label.height(), label.property("contentHeight"))
        lab.insights.select("possible_inaccuracy")
        tick(60)
        self.assertEqual(self.item("categoryShare").property("text"), "1")
        self.assertEqual(lab.detail["total"], 1)
        self.desk.setGradingV2(False)
        self.until(lambda: not lab.status["busy"])
        tick(75)
        self.assertFalse(lab.insights.view["selected"])
        self.assertEqual(self.item("categoryShare").property("text"), "100%")

    def test_old_engine_has_a_shortcut_to_a_compatible_saved_report(self):
        gid, report = self.open_sample()
        d = self.desk
        other = replace(PROFILE, build="different", networks=("sample.nnue",))
        same_data = d.library.positions(report)
        second = add_report(d.library, gid, TEXT, same_data, other)
        d.runner.identity = asdict(other)
        d.runner.identity.pop("budget")
        d.runner.engine_name = other.name
        d.runner.changed.emit()
        d.open_source(gid, "", report, ply=1)
        self.click("gradeDetails")
        self.assertIsNone(visible_child(self.window.contentItem(), "verifyMove"))
        self.assertEqual(self.item("compatibleReport").property("text"), "Открыть отчёт")
        self.click("compatibleReport")
        self.assertEqual(d.report_id, second)
        self.assertEqual(d.position["ply"], 1)
        self.assertIsNotNone(self.item("verifyMove"))
        self.assertIsNone(d.runner.job)

    @unittest.skipUnless(ENGINE, "Set STOCKFISH_PATH to check the original calibration build")
    def test_live_stockfish_uses_the_same_roots_and_preserves_a_real_disagreement(self):
        if file_hash(Path(ENGINE)) != DATA["profile"]["build"]:
            self.skipTest("Different Stockfish build")
        d = self.desk
        d.setGradingV2(True)
        d.runner.path = ENGINE
        for code, expected in (("V32", "confirmed"), ("V27", "disputed")):
            case = next(row for row in POSITIONS if row["case"] == code)
            gid, _, ids = saved_pair(d.library, case)
            d.open_source(gid, "", ids[0], ply=1)
            d.checkMove()
            self.until(lambda: not d.runner.job, timeout=30)
            self.assertEqual(d.position["grade"]["status"], expected, self.notes)
            self.assertEqual(d.position["grade"]["readings"][1]["nodes"], 90_000)
            if code == "V27":
                self.assertEqual(d.position["grade"]["checkNodes"], 300_000)
                d.checkMove()
                self.until(lambda: not d.runner.job, timeout=30)
                self.assertFalse(d.position["grade"]["canCheck"])
                self.assertEqual(len(d.position["grade"]["readings"]), 3)
                self.assertEqual(d.position["grade"]["key"], "disputed")
            self.assertEqual(check_rows(d.library.db, ids[1]), ())

    def test_auto_check_only_after_new_analysis_and_cancellation_keeps_complete_report(self):
        d = self.desk
        d.setGradingV2(True)
        d.runner.path = "test-engine"
        d.runner.budget = PROFILE.budget
        game = chess.pgn.Game(headers={"White": "Alice", "Black": "Bob", "Result": "1-0"})
        board, move, a, b = position()
        node = game.add_variation(move)
        board.push(move)
        values = {0: a, 1: b}
        # 60 positions leave room for exactly one complete round.
        rng = random.Random(42)
        for ply in range(2, 60):
            node = node.add_variation(rng.choice(list(board.legal_moves)))
            board.push(node.move)
            reply = next(iter(board.legal_moves)).uci()
            values[ply] = evaluation(board, 79, 64.1, True, (reply,))
        gid = d.library.add_game(entry(str(game)))
        d.open_source(gid, "", 0, ply=1)
        started = Event()

        async def game_analysis(path, budget, game, completed, stop, send, priority):
            send("profile", PROFILE)
            if completed.get(PROFILE.key):
                return "cached"
            for item in values.items():
                send("position", item)
            return "complete"

        async def hold(*args):
            started.set()
            await asyncio.Event().wait()

        with (patch("chess_analyze.runner.analyse", side_effect=game_analysis),
              patch("chess_analyze.runner.run_checks", side_effect=hold) as run):
            d.analyse()
            self.until(started.is_set, timeout=8)
            self.assertTrue(d.runner.job.control.automatic)
            self.assertEqual(d.runner.state["checkTotal"], 1)
            self.assertEqual(d.runner.state["checkPly"], 1)
            d.runner.stop()
            self.until(lambda: not d.runner.job)
            self.assertTrue(d.reports["active"]["complete"])
            self.assertEqual(d.library.positions(d.report_id), values)
            self.assertEqual(check_rows(d.library.db, d.report_id), ())
            self.assertEqual(d.position["grade"]["key"], "possible_inaccuracy")
            d.analyse()
            self.until(lambda: not d.runner.job)
            run.assert_awaited_once()
            self.assertTrue(d.reports["active"]["complete"])
            self.assertIn("сохранённый", self.notes[-1][0])
