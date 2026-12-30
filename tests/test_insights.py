"""Known positions, denominators, and round trips between the statistics and the board."""

import unittest
from dataclasses import replace

from PySide6.QtCore import Qt
from test_desktop import DesktopCase, tick
from test_variations import EXAMPLE, GAME, entry, values

from chess_analyze.analytics import Sample, Statistics
from chess_analyze.catalog import matches
from chess_analyze.engine import Budget, Evaluation, Profile
from chess_analyze.game import parse_pgn
from chess_analyze.library import Library
from chess_analyze.records import Line, Record, scored
from chess_analyze.review import Review

PROFILE = Profile("Fixture", "sample", (), Budget(30_000))

# Frozen Stockfish 19 WDL (wins, losses) and first move at 30,000 nodes, 1 thread,
# 32 MiB hash. This intentionally needs no engine binary or Chess.com connection.
REFERENCE = (
    (62, 5, "e2e4"), (44, 8, "c7c5"), (116, 3, "d2d4"), (83, 4, "g8f6"),
    (124, 2, "f1d3"), (70, 5, "e7e5"), (291, 1, "f2f4"), (210, 1, "c7c6"),
    (269, 1, "d1d2"), (324, 1, "b8d7"), (340, 1, "e3h6"), (196, 1, "c8g4"),
    (258, 1, "h2h3"), (50, 7, "b7b5"), (70, 5, "c4d3"), (15, 23, "b5b4"),
    (85, 4, "e4e5"), (15, 23, "g4f3 g2f3 b8d7"), (786, 0, "f3g5"), (980, 0, "e7e6"),
    (1000, 0, "h2h3"), (1000, 0, "b5b4"), (1000, 0, "g2g4"), (1000, 0, "b5b4"),
)


def reference():
    frames = Review(parse_pgn(EXAMPLE)).frames
    return {i: Evaluation(frames[i].fen, (wins, 1000 - wins - losses, losses), cp=wins - losses,
                          pv=tuple(moves.split())) for i, (wins, losses, moves) in enumerate(REFERENCE)}


def add_report(lib, game_id, text=GAME, scores=None, profile=PROFILE):
    scores = values() if scores is None else scores
    report = lib.begin_report(game_id, Line.read(text).history, profile, len(scores))
    for ply, ev in scores.items():
        lib.save_position(report, ply, ev)
    lib.finish_report(report)
    return report


class SourceTests(unittest.TestCase):
    def setUp(self):
        lib = Library(":memory:")
        lib.add_game(entry(GAME))
        self.game = matches(lib.db)[0]
        lib.close()
        self.line = Line.read(GAME)

    def test_numeric_links_equal_the_exact_denominator_and_numerator_in_every_group(self):
        scores = values()
        scores[0] = replace(scores[0], mate=3, cp=None)
        scores[3] = replace(scores[3], mate=-4, cp=None)
        scores[4] = replace(scores[4], pv=())
        games = [Sample(self.game, "w", scored(self.line, 10, scores)),
                 Sample(replace(self.game, id=22, month="2023/11"), "b", scored(self.line, 20, values())),
                 Sample(replace(self.game, id=23), "w", Record(self.line))]
        stats = Statistics(games, 5, 80, "2024/03")
        self.assertEqual(len(stats.links["mates"][1]), 2)
        self.assertEqual(stats.links["missing"][1][0].ply, 5)
        self.assertEqual(stats.links["unreviewed"][1][0].game_id, 23)
        self.assertEqual([s.ply for s in stats.links["all"][1]], [2, 4, 6])
        for group in stats.summary["groups"]:
            for row in group["rows"]:
                key = row["key"]
                with self.subTest(key=key):
                    sources = stats.groups[group["key"]][key.split("/", 1)[1]]
                    valid = [s for s in sources if s.drop is not None]
                    above = [s for s in valid if s.drop > 5]
                    self.assertEqual((stats.links[key][1], row["n"]), (valid, len(valid)))
                    self.assertEqual((stats.links[key + "/above"][1], row["above"]), (above, len(above)))
        self.assertIsNone(stats.links["mates"][1][0].drop)
        self.assertIsNone(stats.summary["groups"][0]["rows"][1]["share"])

    def test_advantage_after_opponents_move_and_initial_position(self):
        scores = values()
        scores[0] = replace(scores[0], wdl=(510, 0, 490))
        record = scored(self.line, 1, scores)
        stats = Statistics([Sample(self.game, "w", record)], 5, 90, "")
        self.assertEqual(stats.links["reached/loss"][1][0].ply, 2)
        self.assertEqual(stats.links["reached"][1][0].row()["expected"], 90)
        stats = Statistics([Sample(self.game, "w", record)], 5, 50, "")
        self.assertEqual(stats.links["reached"][1][0].ply, 0)


