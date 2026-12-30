"""On the repeats screen the preview and open game have independent cursors."""

import chess
from PySide6.QtCore import Qt
from test_categories import reports
from test_desktop import DesktopCase, tick, visible_child
from test_insights import add_report
from test_repeats import example
from test_variations import GAME, entry


class RepeatScreenTests(DesktopCase):
    def setUp(self):
        super().setUp()
        self.desk.probe.automatic(False)
        self.lib = self.desk.library
        self.lab = self.desk.lab

    @property
    def view(self):
        return self.lab.insights.view

    @property
    def preview(self):
        return self.desk.repetition.state["position"]

    def show(self, width=1366, height=768):
        self.window.resize(width, height)
        self.lab.suggest("Alex")
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.until(lambda: not self.lab.status["busy"], timeout=12)
        tick(60)
        if width == 450:
            self.item("topic").activated.emit(5)
        else:
            self.click("topic_repeats")
        self.until(lambda: self.view["tab"] == "repeats" and not self.view["scanning"])
        self.assertFalse(self.view["scanError"])
        tick(80)

    def hidden(self, name):
        self.assertIsNone(visible_child(self.window.contentItem(), name), name)

    def test_filter_by_category_and_phase_and_reset_both_empty_states(self):
        for case in ("C41", "C12", "C79"):
            example(self.lib, case)
        self.show()
        self.assertEqual(self.view["repeatTotal"], 3)
        self.click("repeatOnly")
        self.assertEqual(self.view["repeatGames"], 3)
        self.assertEqual(self.lab.detail["total"], 2)
        self.hidden("repeat_unknown")
        self.click("repeatErrors")
        self.click("error_blunder")
        self.click("applyErrors")
        self.assertNotIn("blunder", self.view["errors"])
        self.assertEqual(self.view["repeatTotal"], 2)
        self.assertEqual(self.item("repeatAction").property("text"), "Показать все события")
        self.hidden("repeatBoard")
        self.hidden("exampleList")
        self.click("repeatAction")
        self.assertFalse(self.view["repeatOnly"])
        self.assertEqual(self.view["current"]["games"], 1)
        self.item("repeatPhase").activated.emit(3)
        tick(70)
        self.assertEqual(self.view["phase"], "Эндшпиль")
        self.assertEqual(self.view["repeatTotal"], 0)
        self.assertEqual(self.item("repeatAction").property("text"), "Сбросить")
        self.click("repeatAction")
        self.assertEqual(self.view["repeatTotal"], 3)
        self.assertEqual(self.view["phase"], "")
        self.assertEqual(self.view["key"], "discovery")
        self.assertEqual(self.preview["played"], self.lab.detail["rows"][0]["move"])
        self.click("source_1")
        self.assertEqual(self.preview["played"], self.lab.detail["rows"][1]["move"])
        self.assertEqual(self.item("exampleList").property("currentIndex"), 1)

    def test_related_link_uses_ready_list_with_exact_report_and_filters(self):
        for case in ("C41", "C12", "C79"):
            example(self.lib, case)
        self.show()
        self.click("repeatOnly")
        self.click("source_1")
        self.click("openRepeat")
        tick(80)
        current = self.desk.game_id, self.desk.report_id, self.desk.position["ply"]
        self.click("gradeDetails")
        self.click("relatedMoves")
        tick(120)
        self.assertEqual(self.view["key"], "discovery")
        self.assertTrue(self.view["repeatOnly"])
        self.assertEqual(self.item("exampleList").property("currentIndex"), 1)
        self.assertTrue(self.item("exampleList").hasActiveFocus())
        self.assertEqual(current, (self.desk.game_id, self.desk.report_id, self.desk.position["ply"]))

    def test_c41_reply_c79_recommendation_and_open_played_move(self):
        example(self.lib, "C41")
        selected = example(self.lib, "C79")
        d = self.desk
        d.select(10)
        d.startStudy(True)
        self.assertTrue(d.playLine("b8c6", False))
        original = (d.game_id, d.report_id, d.flipped, d.position["fen"], d._study.dump())
        self.show()
        self.assertTrue(self.item("repeatBoard").property("readOnly"))
        self.assertEqual(self.preview["played"], "5. Ba3")
        self.click("preview_reply")
        self.click("previewNext")
        self.assertEqual(self.preview["shown"], "5... Qf6")
        self.assertEqual(self.preview["arrows"], [{"path": [chess.F8, chess.A3], "kind": "threat"}])
        self.key(Qt.Key_Right)
        self.assertEqual(self.preview["shown"], "6. Bg2")
        self.assertFalse(self.preview["arrows"])
        self.click("preview_best")
        self.click("previewNext")
        self.assertEqual(self.preview["shown"], "5. Bg2")
        self.key(Qt.Key_Escape)
        self.assertEqual(self.preview["shown"], "5. Ba3")
        self.click("previewFlip")
        self.click("repeat_unknown")
        self.assertEqual(self.preview["played"], "14. Be3")
        self.assertFalse(self.preview["grade"]["motif"])
        self.click("preview_reply")
        self.click("previewNext")
        self.assertEqual(self.preview["shown"], "14... Nc7")
        self.click("preview_game")
        self.assertFalse(self.preview["preview"])
        self.click("preview_best")
        self.click("previewNext")
        self.assertEqual(self.preview["arrows"], [{"path": [chess.E5, chess.F6], "kind": "engine"}])
        self.key(Qt.Key_Right)
        self.assertEqual(self.preview["shown"], "14... Ne8")
        self.assertFalse(self.preview["arrows"])
        self.assertEqual((d.game_id, d.report_id, d.flipped, d.position["fen"], d._study.dump()), original)
        self.assertTrue(d.study["active"])
        self.assertFalse(d.runner.job)
        self.click("openRepeat")
        self.assertEqual(d.game_id, selected)
        self.assertEqual(d.position["shown"], "14. Be3")
        self.assertFalse(d.position["preview"])
        self.click("backToOrigin")
        tick(90)
        self.assertEqual(self.view["key"], "unknown")
        self.assertEqual(self.item("exampleList").property("currentIndex"), 0)
        self.assertEqual(self.preview["played"], "14. Be3")

    def test_medium_opens_from_list_without_permanent_preview(self):
        selected = example(self.lib, "C41")
        self.show(1024, 680)
        self.hidden("repeatBoard")
        self.hidden("openRepeat")
        self.item("repeatTable")
        self.click("source_0")
        self.assertEqual(self.desk.game_id, selected)
        self.assertEqual(self.desk.position["shown"], "5. Ba3")
        self.key(Qt.Key_Left, Qt.AltModifier)
        tick(75)
        self.assertTrue(self.item("exampleList").hasActiveFocus())
        self.hidden("repeatBoard")

    def test_compact_summary_list_review_and_back(self):
        selected = example(self.lib, "C79")
        self.show(450, 475)
        self.hidden("repeatBoard")
        self.hidden("exampleList")
        self.click("repeat_unknown")
        self.click("swapExamples")
        self.hidden("repeatTable")
        self.assertEqual(self.item("swapExamples").property("text"), "К сводке")
        self.click("source_0")
        self.assertEqual(self.desk.game_id, selected)
        self.assertEqual(self.desk.position["shown"], "14. Be3")
        self.key(Qt.Key_Left, Qt.AltModifier)
        tick(70)
        self.click("swapExamples")
        self.item("repeatTable")
        self.hidden("exampleList")
        self.assertEqual(self.view["key"], "unknown")

    def test_keyboard_to_105_on_flipped_board_and_restore_scroll_and_focus(self):
        scores = reports()
        for i in range(110):
            text = GAME.replace("Beth", f"Beth-{i:03}")
            add_report(self.lib, self.lib.add_game(entry(text)), text, scores)
        self.show()
        self.item("repeatPhase").activated.emit(1)
        tick(60)
        self.click("groupExamples")
        self.assertEqual((self.view["repeatTotal"], self.view["count"]), (220, 110))
        profile = self.lab.filters["profile"]
        self.item("repeatTable").forceActiveFocus(Qt.TabFocusReason)
        self.key(Qt.Key_Return)
        view = self.item("exampleList")
        self.assertTrue(view.hasActiveFocus())
        self.assertEqual(view.property("count"), 100)
        self.assertEqual(view.property("currentIndex"), 0)
        for _ in range(104):
            self.key(Qt.Key_Down)
        tick(70)
        self.assertEqual(view.property("count"), 110)
        self.assertEqual(view.property("currentIndex"), 104)
        y = view.property("contentY")
        self.assertGreater(y, 0)
        row = self.lab.detail["rows"][104]
        self.key(Qt.Key_Return)
        self.assertEqual(self.lab.origin["index"], 104)
        self.assertEqual(self.desk.game_id, row["id"])
        self.assertEqual(self.desk.report_id, row["reportId"])
        self.assertEqual(self.desk.position["ply"], row["ply"])
        self.key(Qt.Key_F)
        self.assertTrue(self.desk.flipped)
        self.key(Qt.Key_Down, Qt.AltModifier)
        self.assertEqual(self.lab.origin["index"], 105)
        self.key(Qt.Key_Up, Qt.AltModifier)
        self.assertEqual(self.lab.origin["index"], 104)
        self.assertEqual(self.desk.game_id, row["id"])
        self.key(Qt.Key_Left, Qt.AltModifier)
        tick(100)
        self.assertEqual((self.view["tab"], self.view["key"]), ("repeats", "unknown"))
        self.assertEqual(self.lab.filters["profile"], profile)
        self.assertEqual(self.view["phase"], "Дебют")
        self.assertTrue(self.view["grouped"])
        self.assertEqual(view.property("currentIndex"), 104)
        self.assertAlmostEqual(view.property("contentY"), y, delta=1)
        self.assertTrue(view.hasActiveFocus())
