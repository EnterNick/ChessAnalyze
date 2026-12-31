"""Compare saved evidence through the same desktop entry point used by «Почему?»."""

import unittest
from dataclasses import replace

import chess.pgn
from PySide6.QtCore import QPointF, Qt
from test_calibration import DATA, POSITIONS
from test_desktop import DesktopCase, tick, visible_child
from test_grading import DEMO, DEMO_EVALS
from test_insights import PROFILE, add_report
from test_variations import entry

from chess_analyze.catalog import profiles
from chess_analyze.comparison import _difference, compare_reports
from chess_analyze.engine import Budget, Evaluation, Profile
from chess_analyze.game import parse_pgn
from chess_analyze.grading import CLASSIC, LABELS
from chess_analyze.library import Library
from chess_analyze.review import Review


def saved_pair(lib, case):
    a = chess.Board(case["fen"])
    move = a.parse_uci(case["move"])
    b = a.copy()
    b.push(move)
    result = b.result() if b.is_game_over() else "1/2-1/2"
    game = chess.pgn.Game(headers={"SetUp": "1", "FEN": case["fen"], "Result": result})
    game.add_variation(move)
    text = str(game)
    game_id = lib.add_game(entry(text))
    ids = []
    for mode, name in (("report", "profile"), ("deeper", "comparison")):
        profile = dict(DATA[name])
        profile["budget"] = Budget(**profile["budget"])
        scores = {0: Evaluation.from_dict(dict(case[mode]["before"], fen=a.fen())),
                  1: Evaluation.from_dict(dict(case[mode]["after"], fen=b.fen()))}
        ids.append(add_report(lib, game_id, text, scores, Profile(**profile)))
    return game_id, text, ids


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(":memory:")
        self.addCleanup(self.lib.close)

    def test_control_pairs_keep_both_categories_losses_and_line_roots(self):
        for case in POSITIONS:
            with self.subTest(case=case["case"]):
                gid, text, (first, second) = saved_pair(self.lib, case)
                review = Review(parse_pgn(text), rules=CLASSIC)
                review.set_report(self.lib.positions(first))
                review.select(1)
                data = compare_reports(self.lib, gid, first, review)
                self.assertNotIn("error", data)
                self.assertEqual(data["selected"], second)
                self.assertEqual(data["conditions"], "Различие в условиях поиска — лимит узлов.")
                rows = data["rows"]
                for col, mode in enumerate(("report", "deeper"), 1):
                    ref = case[mode]
                    self.assertEqual(rows[1][col], LABELS[ref["category"]][0])
                    drop = ref["loss"]
                    self.assertEqual(rows[2][col], "—" if drop is None else f"{drop:.2f} п.п.".replace(".", ",", 1))
                if case["case"] == "C41":
                    self.assertIn("5... Qf6 6. Bg2", data["reply"])
                    self.assertIn("6... Bxa3 или 6... Ng4", data["reply"])
                    self.assertIn("5. Bg2", data["instead"])
                elif case["case"] == "V14":
                    self.assertEqual(rows[4][1:], ["3... c5", "3... c5"])
                    self.assertEqual(rows[1][1:], ["Зевок", "Неточность"])
                elif case["case"] == "V16":
                    self.assertEqual(rows[1][1:], ["Нужна проверка", "Зевок"])
                    self.assertEqual(rows[2][1:], ["0,15 п.п.", "49,50 п.п."])
                elif case["case"] == "V04":
                    self.assertIn("Пат", data["reply"])
                    self.assertEqual(rows[3][1], "#+1 → ½–½")
                    self.assertEqual(rows[4][1:], ["1. Qb7#", "1. Qb7#"])
                    self.assertEqual(rows[5][1:], ["—", "—"])
                elif case["case"] == "V06":
                    # The engine kept moving kings after the last two rooks came off.
                    self.assertIn("до 2. Kxb8 включительно", data["reply"])
                    self.assertNotIn("Kf7", data["reply"])

    def test_first_difference_compares_promotion_pieces_and_records_prefix_end(self):
        board = chess.Board("8/P7/8/8/8/8/2k5/5K2 w - - 0 1")
        first = (board.parse_uci("a7a8q"),)
        other = (board.parse_uci("a7a8r"),)
        self.assertIn("a8=Q или 1. a8=R", _difference(board, first, other))
        after = board.copy()
        after.push(first[0])
        longer = (*first, after.parse_uci("c2d2"))
        self.assertIn("первом отчёте", _difference(board, first, longer))
        self.assertIn("втором отчёте", _difference(board, longer, first))
        self.assertIn("1... Kd2", _difference(board, longer, first))
        self.assertEqual(board.move_stack, [])

    def test_profile_without_verified_settings_is_excluded_but_older_intact_copy_survives(self):
        lib = self.lib
        self.assertEqual(Profile.from_json(PROFILE.as_json(), PROFILE.key), PROFILE)
        first = add_report(lib, lib.add_game(entry(DEMO)), DEMO, DEMO_EVALS)
        text = DEMO.replace("Белые", "Alice")
        latest = add_report(lib, lib.add_game(entry(text)), text, DEMO_EVALS)
        self.assertNotEqual(first, latest)
        for raw in ("", "[]", "{}", replace(PROFILE, build="other").as_json()):
            with lib.db:
                lib.db.execute("UPDATE reports SET profile=? WHERE id=?", (raw, latest))
            self.assertIsNone(Profile.from_json(raw, PROFILE.key))
            self.assertEqual([row["key"] for row in profiles(lib.db)], [PROFILE.key])
        with lib.db:
            lib.db.execute("UPDATE reports SET profile='{}' WHERE id=?", (first,))
        self.assertFalse(profiles(lib.db))

    def test_only_complete_matching_reports_with_two_intact_positions_are_available(self):
        lib = self.lib
        gid = lib.add_game(entry(DEMO))
        active = add_report(lib, gid, DEMO, DEMO_EVALS)
        review = Review(parse_pgn(DEMO))
        review.set_report(DEMO_EVALS)
        review.select(10)
        params = lib, gid, active, review
        profile = Profile("Second", "new", ("new.nnue",), Budget(300_000, 2, 128), method=2)
        other = lib.begin_report(gid, review.history, profile, len(DEMO_EVALS))
        self.assertIn("не завершён", compare_reports(*params)["error"])
        other = add_report(lib, gid, DEMO, DEMO_EVALS, profile)
        changes = compare_reports(*params)["conditions"]
        for change in ("движок", "сборка", "сети", "метод", "лимит", "потоки", "память"):
            self.assertIn(change, changes)
        for ply, ev in ((9, DEMO_EVALS[8]), (10, DEMO_EVALS[11]),
                        (10, replace(DEMO_EVALS[10], pv=("c4f7", "0000"))),
                        (0, replace(DEMO_EVALS[0], wdl=(0, 0, 0)))):
            lib.save_position(other, ply, ev)
            self.assertIn("повреждён", compare_reports(*params, other)["error"])
            lib.save_position(other, ply, DEMO_EVALS[ply])
        with lib.db:
            lib.db.execute("UPDATE reports SET history='different' WHERE id=?", (other,))
        self.assertIn("истории", compare_reports(*params, other)["error"])
        lib.save_position(active, 9, replace(DEMO_EVALS[9], cp=77))
        self.assertIn("изменился", compare_reports(*params)["error"])