class AnalyticsTests(DesktopCase):
    def setUp(self):
        super().setUp()
        self.desk.probe.automatic(False)
        self.lib = self.desk.library
        self.lab = self.desk.lab
        self.insight = self.lab.insights

    def show(self, player="Alex"):
        self.lab.suggest(player)
        self.click("page_2")
        self.until(lambda: not self.lab.status["busy"], timeout=12)
        tick(75)

    def test_reference_path_thresholds_save_and_back(self):
        game_id = self.lib.add_game(entry(EXAMPLE))
        report = add_report(self.lib, game_id, EXAMPLE, reference())
        self.show("erik")
        total = self.lab.stats["total"]
        self.assertEqual((total["above"], total["n"], total["share"]), (2, 11, 18.18))
        self.click("measure_stage/Дебют")
        row = self.insight.view["current"]
        self.assertEqual((row["above"], row["n"], row["share"]), (2, 10, 20))
        self.assertEqual([s["loss"] for s in self.lab.detail["rows"]], [39.7, 11.25])
        self.click("source_0")
        d = self.desk
        self.assertTrue(d.flipped)
        self.assertEqual(d.report_id, report)
        self.assertEqual(d.position["shown"], "9... Nbd7")
        self.click("variation_1")
        self.assertEqual(d.position["shown"], "10. gxf3")
        self.assertEqual(d.study["count"], 0)
        self.click("saveUntil")
        self.assertEqual(d.study["count"], 2)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["shown"], "9... Nbd7")
        self.assertTrue(d.flipped)
        self.click("backToOrigin")
        self.assertEqual(self.window.property("page"), 2)
        self.assertEqual(self.insight.view["key"], row["key"])
        self.assertEqual(self.item("exampleList").property("currentIndex"), 0)
        self.insight.select("all")
        self.lab.limits(1, 80)
        self.assertNotIn(20, [r["ply"] for r in self.lab.detail["rows"]])
        self.lab.limits(40, 80)
        tick(45)
        self.assertEqual(self.lab.stats["total"]["share"], 0)
        self.assertEqual(self.lab.detail["count"], 0)
        self.click("showNumeric")
        self.assertEqual(self.lab.detail["count"], 11)
        self.assertEqual(next(r["loss"] for r in self.lab.detail["rows"] if r["ply"] == 20), 1)
        self.insight.measure("median")
        self.assertEqual(self.lab.detail["count"], 11)
        self.assertEqual(self.lib.original_pgn(game_id), EXAMPLE)

    def test_return_to_105_after_more_groups_sort_resize_and_background_change(self):
        for i in range(110):
            text = GAME.replace("Beth", f"Beth{i:03}")
            add_report(self.lib, self.lib.add_game(entry(text)), text)
        self.show()
        self.assertEqual(self.lab.detail["count"], 110)
        self.assertEqual(len(self.lab.detail["rows"]), 100)
        for grouped in (False, True):
            with self.subTest(grouped=grouped):
                if grouped:
                    self.insight.subset(False)
                    self.insight.byDate(True)
                    self.click("groupExamples")
                    self.assertEqual(self.lab.detail["total"], 330)
                    self.assertEqual(self.lab.detail["count"], 110)
                view = self.item("exampleList")
                view.positionViewAtEnd()
                tick(65)
                self.click("moreExamples")
                self.assertEqual(view.property("count"), 110)
                view.positionViewAtEnd()
                tick(75)
                y = view.property("contentY")
                expected = self.lab.detail["rows"][104]
                self.click("source_104")
                self.assertEqual(self.lab.origin["index"], 104)
                self.assertEqual(self.desk.game_id, expected["id"])
                self.assertEqual(self.desk.report_id, expected["reportId"])
                self.assertEqual(self.desk.position["ply"], 1 if grouped else 3)
                self.desk.startStudy(True)
                self.assertTrue(self.desk.playLine("d2d4", False))
                self.lab.invalidate()
                self.click("backToOrigin")
                tick(270)
                self.assertTrue(self.lab.status["dirty"])
                self.assertTrue(view.hasActiveFocus())
                self.assertEqual(view.property("currentIndex"), 104)
                self.assertAlmostEqual(view.property("contentY"), y, delta=1)
                self.assertEqual(view.property("count"), 110)
                self.assertEqual(self.insight.view["grouped"], grouped)
                self.assertEqual(self.insight.view["recent"], grouped)
                self.key(Qt.Key_Return)
                self.click("nextExample")
                self.assertEqual(self.lab.origin["index"], 105)
                self.key(Qt.Key_Up, Qt.AltModifier)
                self.assertEqual(self.lab.origin["index"], 104)
                self.key(Qt.Key_Left, Qt.AltModifier)
        self.key(Qt.Key_Return)
        self.window.resize(450, 475)
        tick(75)
        self.click("backToOrigin")
        self.assertTrue(self.item("exampleList").hasActiveFocus())
        self.assertEqual(self.item("exampleList").property("currentIndex"), 104)
        self.key(Qt.Key_Escape)
        self.assertTrue(self.item("summaryScroll").isVisible())
        self.click("swapExamples")
        self.assertEqual(self.item("exampleList").property("currentIndex"), 104)

    def test_removed_game_or_report_cannot_silently_change_the_link(self):
        for i in range(4):
            text = GAME.replace("Beth", f"Beth{i}")
            game_id = self.lib.add_game(entry(text))
            add_report(self.lib, game_id, text, profile=replace(PROFILE, name="Other"))
            add_report(self.lib, game_id, text)
        self.show()
        rows = self.lab.detail["rows"]
        with self.lib.db:
            self.lib.db.execute("DELETE FROM reports WHERE id=?", (rows[1]["reportId"],))
        self.lib.delete_game(rows[2]["id"])
        self.assertTrue(self.lab.openExample(0))
        original_game = self.desk.game_id
        for index in (1, 2):
            self.lab.adjacent(1)
            self.assertEqual(self.desk.game_id, original_game)
            self.assertEqual(self.lab.origin["index"], 0)
            self.assertTrue(self.lab.detail["rows"][index]["error"])
        self.lab.adjacent(1)
        self.assertEqual(self.desk.game_id, rows[3]["id"])
        self.assertFalse(self.lab.origin["next"])
        self.lab.adjacent(-1)
        self.assertEqual(self.desk.game_id, original_game)
        self.click("backToOrigin")
        self.click("indexRefresh")
        self.until(lambda: not self.lab.status["busy"])
        self.assertEqual(self.lab.detail["total"], 2)

    def test_missing_reports_are_selected_but_queue_waits_for_confirmation(self):
        add_report(self.lib, self.lib.add_game(entry(GAME)))
        unreviewed = self.lib.add_game(entry(GAME.replace("Beth", "Chris")))
        self.show()
        self.click("missingReports")
        self.assertEqual(self.window.property("page"), 1)
        self.assertEqual([r["id"] for r in self.lab.games if r["selected"]], [unreviewed])
        self.assertEqual(self.desk.queue.state["total"], 0)
        self.click("batchPlan")
        self.assertTrue(self.window.property("dialogOpen"))
        self.key(Qt.Key_Escape)
        self.assertEqual(self.desk.queue.state["total"], 0)

    def test_periods_mates_advantage_and_empty_filter(self):
        scores = values()
        scores[0] = replace(scores[0], mate=3, cp=None)
        scores[3] = replace(scores[3], mate=-4, cp=None)
        scores[4] = replace(scores[4], pv=())
        add_report(self.lib, self.lib.add_game(entry(GAME)), scores=scores)
        older = GAME.replace("2024.03", "2023.10").replace("Beth", "Chris")
        add_report(self.lib, self.lib.add_game(entry(older)), older)
        self.show()
        self.assertEqual(self.lab.stats["missing"], 1)
        self.click("topic_period")
        self.assertEqual(self.lab.filters["split"], "2024/03")
        self.assertEqual([row["title"] for row in self.insight.view["rows"]], ["2023/10", "2024/03"])
        self.click("measure_period/later")
        self.assertEqual(self.lab.detail["count"], 0)
        self.assertIsNone(self.insight.view["current"]["share"])
        self.click("topic_reached")
        self.assertEqual(self.lab.detail["count"], 2)
        self.click("measure_reached/win")
        self.assertEqual(self.lab.detail["count"], 0)
        self.click("topic_mates")
        self.assertEqual(self.lab.detail["count"], 2)
        self.click("measure_mate/Мат упущен")
        self.assertEqual(self.lab.detail["rows"][0]["ply"], 1)
        self.lab.setFilter("opponent", "absent")
        tick(50)
        self.click("resolveEmpty")
        self.assertEqual(self.lab.status["personal"], 2)

    def test_archive_and_book_keep_the_selected_position(self):
        add_report(self.lib, self.lib.add_game(entry(GAME)))
        self.show()
        self.click("page_1")
        self.click("catalogGame_0")
        self.assertEqual(self.lab.origin["kind"], "archive")
        self.click("backToOrigin")
        self.assertTrue(self.item("catalogGames").hasActiveFocus())
        self.click("page_3")
        self.click("bookMove_e2e4")
        position = self.lab.explorer.position
        self.click("bookSource_e7e5")
        self.click("bookPosition_0")
        self.assertEqual(self.lab.origin["kind"], "positions")
        self.click("backToOrigin")
        self.assertTrue(self.item("sourceList").isVisible())
        self.click("closeSources")
        self.assertEqual(self.lab.explorer.position["fen"], position["fen"])
        self.click("bookStudy")
        self.assertEqual(self.lab.origin["kind"], "book")
        self.click("backToOrigin")
        self.assertEqual(self.window.property("page"), 3)
        self.assertEqual(self.lab.explorer.position["fen"], position["fen"])

    def test_delete_on_board_keeps_the_slot_visible_until_refresh(self):
        for name in ("Beth", "Chris"):
            text = GAME.replace("Beth", name)
            add_report(self.lib, self.lib.add_game(entry(text)), text)
        self.show()
        self.click("source_0")
        self.desk.remove(self.desk.game_id)
        tick(140)
        self.assertEqual(self.window.property("page"), 2)
        self.assertEqual(self.item("exampleList").property("currentIndex"), 0)
        self.assertTrue(self.lab.detail["rows"][0]["error"])
        self.assertEqual(self.lab.detail["count"], 2)
        self.assertTrue(self.lab.openExample(1))
        self.assertFalse(self.lab.origin["previous"])
        self.click("backToOrigin")
        self.click("indexRefresh")
        self.until(lambda: not self.lab.status["busy"])
        self.assertEqual(self.lab.detail["count"], 1)
