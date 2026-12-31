"""Cross-screen acceptance checks for the 1.7 review and personal categories."""

from dataclasses import replace

import chess
from PySide6.QtCore import Qt, QUrl
from test_calibration import POSITIONS
from test_desktop import DesktopCase, tick, visible_child
from test_grading import CATEGORIES, DEMO, DEMO_EVALS
from test_insights import PROFILE, add_report
from test_platforms import sample_game
from test_variations import GAME, entry, values

from chess_analyze.accounts import CHESS, LICHESS
from chess_analyze.analytics import Sample, Statistics
from chess_analyze.catalog import matches
from chess_analyze.engine import Budget, Evaluation
from chess_analyze.game import parse_pgn
from chess_analyze.grading import CLASSIC
from chess_analyze.records import Line, Record, scored


def reports():
    choices = ("d2d4", "c7c5", "b1c3", "g8f6", "f1c4", "f8c5", "e1g1")
    return {i: replace(ev, pv=(choices[i],)) for i, ev in values().items()}


class CategoryTests(DesktopCase):
    def setUp(self):
        super().setUp()
        self.desk.probe.automatic(False)
        self.lib = self.desk.library
        self.lab = self.desk.lab
        self.insights = self.lab.insights

    def settle(self):
        self.until(lambda: not self.lab.status["busy"], timeout=12)
        tick(75)

    def show(self, player):
        self.lab.suggest(player)
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.settle()
        self.click("topic_categories")

    def test_demo_two_roots_details_and_colour_selection(self):
        d = self.desk
        self.window.resize(1366, 768)
        d.select(10)
        before = d._study.dump()
        original = self.lib.original_pgn(d.game_id)
        played = d.position["fen"]
        self.assertEqual(d.position["grade"]["key"], "allowed")
        self.assertEqual(d.position["actualNext"], "6. Bxf7+")
        self.click("gradeDetails")
        self.assertIn("0,25%", self.item("gradeReason").property("text"))
        self.key(Qt.Key_Escape)
        self.click("reply")
        self.assertTrue(d.position["responding"])
        self.assertEqual(d.position["fen"], played)
        self.assertEqual(d.position["arrows"], [{"path": [chess.C4, chess.F7], "kind": "threat"}])
        self.key(Qt.Key_End)
        self.assertEqual(d.position["shown"], "7. Nd5#")
        self.assertEqual(d.position["ply"], 10)
        self.key(Qt.Key_F)
        self.click("compare")
        self.assertFalse(d.position["responding"])
        self.assertEqual(d.position["fen"], DEMO_EVALS[9].fen)
        self.assertEqual([a["kind"] for a in d.position["arrows"]], ["played", "engine"])
        self.key(Qt.Key_Right)
        self.assertEqual(d.position["shown"], "5... dxe5")
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["fen"], played)
        self.assertTrue(d.flipped)
        self.assertEqual(d._study.dump(), before)
        self.assertEqual(self.lib.original_pgn(d.game_id), original)
        self.click("showTotals")
        self.click("gradeCount_blunder_b")
        self.assertEqual(d.position["ply"], 6)
        self.assertEqual(d.position["subset"]["count"], 2)
        self.assertEqual(d.position["actualNext"], "4. Nc3")
        self.click("reply_0")
        self.assertEqual(d.position["shown"], "4. h3")
        self.key(Qt.Key_Escape)
        self.key(Qt.Key_Right)
        self.assertEqual(d.position["ply"], 8)
        self.assertTrue(d.position["atEnd"])
        self.assertEqual(d.position["loss"], 44.85)
        self.key(Qt.Key_Home)
        self.assertEqual(d.position["ply"], 6)
        self.click("clearCategory")
        self.assertFalse(d.position["subset"])
        self.key(Qt.Key_Right)
        self.assertEqual(d.position["ply"], 7)
        self.assertFalse(d.runner.job)

    def test_preserve_answer_then_switch_to_numbers_restart_and_export(self):
        d = self.desk
        d.select(6)
        self.click("reply_0")
        answer = d.position
        self.shutdown()
        self.launch()
        d = self.desk
        self.assertEqual(d.position["fen"], answer["fen"])
        self.assertTrue(d.position["responding"])
        d.setCategories(False)
        self.assertFalse(d.position["preview"])
        self.assertFalse(d.study["resume"])
        d.respond(1)
        self.assertFalse(d.position["preview"])
        tick(60)
        for name in ("gradeDetails", "reply", "showTotals"):
            self.assertIsNone(visible_child(self.window.contentItem(), name))
        self.click("compare")
        self.assertEqual(d.position["fen"], DEMO_EVALS[5].fen)
        self.key(Qt.Key_Escape)
        self.shutdown()
        self.launch()
        d = self.desk
        self.assertFalse(d.categories)
        d.setCategories(True)
        d.select(6)
        d.respond(1)
        self.click("saveUntil")
        self.assertEqual(d.study["count"], 1)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["ply"], 6)
        file = self.directory / "с пояснениями.pgn"
        d.exportComments(QUrl.fromLocalFile(str(file)))
        contents = file.read_text(encoding="utf-8")
        self.assertEqual(contents.count("Зевок"), 2)
        self.assertIn("44,85 п.п.", contents)
        self.assertEqual(len(list(parse_pgn(contents).mainline())), 13)
        self.assertFalse(d.runner.job)

    def test_partial_profile_and_damaged_score_do_not_reuse_labels(self):
        d = self.desk
        first = d.report_id
        alt = replace(PROFILE, budget=Budget(300_000))
        history = Line.read(DEMO).history
        report = self.lib.begin_report(d.game_id, history, alt, len(DEMO_EVALS))
        for index in range(7):
            self.lib.save_position(report, index, DEMO_EVALS[index])
        d.selectCategory("blunder", "b")
        d._load_reports(report)
        self.assertFalse(d.reports["active"]["complete"])
        self.assertFalse(d.position["subset"])
        self.assertEqual(d.position["grade"]["key"], "blunder")
        d.selectCategory("pending", "b")
        self.assertEqual(d.position["ply"], 8)
        self.assertEqual(d.position["grade"]["key"], "pending")
        for ply in (7, 8):
            self.lib.save_position(report, ply, DEMO_EVALS[ply])
            d._evaluated(d.game_id, report, ply, DEMO_EVALS[ply])
        tick(130)
        self.assertFalse(d.position["subset"])
        self.assertEqual(d.position["grade"]["key"], "blunder")
        d.chooseReport(next(i for i, row in enumerate(d.reports["items"]) if row["id"] == first))
        d.select(10)
        self.assertEqual(d.position["grade"]["key"], "allowed")
        d._evaluated(d.game_id, report, 10, DEMO_EVALS[8])
        self.assertEqual(d.position["grade"]["key"], "allowed")
        with self.lib.db:
            self.lib.db.execute("UPDATE positions SET evaluation='{}' WHERE report_id=? AND ply=10", (first,))
        d._load_reports(first)
        self.assertEqual(d.position["grade"]["key"], "missing")
        self.assertFalse(d.reports["active"]["complete"])
        self.assertNotIn(10, self.lib.completed(d.game_id, history, d._review.frames)[d.reports["active"]["key"]])
        file = self.directory / "partial.pgn"
        d.exportComments(QUrl.fromLocalFile(str(file)))
        self.assertFalse(file.exists())
        self.assertTrue(self.notes[-1][1])
        self.lib.save_position(first, 10, DEMO_EVALS[10])
        d._load_reports(first)
        self.assertEqual(d.position["grade"]["key"], "allowed")
        self.assertTrue(d.reports["active"]["complete"])

    def test_counts_by_side_and_zero_denominator(self):
        game_id = self.lib.add_game(entry(GAME))
        game = next(g for g in matches(self.lib.db) if g.id == game_id)
        line = Line.read(GAME)
        record = scored(line, 1, reports(), rules=CLASSIC)
        missing = scored(line, 2, values(), rules=CLASSIC)
        unreviewed = Sample(replace(game, id=1000), "w", Record(line))
        one = Sample(game, "w", record)
        stats = Statistics([one, unreviewed], 5, 80, "")
        self.assertEqual(stats.summary["categories"]["graded"], 3)
        self.assertEqual(stats.summary["complete"], 1)
        current, rows = stats.categories({"mistake", "inaccuracy"})
        self.assertEqual((current["share"], current["graded"]), (66.67, 2))
        self.assertEqual([r.ply for r in rows], [1, 3])
        self.assertEqual([r.row()["grade"]["title"] for r in rows], ["Неточность", "Ошибка"])
        stats = Statistics([Sample(game, "b", missing)], 5, 80, "")
        self.assertEqual(stats.summary["categories"]["excluded"], 3)
        self.assertIsNone(stats.categories(set())[0]["share"])
        self.assertIsNone(stats.categories({"missing"})[0]["share"])
        self.assertEqual([r.ply for r in stats.categories({"missing"})[1]], [2, 4, 6])
        self.assertFalse(stats.categories(set())[1])
        demo = scored(Line.read(DEMO), 3, DEMO_EVALS, rules=CLASSIC)
        self.assertEqual([s.category for s in demo.scores], CATEGORIES)
        side = Statistics([Sample(game, "b", demo)], 5, 80, "")
        self.assertEqual(side.summary["categories"]["graded"], 6)
        self.assertEqual(side.categories({"blunder", "allowed"})[0]["share"], 50)

    def test_union_return_to_example_105_without_losing_filter_or_scroll(self):
        scores = reports()
        for i in range(110):
            text = GAME.replace("Beth", f"Beth{i:03}")
            add_report(self.lib, self.lib.add_game(entry(text)), text, scores)
        self.show("Alex")
        self.click("category_inaccuracy")
        self.click("category_mistake")
        profile = self.lab.filters["profile"]
        self.assertEqual(self.insights.view["current"]["share"], 66.67)
        self.assertEqual(self.lab.detail["total"], 220)
        self.lab.limits(50, 80)
        self.settle()
        self.assertEqual(self.lab.stats["total"]["above"], 0)
        self.assertEqual(self.lab.detail["total"], 220)
        self.click("groupExamples")
        self.assertEqual(self.lab.detail["count"], 110)
        view = self.item("exampleList")
        view.positionViewAtEnd()
        tick(65)
        self.click("moreExamples")
        view.positionViewAtEnd()
        tick(70)
        y = view.property("contentY")
        row = self.lab.detail["rows"][104]
        self.click("source_104")
        self.assertEqual(self.lab.origin["index"], 104)
        self.assertEqual(self.desk.report_id, row["reportId"])
        self.assertEqual(self.desk.position["grade"]["key"], "inaccuracy")
        self.click("reply")
        self.key(Qt.Key_Right)
        self.assertEqual(self.desk.position["shown"], "1... c5")
        self.click("backToOrigin")
        tick(110)
        self.assertEqual(self.insights.view["tab"], "categories")
        self.assertEqual(self.insights.view["selected"], ["inaccuracy", "mistake"])
        self.assertEqual(self.lab.filters["profile"], profile)
        self.assertEqual(view.property("currentIndex"), 104)
        self.assertAlmostEqual(view.property("contentY"), y, delta=1)
        self.assertTrue(view.hasActiveFocus())
        self.click("clearCategories")
        self.assertEqual(self.lab.detail["total"], 330)
        self.assertFalse(self.insights.view["selected"])

    def test_on_demand_motif_filter_opens_the_exact_fork_and_keeps_totals(self):
        for case in (p for p in POSITIONS if p["case"] in {"C02", "C11", "V06"}):
            fen = case["fen"]
            board = chess.Board(fen)
            side = board.turn
            move = board.parse_uci(case["move"])
            san = board.san(move)
            board.push(move)
            number = "1." if side else "1..."
            names = ("Alex", "Bob") if side else ("Bob", "Alex")
            pgn = (f'[White "{names[0]}"]\n[Black "{names[1]}"]\n[SetUp "1"]\n[FEN "{fen}"]\n'
                   f'[Result "1/2-1/2"]\n\n{number} {san} 1/2-1/2\n')
            row = case["report"]
            scores = {0: Evaluation.from_dict(dict(row["before"], fen=fen)),
                      1: Evaluation.from_dict(dict(row["after"], fen=board.fen()))}
            add_report(self.lib, self.lib.add_game(entry(pgn)), pgn, scores)
        self.show("Alex")
        self.click("category_blunder")
        self.assertEqual(self.lab.detail["total"], 2)
        share = self.insights.view["current"]["share"]
        self.assertFalse(self.insights.evidence.values)
        self.item("exampleMotif").activated.emit(2)
        self.until(lambda: not self.insights.view["scanning"])
        tick(75)
        self.assertFalse(self.insights.view["scanError"])
        self.assertEqual(self.lab.detail["total"], 1)
        self.assertEqual(self.insights.view["current"]["share"], share)
        self.click("source_0")
        d = self.desk
        self.assertTrue(d.flipped)
        self.assertEqual(d.position["grade"]["motif"], "fork")
        self.click("reply_0")
        self.assertCountEqual([row["path"] for row in d.position["arrows"]],
                              [[chess.C7, chess.E8], [chess.C7, chess.A8]])
        self.key(Qt.Key_F)
        self.assertEqual(d.position["shown"], "2. Nc7+")
        self.click("backToOrigin")
        self.assertEqual(self.insights.view["motif"], "fork")
        self.insights.filterMotif("material")
        self.assertEqual(self.lab.detail["rows"][0]["move"], "1. Rb8+")
        self.insights.filterMotif("mate")
        self.assertEqual(self.lab.detail["total"], 0)
        self.click("clearCategories")
        self.assertEqual(self.lab.detail["total"], 3)
        self.assertFalse(self.insights.view["motif"])
        self.assertFalse(d.runner.job)

    def test_compact_keyboard_both_alternatives_and_back(self):
        self.window.resize(450, 475)
        d = self.desk
        d.select(10)
        tick(85)
        self.item("quickReply").forceActiveFocus(Qt.TabFocusReason)
        self.key(Qt.Key_Space)
        self.assertTrue(d.position["responding"])
        self.key(Qt.Key_Right)
        self.assertEqual(d.position["shown"], "6. Bxf7+")
        self.item("quickAlternative").forceActiveFocus(Qt.TabFocusReason)
        self.key(Qt.Key_Space)
        self.assertEqual(d.position["fen"], DEMO_EVALS[9].fen)
        self.key(Qt.Key_End)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["fen"], DEMO_EVALS[10].fen)
        self.click("quickGrade")
        self.assertIn("1.7", self.item("gradeReason").property("text"))
        self.key(Qt.Key_Escape)
        self.click("openDetails")
        self.click("showTotals")
        self.click("gradeCount_blunder_b")
        self.assertEqual(self.item("workspace").property("contentY"), 0)
        self.assertEqual(d.position["subset"]["count"], 2)
        self.click("quickClear")
        self.assertFalse(d.position["subset"])

    def test_statistics_keep_first_profile_when_a_different_game_is_analyzed(self):
        add_report(self.lib, self.lib.add_game(entry(GAME)), scores=reports())
        self.show("Alex")
        self.assertEqual(self.lab.filters["profile"], PROFILE.key)
        self.assertEqual(self.lab.stats["categories"]["graded"], 3)
        self.key(Qt.Key_1, Qt.ControlModifier)

        # A newer report from another engine has no positions for this player.
        other = GAME.replace("Alex", "Carol")
        newer = replace(PROFILE, name="Other engine", budget=Budget(10_000))
        add_report(self.lib, self.lib.add_game(entry(other)), other, reports(), newer)
        self.shutdown()
        self.launch()
        lab = self.desk.lab
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.until(lambda: not lab.status["busy"])
        self.assertEqual(lab.filters["profiles"][0]["key"], newer.key)
        self.assertEqual(lab.filters["profile"], PROFILE.key)
        self.assertEqual(lab.stats["categories"]["graded"], 3)

        lab.setFilter("profile", newer.key)
        self.until(lambda: not lab.status["busy"])
        self.assertEqual(lab.stats["categories"]["graded"], 0)
        self.assertEqual(self.desk.library.setting("stats_profile"), newer.key)

    def test_platform_link_reimport_and_unlink(self):
        for site, count in ((CHESS, 2), (LICHESS, 1)):
            data, scores = sample_game(site, 1, count, 4)
            moves = list(parse_pgn(data.pgn).mainline_moves())
            for i, value in scores.items():
                board = chess.Board(value.fen)
                other = next(m for m in board.legal_moves if i == len(moves) or moves[i] != m)
                scores[i] = replace(value, pv=(other.uci(),))
            game_id = self.lib.add_game(data)
            add_report(self.lib, game_id, data.pgn, scores)
            self.assertEqual(self.lib.add_game(data), game_id)
        self.show("chess:rooklight")
        self.click("category_mistake")
        self.assertEqual(self.lab.detail["total"], 2)
        self.assertTrue(self.lab.linkAccounts("chess:rooklight", "lichess:nightfile"))
        self.settle()
        self.assertEqual(self.lab.stats["categories"]["graded"], 8)
        self.assertEqual(self.insights.view["current"]["share"], 37.5)
        self.assertEqual(self.lab.detail["total"], 3)
        self.assertEqual(sorted(r["ply"] for r in self.lab.detail["rows"]), [1, 2, 3])
        self.assertTrue(self.lab.unlinkAccounts())
        self.settle()
        self.assertEqual(self.lab.detail["total"], 2)
        self.assertEqual(self.insights.view["current"]["share"], 50)
