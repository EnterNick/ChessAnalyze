"""Headless Qt Quick smoke tests. All accounts, files and settings are temporary."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import chess.pgn

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QPointF,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtTest import QTest

from chess_analyze.archive import ArchiveError, Cache, Download, endpoint
from chess_analyze.game import Entry
from chess_analyze.runner import detected_engine, restored_engine
from main import application, create_window

ROOT = Path(__file__).resolve().parents[1]
PGN = (ROOT / "examples/fools-mate.pgn").read_text(encoding="utf-8")
ENGINE = os.environ.get("STOCKFISH_PATH") or detected_engine()


def tick(ms):
    # A running event loop lets the Python engine thread work between GUI events.
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def visible_child(item, name):
    if not item.isVisible():
        return None
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = visible_child(child, name)
        if found is not None:
            return found
    return None


class DesktopCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or application()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "Тестовый профиль"
        self.launch()
        self.addCleanup(self.shutdown)

    def launch(self):
        self.desk, self.engine, self.window = create_window(self.directory)
        self.notes = []
        notes = self.notes
        self.desk.notice.connect(lambda text, error: notes.append((text, error)))
        self.window.resize(1390, 860)
        self.window.requestActivate()
        tick(70)

    def shutdown(self):
        self.engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.desk.close()

    def item(self, name):
        child = visible_child(self.window.contentItem(), name)
        self.assertIsNotNone(child, name)
        return child

    def click(self, name, fraction=0.5):
        button = self.item(name)
        point = button.mapToScene(QPointF(button.width() * fraction, button.height() / 2)).toPoint()
        self.assertTrue(button.isEnabled(), name)
        self.assertTrue(0 <= point.y() < self.window.height(), name)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, point)
        tick(40)

    def key(self, key, modifier=Qt.NoModifier):
        QTest.keyClick(self.window, key, modifier)
        tick(30)

    def until(self, condition, timeout=5):
        limit = time.monotonic() + timeout
        while not condition():
            if time.monotonic() >= limit:
                self.fail(f"Timeout. Notifications: {self.notes}")
            tick(15)


class DesktopTests(DesktopCase):
    def test_demo_compare_graph_and_restore(self):
        d = self.desk
        self.assertTrue(d.game["demo"])
        self.assertEqual(len(d.position["arrows"]), 2)
        self.assertEqual(len(d.timeline["graph"]), 14)
        self.assertEqual(sum(d.timeline["graph"][0]["wdl"]), 1000)
        self.click("variation_1")
        self.assertEqual(d.position["branch"], 2)
        self.key(Qt.Key_Right)
        self.assertEqual(d.position["branch"], 3)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["branch"], -1)
        self.click("move_4")
        self.assertEqual(d.position["ply"], 4)
        self.click("compare")
        self.assertTrue(d.position["preview"])
        self.click("graphSeek", 3 / d.game["length"])
        self.assertEqual(d.position["ply"], 3)
        self.assertFalse(d.position["preview"])
        self.click("largest")
        self.assertEqual(d.position["ply"], d.timeline["maximum"])
        self.key(Qt.Key_F)
        self.assertTrue(d.flipped)
        self.key(Qt.Key_End)
        self.assertTrue(d.position["atEnd"])
        expected = d.position
        self.key(Qt.Key_Q, Qt.ControlModifier)
        self.assertFalse(self.window.isVisible())
        self.shutdown()
        self.launch()
        self.assertEqual(self.desk.windowSize, {"width": 1390, "height": 860})
        self.assertEqual(self.desk.position, expected)
        self.assertTrue(self.desk.flipped)

    def test_export_preserves_original_and_adds_evals_and_variations(self):
        desk = self.desk
        annotated = self.directory / "Разбор.pgn"
        original = self.directory / "Исходная игра.pgn"
        desk.exportReport(QUrl.fromLocalFile(str(annotated)))
        desk.exportFile(QUrl.fromLocalFile(str(original)))
        self.assertEqual(original.read_bytes(), (ROOT / "chess_analyze/data/demo.pgn").read_bytes())
        with annotated.open(encoding="utf-8") as file:
            game = chess.pgn.read_game(file)
        self.assertEqual(game.errors, [])
        self.assertIn("Stockfish", game.headers["Annotator"])
        self.assertEqual(len(list(game.mainline())), 13)
        before, played = list(game.mainline())[6:8]
        self.assertEqual(before.variations[0], played)
        self.assertEqual(before.variations[1].san(), desk.position["recommended"].split()[-1])
        values = desk.library.positions(desk.report_id)
        self.assertEqual(played.eval().white().score(), values[8].cp)
        self.assertEqual(played.eval_depth(), values[8].depth)
        self.assertEqual(list(game.mainline())[-2].eval().white().mate(), 1)
        self.assertTrue(desk.importFile(QUrl.fromLocalFile(str(annotated))))
        self.assertEqual(desk.game["length"], 13)

    def test_import_paste_export_and_remove(self):
        d = self.desk
        self.click("paste")
        editor = self.item("pgnEditor")
        editor.setProperty("text", "1. e4 *")
        self.click("pasteSubmit")
        self.assertTrue(d.game["demo"])
        self.assertTrue(self.notes[-1][1])
        editor.setProperty("text", PGN)
        self.click("pasteSubmit")
        self.assertEqual(d.game["length"], 4)
        self.assertEqual(len(d.shelf.games), 1)
        self.key(Qt.Key_End)
        self.assertEqual(d.position["played"], "2... Qh4#")
        self.key(Qt.Key_Home)
        self.click("stepForward")
        self.assertEqual(d.position["ply"], 1)
        output = self.directory / "Копия с пробелами.pgn"
        url = QUrl.fromLocalFile(str(output))
        d.exportFile(url)
        self.assertEqual(output.read_text(encoding="utf-8"), PGN)
        self.assertTrue(d.importFile(url))
        self.assertEqual(len(d.shelf.games), 1)
        self.click("menu")
        self.click("deleteFromMenu")
        self.click("confirmDelete")
        self.assertEqual(len(d.shelf.games), 0)
        self.assertTrue(d.game["demo"])
        self.assertTrue(output.exists())

    def test_search_filter_switch_to_offline_and_small_window(self):
        shelf = self.desk.shelf
        api = Mock()
        shelf.client = api
        latest = "2024/03"
        months = (latest, "2024/02", "2022/01")
        now = int(time.time())
        games = (
            Entry("https://www.chess.com/game/live/1", PGN, "A", "Alice", "0-1", now, "180", "blitz"),
            Entry("https://www.chess.com/game/live/2", PGN, "Alice", "B", "0-1", now - 1, "600", "rapid"),
        )
        api.get.side_effect = [
            Download(Cache(endpoint("alice"), now, now + 60), months=months),
            Download(Cache(endpoint("alice", latest), now, now + 60), games=games),
            ArchiveError("Нет сети."),
            Download(Cache(endpoint("alice", None), now, now + 60),
                     profile={"username": "Alice", "title": "IM", "country": "US", "followers": 17}),
        ]
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.item("nickname").setProperty("text", "Alice")
        self.key(Qt.Key_Return)
        self.until(lambda: not shelf.busy and len(shelf.games) == 2)
        self.assertEqual(shelf.month, latest)
        self.assertEqual(api.get.call_count, 2)
        self.item("sideFilter").activated.emit(2)
        tick(30)
        self.assertEqual(self.item("games").property("count"), 1)
        entry = shelf.games[0]
        self.click("game_" + str(entry["id"]))
        self.assertTrue(self.desk.flipped)
        self.assertEqual(self.desk.game["owner"], "alice")
        self.click("refresh")
        self.until(lambda: not shelf.busy)
        self.assertIn("локальная копия", shelf.error)
        shelf.search("alice")
        self.assertEqual(api.get.call_count, 3)
        self.click("profileOpen")
        self.until(lambda: not shelf.busy)
        self.assertIn("Alice", self.item("profileName").property("text"))
        self.click("closeProfile")
        month = self.directory / "month.pgn"
        self.desk.exportMonth(QUrl.fromLocalFile(str(month)))
        with month.open(encoding="utf-8") as file:
            self.assertTrue(chess.pgn.read_game(file))
            self.assertTrue(chess.pgn.read_game(file))
            self.assertIsNone(chess.pgn.read_game(file))
        self.assertEqual(api.get.call_count, 4)
        self.desk.clearCache()
        self.assertFalse(shelf.state["profile"])
        self.assertEqual(len(shelf.games), 2)
        self.window.resize(450, 475)
        tick(60)
        self.click("libraryToggle")
        self.assertGreaterEqual(self.item("games").height(), 65)
        self.click("sourceTabs", 0.75)
        self.assertTrue(shelf.local)
        self.item("filter").setProperty("text", "Other")
        self.assertEqual(self.item("games").property("count"), 0)
        self.assertEqual(len(shelf.games), 2)

    def test_library_restored_on_a_different_os_uses_the_local_bundle(self):
        with patch("chess_analyze.runner.detected_engine", return_value="native"), \
                patch("chess_analyze.runner.sys.platform", "linux"):
            self.assertEqual(restored_engine(r"C:\Chess\stockfish-windows-x86-64.exe"), "native")
            other = self.directory / "stockfish-macos-universal"
            other.touch()
            self.assertEqual(restored_engine(str(other)), "native")
            self.assertEqual(restored_engine("/custom/other-engine"), "/custom/other-engine")
        with patch("chess_analyze.runner.detected_engine", return_value="win.exe"), \
                patch("chess_analyze.runner.sys.platform", "win32"):
            self.assertEqual(restored_engine("/app/stockfish-linux-x86-64-universal"), "win.exe")

    def test_invalid_engine_does_not_replace_configured_path(self):
        runner = self.desk.runner
        previous = runner.path
        self.click("settingsOpen")
        self.item("enginePath").setProperty("text", str(self.directory / "absent"))
        self.click("verifyEngine")
        self.until(lambda: not runner.job)
        self.assertTrue(self.notes[-1][1])
        self.assertEqual(runner.path, previous)
        self.assertFalse(self.item("applyLimits").isEnabled())
        self.key(Qt.Key_Escape)

    def test_ranked_losses_and_mobile_layout(self):
        self.window.resize(450, 475)
        tick(60)
        self.click("openDetails")
        self.click("lossMenu")
        moves = self.desk.timeline["losses"]
        self.assertEqual(moves, sorted(moves, key=lambda x: -x["value"]))
        self.click("lossSide_1")
        white = [row for row in moves if row["side"] == "w"]
        self.assertEqual(self.item("rankedLosses").property("count"), len(white))
        self.click("rank_0")
        self.assertEqual(self.desk.position["ply"], white[0]["ply"])
        self.assertEqual(self.desk.position["branch"], 0)
        self.assertEqual(self.item("workspace").property("contentY"), 0)
        self.click("openDetails")
        self.click("move_3")
        self.assertEqual(self.desk.position["ply"], 3)
        self.assertEqual(self.item("workspace").property("contentY"), 0)
        self.assertTrue(self.item("board").width() == self.item("board").height())

    def test_autoplay_pauses_on_manual_move(self):
        self.key(Qt.Key_Escape)
        self.key(Qt.Key_Home)
        self.key(Qt.Key_Space)
        self.until(lambda: self.desk.position["ply"] >= 1, timeout=3)
        self.click("move_3")
        self.assertEqual(self.item("play").property("symbol"), "play")
        self.assertEqual(self.desk.position["ply"], 3)

    @unittest.skipUnless(ENGINE, "Set STOCKFISH_PATH for live UCI integration")
    def test_stockfish_stop_resume_cache_and_second_report(self):
        d = self.desk
        runner = d.runner
        self.click("settingsOpen")
        self.item("enginePath").setProperty("text", ENGINE)
        self.click("verifyEngine")
        self.until(lambda: not runner.job, timeout=20)
        self.assertFalse(self.notes[-1][1], self.notes)
        self.item("nodes").setProperty("currentIndex", 2)
        self.click("applyLimits")
        self.assertTrue(d.importText(PGN))
        tick(70)
        def stop_after_first(game_id, report_id, ply, evaluation):
            if ply == 0:
                runner.stop()

        runner.positionReady.connect(stop_after_first)
        self.click("analyse")
        self.until(lambda: runner.job is None, timeout=20)
        runner.positionReady.disconnect(stop_after_first)
        first = d.reports["active"]
        self.assertIsNotNone(first, self.notes)
        self.assertFalse(first["complete"])
        self.assertGreaterEqual(first["saved"], 1)
        original = d.library.positions(first["id"])
        self.click("analyse")
        self.until(lambda: runner.job is None, timeout=30)
        done = d.reports["active"]
        self.assertTrue(done["complete"], self.notes)
        self.assertEqual(first["id"], done["id"])
        self.assertEqual(done["saved"], 5)
        self.assertEqual(original[0], d.library.positions(done["id"])[0])
        d.select(3)
        self.assertEqual(d.position["after"], "#-1")
        d.analyse()
        self.until(lambda: runner.job is None, timeout=12)
        self.assertEqual(d.report_id, first["id"])
        self.assertIn("сохранённый", self.notes[-1][0])
        runner.setLimits(10000, 1, 16)
        game_id = d.game_id
        d.analyse()
        d.openDemo()
        demo = d.position
        self.until(lambda: runner.job is None, timeout=20)
        self.assertEqual(d.position, demo)
        self.assertTrue(d.openGame(game_id, ""))
        d.select(3)
        self.assertEqual(len(d.reports["items"]), 2)
        self.assertNotEqual(d.report_id, first["id"])
        d.chooseReport(1)
        self.assertEqual(d.report_id, first["id"])
        d.library.change(engine=str(self.directory / "missing"))
        self.shutdown()
        self.launch()
        self.assertEqual(self.desk.report_id, first["id"])
        self.assertEqual(self.desk.position["after"], "#-1")
        self.assertFalse(self.desk.runner.state["busy"])