class ComparisonWindowTests(DesktopCase):
    def setUp(self):
        super().setUp()
        self.desk.probe.automatic(False)
        self.window.resize(1024, 680)
        tick(60)

    def test_revalidate_both_columns_in_place_and_keep_selected_report_and_branch(self):
        d = self.desk
        lib = d.library
        original = d.report_id
        saved = lib.setting(f"report/{d.game_id}")
        d.select(10)
        d.respond(2)
        state = d.position
        self.click("gradeDetails")
        self.click("compareReports")
        self.assertIn("второй полный", self.item("comparisonError").property("text"))
        other = add_report(lib, d.game_id, DEMO, DEMO_EVALS, PROFILE)
        add_report(lib, d.game_id, DEMO, DEMO_EVALS, replace(PROFILE, name="Third"))
        d._load_reports(original)
        tick(60)
        self.assertEqual(self.item("reportCell_6_1").property("text"), "Stockfish 16")
        self.assertEqual(self.item("reportCell_6_2").property("text"), "Third")
        self.item("otherReport").forceActiveFocus(Qt.TabFocusReason)
        self.key(Qt.Key_Down)
        self.assertEqual(self.item("reportCell_6_2").property("text"), "Fixture")
        with lib.db:
            lib.db.execute("DELETE FROM reports WHERE id=?", (other,))
        d._load_reports(original)
        tick(60)
        self.assertIn("удалён", self.item("comparisonError").property("text"))
        self.assertIsNone(visible_child(self.window.contentItem(), "reportCell_6_2"))
        self.click("backToGrade")
        self.click("compareReports")
        self.assertEqual(self.item("reportCell_6_2").property("text"), "Third")
        self.click("closeGradeReason")
        self.assertEqual(d.position, state)
        self.assertEqual(d.report_id, original)
        self.assertEqual(lib.setting(f"report/{d.game_id}"), saved)
        self.assertFalse(d.runner.state["busy"])

    def test_compact_fact_navigation_after_comparing(self):
        d = self.desk
        self.window.resize(450, 475)
        for code, reply in (("C41", True), ("C79", False)):
            with self.subTest(case=code):
                case = next(c for c in POSITIONS if c["case"] == code)
                _, text, (first, _) = saved_pair(d.library, case)
                self.assertTrue(d.importText(text))
                d._load_reports(first)
                d.select(1)
                tick(80)
                self.click("quickGrade")
                self.click("compareReports")
                self.assertTrue(self.item("reportCell_2_1").property("text"))
                self.key(Qt.Key_PageDown)
                button = self.item("closeGradeReason")
                self.assertLess(button.mapToScene(QPointF(0, button.height())).y(), self.window.height())
                self.key(Qt.Key_PageUp)
                self.click("backToGrade")
                self.click("showGradeFact")
                self.assertEqual(d.position["branch"], 1)
                self.assertEqual(d.position["responding"], reply)
                self.assertEqual(d.position["ply"], 1)
                self.assertEqual(d.report_id, first)
                self.key(Qt.Key_Escape)

    def test_empty_profile_metadata_does_not_replace_the_active_report(self):
        d = self.desk
        original = d.report_id
        other = add_report(d.library, d.game_id, DEMO, DEMO_EVALS)
        d.select(10)
        d._load_reports(original)
        self.click("gradeDetails")
        self.click("compareReports")
        self.assertEqual(self.item("reportCell_6_2").property("text"), "Fixture")
        with d.library.db:
            d.library.db.execute("UPDATE reports SET profile='' WHERE id=?", (other,))
        self.click("refreshComparison")
        self.assertIn("повреждённые настройки", self.item("comparisonError").property("text"))
        self.assertEqual(d.report_id, original)
        self.assertTrue(d.reports["active"]["complete"])
        self.key(Qt.Key_Escape)
        d._load_reports(other)
        tick(60)
        self.assertEqual(d.report_id, other)
        self.assertFalse(d.reports["active"]["complete"])
        self.assertEqual(d.position["grade"]["key"], "missing")
        self.assertFalse(d.position["before"])
        self.click("gradeDetails")
        self.click("compareReports")
        self.assertIn("Открытый отчёт", self.item("comparisonError").property("text"))
        self.assertIsNone(visible_child(self.window.contentItem(), "gradeDeeper"))
