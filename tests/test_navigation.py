"""Navigation contracts of the 1.5 review, including read-only engine previews."""

import sqlite3
from unittest.mock import patch

from PySide6.QtCore import QPointF, Qt
from test_desktop import DesktopCase, tick
from test_variations import EXAMPLE

from chess_analyze.engine import Evaluation


class NavigationTests(DesktopCase):
    def setUp(self):
        super().setUp()
        d = self.desk
        d.probe.automatic(False)
        d.importText(EXAMPLE)
        d.select(18)
        self.actual = d.position["fen"]
        frame = d._review.frames[17]
        d._review.evals[17] = Evaluation(frame.fen, (300, 400, 300), cp=0,
                                        pv=("g4f3", "g2f3", "b8d7"))
        d.select(18)
        tick(35)

    def test_return_in_one_action_and_resume_after_graph_navigation(self):
        d = self.desk
        d.compare(2)
        self.assertEqual(d.study["count"], 0)
        self.assertEqual(d.position["shown"], "10. gxf3")
        d.savePreview(False)
        saved = d.study["index"]
        self.assertEqual(d.study["count"], 2)
        d.step(-1)
        d.step(-1)
        self.assertEqual(d.study["next"], "9... Bxf3")
        d.step(1)
        self.assertEqual(d.position["shown"], "9... Bxf3")
        d.step(1)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["fen"], self.actual)
        self.assertFalse(d.position["preview"])
        d.select(3)
        d.resumeLine()
        self.assertEqual(d.study["index"], saved)
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)
        d.compare(2)
        d.savePreview(True)
        self.assertEqual(d.study["count"], 3)
        self.assertEqual(d.position["shown"], "10... Nbd7")
        d.select(5)
        d.openSaved(saved)
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)

    def test_live_line_is_temporary_until_saved_or_extended(self):
        d = self.desk
        d.startStudy(True)
        before = d._study.dump()
        d.previewLine("g4f3 g2f3 b8d7", False)
        self.assertEqual(d.position["shown"], "9... Bxf3")
        d.step(1)
        self.assertEqual(d.position["shown"], "10. gxf3")
        self.assertEqual(d._study.dump(), before)
        self.assertEqual(d._study.board().fen(), d.position["fen"])
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)
        self.assertEqual(d.study["count"], 0)
        d.resumeLine()
        self.assertTrue(d.playLine("e8g8", False))
        self.assertEqual(d.study["count"], 3)
        self.assertEqual(d.position["shown"], "10... O-O")
        self.assertEqual(d._study.board().fen(), d.position["fen"])
        d.previewLine("b8d7", True)
        self.assertEqual(d.position["shown"], "10... Nbd7")
        d.savePreview(False)
        self.assertEqual(d.study["count"], 4)
        d.undoEdit()
        self.assertEqual(d.study["count"], 3)
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)

    def test_mark_preview_cancel_undo_and_save_failure(self):
        d = self.desk
        d.compare(2)
        d.bookmark()
        tick(60)
        self.assertTrue(self.item("saveMark").isVisible())
        self.key(Qt.Key_Escape)
        self.assertEqual(d.study["count"], 0)
        self.assertEqual(d.position["branch"], 2)
        d.bookmark()
        tick(50)
        self.click("saveMark")
        self.assertTrue(d.study["marked"])
        self.assertEqual(d.study["count"], 2)
        d.undoEdit()
        self.assertEqual(d.study["count"], 0)
        self.assertEqual(d.position["branch"], 2)
        with patch.object(d.library, "save_study", side_effect=sqlite3.OperationalError("disk full")):
            d.savePreview(False)
            self.assertTrue(d.study["unsaved"])
            self.assertEqual(d.study["count"], 2)
            self.assertFalse(d.openGame(d.game_id, ""))
        self.assertTrue(d.retrySave())
        self.assertFalse(d.study["unsaved"])
        self.assertEqual(len(d.library.study(d.game_id, d._review.history)["moves"]), 2)

    def test_discard_preview_keeps_separate_manual_branch_and_record(self):
        d = self.desk
        d.compare(1)
        d.startStudy(False)
        self.assertEqual(d.study["count"], 0)
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)
        d.startStudy(True)
        self.assertTrue(d.playLine("e8g8 h2h3", False))
        d.step(-1)
        self.assertEqual(d.study["descendants"], 1)
        d.cutLine()
        self.assertEqual(d.study["count"], 0)
        d.undoEdit()
        self.assertEqual(d.study["count"], 2)
        self.assertEqual(d.position["shown"], "9... O-O")
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)

    def test_existing_preview_path_only_updates_notes_and_keeps_playback(self):
        d = self.desk
        d.compare(2)
        d.savePreview(False)
        d.endStudy()
        d.compare(2)
        self.assertIsNotNone(d.study["known"])
        d.bookmark()
        tick(60)
        self.assertFalse(self.window.property("dialogOpen"))
        self.assertTrue(d.study["marked"])
        self.assertEqual(d.study["count"], 2)
        self.assertEqual(d.position["branch"], 2)
        d.arrow(57, 51)
        self.assertEqual(d.study["arrows"], 1)
        self.assertEqual(d.position["arrows"][-1]["path"], [57, 51])
        d.clearArrows()
        self.assertEqual(d.study["arrows"], 0)
        d.undoEdit()
        self.assertEqual(d.study["arrows"], 1)
        self.assertEqual(d.position["branch"], 2)

    def test_engine_change_cannot_redirect_a_saved_view(self):
        d = self.desk
        d.compare(2)
        fen = d.position["fen"]
        d.endStudy()
        d._review.evals.clear()
        d.select(4)
        d.resumeLine()
        self.assertEqual(d.position["fen"], fen)
        self.assertTrue(d.position["temporary"])
        self.assertEqual(d.study["count"], 0)
        d.endStudy()
        self.assertEqual(d.position["fen"], self.actual)

    def test_next_choice_is_kept_for_nested_fork_and_invalid_input_is_atomic(self):
        d = self.desk
        d.compare(1)
        path = d._study.dump()
        self.assertTrue(d.enterMoves("gxf3 Nbd7 Nh9"))
        self.assertEqual(d._study.dump(), path)
        self.assertEqual(d.position["shown"], "9... Bxf3")
        self.assertFalse(d.enterMoves("gxf3 Nbd7"))
        d.step(-1)
        self.assertFalse(d.enterMoves("O-O"))
        d.step(-1)
        tick(65)
        self.assertEqual(d.study["next"], "10... O-O")
        self.assertTrue(self.item("nextChoices").isVisible())
        self.click("stepForward")
        self.assertEqual(d.position["shown"], "10... O-O")
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["fen"], self.actual)
        d.resumeLine()
        self.assertEqual(d.position["shown"], "10... O-O")

    def test_fen_first_move_and_after_last_return_to_exact_anchor(self):
        d = self.desk
        pgn = ('[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/7P/4K3 b - - 0 42"]\n'
               '[Result "1-0"]\n\n42... Kd7 43. h3 1-0\n')
        self.assertTrue(d.importText(pgn))
        start = d.position["fen"]
        d.select(1)
        expected = d.position["fen"]
        d.startStudy(True)
        self.assertEqual(d.position["fen"], start)
        self.assertFalse(d.enterMoves("Kf7 h4"))
        d.endStudy()
        self.assertEqual(d.position["fen"], expected)
        d.select(2)
        final = d.position["fen"]
        d.startStudy(False)
        self.assertFalse(d.enterMoves("Ke6 h4"))
        d.endStudy()
        self.assertEqual(d.position["fen"], final)

    def test_tab_traversal_reveals_focused_move_and_nested_controls(self):
        d = self.desk
        d.compare(2)
        d.savePreview(False)
        self.window.resize(450, 475)
        tick(75)
        workspace = self.item("workspace")
        workspace.forceActiveFocus()
        visited = set()
        for key, modifier in ((Qt.Key_Tab, Qt.NoModifier), (Qt.Key_Backtab, Qt.ShiftModifier)):
            for _ in range(38):
                self.key(key, modifier)
                item = self.window.activeFocusItem()
                if not item or not item.isVisible():
                    continue
                visited.add(item.objectName())
                center = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
                parent = item.parentItem()
                while parent:
                    if parent.clip():
                        point = parent.mapFromScene(center)
                        self.assertTrue(0 <= point.x() <= parent.width() and 0 <= point.y() <= parent.height(),
                                        (item.objectName(), parent.objectName(), point))
                    parent = parent.parentItem()
        self.assertIn("studyRoot", visited)
        self.assertIn("studyBookmark", visited)
        self.assertIn("typeMove", visited)

    def test_arrow_without_drag_and_escape_before_deleting(self):
        d = self.desk
        d.compare(2)
        self.key(Qt.Key_M, Qt.ControlModifier)
        self.click("entryMode", .75)
        notation = self.item("notation")
        notation.setProperty("text", "b8 d9")
        self.key(Qt.Key_Return)
        self.assertTrue(self.window.property("dialogOpen"))
        self.assertEqual(d.study["count"], 0)
        notation.setProperty("text", "b8 d7")
        self.key(Qt.Key_Return)
        self.click("saveMark")
        self.assertEqual(d.study["count"], 2)
        self.assertEqual(d.position["arrows"][-1]["path"], [57, 51])
        self.assertFalse(d.enterMark("b8-d7"))
        self.assertEqual(d.study["arrows"], 0)
        self.assertFalse(d.enterMark("d7"))
        self.assertEqual(d.position["arrows"][-1]["path"], [51, 51])
        self.click("cutLine")
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["shown"], "10. gxf3")
        self.assertEqual(d.study["count"], 2)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["fen"], self.actual)
