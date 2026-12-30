"""End-to-end interactions in Qt, including queue and UCI cancellation."""

import sqlite3
import time
from dataclasses import replace
from io import StringIO
from unittest import skipUnless
from unittest.mock import Mock, patch

import chess
import chess.pgn
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt, QUrl
from PySide6.QtTest import QTest
from test_desktop import ENGINE, PGN, DesktopCase, tick
from test_variations import EXAMPLE, GAME, entry, values

from chess_analyze.archive import Cache, Download, endpoint
from chess_analyze.engine import Budget, Profile
from chess_analyze.records import Line
from chess_analyze.study import route_key
from main import create_window, open_error

PROMOTION = """[SetUp "1"]
[FEN "8/P7/8/8/8/8/6k1/4K3 w - - 0 1"]
[Result "1-0"]

1. a8=Q+ 1-0
"""


class ReleaseTests(DesktopCase):
    def loc(self, square):
        board = self.item("board")
        x = (ord(square[0]) - ord("a") + 0.5) / 8
        y = (8.5 - int(square[1])) / 8
        if self.desk.flipped:
            x, y = 1 - x, 1 - y
        return board.mapToScene(QPointF(board.width() * x, board.height() * y)).toPoint()

    def move(self, origin, end, drag=False, button=Qt.LeftButton):
        start, dest = self.loc(origin), self.loc(end)
        if drag:
            QTest.mousePress(self.window, button, Qt.NoModifier, start)
            QTest.mouseMove(self.window, dest)
            tick(20)
            QTest.mouseRelease(self.window, button, Qt.NoModifier, dest)
        else:
            QTest.mouseClick(self.window, button, Qt.NoModifier, start)
            tick(25)
            QTest.mouseClick(self.window, button, Qt.NoModifier, dest)
        tick(60)

    def restart(self):
        self.shutdown()
        self.launch()

    def index(self):
        self.desk.lab.activate(True)
        self.until(lambda: not self.desk.lab.status["busy"])

    def test_mouse_drag_shared_root_escape_persist_delete_and_export(self):
        d = self.desk
        d.probe.automatic(False)
        d.runner.path = ""
        self.assertTrue(d.importText(EXAMPLE))
        d.select(18)
        tick(50)
        self.click("studyBefore")
        self.assertEqual(d.study["index"], 17)
        self.assertIn(chess.F3, d.legal(chess.G4))
        self.move("g4", "f3")
        self.assertEqual(d.position["shown"], "9... Bxf3")
        self.key(Qt.Key_F)
        self.move("g2", "f3", True)
        self.assertEqual(d.position["shown"], "10. gxf3")
        self.click("studyBookmark")
        self.move("b8", "d7", True, Qt.RightButton)
        capture = d.study["index"]
        self.assertTrue(d.study["marked"])
        self.assertEqual(d.study["arrows"], 1)
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(d.position["shown"], "9... Bxf3")
        self.key(Qt.Key_Left)
        self.move("e8", "g8")
        castle = d.study["index"]
        self.assertEqual(d.position["shown"], "9... O-O")
        self.assertEqual(d.study["count"], 3)
        self.restart()
        d = self.desk
        self.assertEqual(d.study["index"], castle)
        self.assertTrue(d.flipped)
        d.visit(capture)
        self.assertEqual(d.study["arrows"], 1)
        self.assertTrue(d.study["marked"])
        out = self.directory / "my lines.pgn"
        raw = self.directory / "raw.pgn"
        d.exportStudy(QUrl.fromLocalFile(str(out)), False)
        d.exportFile(QUrl.fromLocalFile(str(raw)))
        self.assertEqual(raw.read_bytes().decode(), EXAMPLE)
        parsed = chess.pgn.read_game(StringIO(out.read_text(encoding="utf-8")))
        self.assertEqual(len(list(parsed.mainline())[16].variations), 3)
        d.visit(castle)
        self.click("cutLine")
        self.click("cutLine")
        self.assertEqual(d.study["count"], 2)
        self.assertEqual(d.study["index"], 17)
        self.key(Qt.Key_Escape)
        self.assertFalse(d.position["study"])
        self.assertEqual(d.position["shown"], "9... Nbd7")
        self.item("myLines").activated.emit(0)
        self.assertEqual(d.study["index"], capture)

    def test_promotion_choice_and_illegal_drag(self):
        d = self.desk
        d.probe.automatic(False)
        self.assertTrue(d.importText(PROMOTION))
        tick(70)
        initial = d.position["fen"]
        self.move("a7", "a6", True)
        self.assertEqual(d.position["fen"], initial)
        self.move("a7", "a8", True)
        self.click("promote_n")
        self.assertEqual(d.position["shown"], "1. a8=N")
        self.assertEqual(chess.Board(d.position["fen"]).piece_type_at(chess.A8), chess.KNIGHT)
        self.key(Qt.Key_Escape)
        self.assertEqual(d.position["fen"], initial)

    def test_import_confirm_cancel_and_no_duplicates(self):
        d = self.desk
        source = self.directory / "Архив с дублями.pgn"
        source.write_text(GAME + "\n" + GAME + "\n1. e4 *\n\n" + EXAMPLE, encoding="utf-8")
        url = QUrl.fromLocalFile(str(source))
        self.assertTrue(d.importFile(url))
        self.until(lambda: not d.importer.busy)
        self.assertEqual(len(d.library.list_games()), 0)
        self.assertEqual(d.importer.state["fresh"], 2)
        self.assertEqual(d.importer.state["duplicates"], 1)
        self.assertEqual(d.importer.state["skipped"], 1)
        self.key(Qt.Key_Escape)
        self.assertEqual(len(d.library.list_games()), 0)
        self.assertTrue(d.importFile(url))
        self.until(lambda: not d.importer.busy)
        tick(70)
        self.click("importCommit")
        self.assertEqual(len(d.library.list_games()), 2)
        self.assertTrue(d.importFile(url))
        self.until(lambda: not d.importer.busy)
        self.assertEqual(d.importer.state["fresh"], 0)
        self.assertEqual(d.importer.state["duplicates"], 3)

    def test_range_dialog_does_not_import_an_unrequested_month(self):
        d = self.desk
        api = Mock()
        d.shelf.client = api
        latest, earlier = "2024/03", "2024/01"
        game = replace(entry(GAME), source="https://www.chess.com/game/live/1")
        api.get.side_effect = [
            Download(Cache(endpoint("alex")), months=(latest, earlier)),
            Download(Cache(endpoint("alex", earlier)), games=(game,)),
        ]
        self.click("page_1")
        self.click("addMonths")
        self.item("rangePlayer").setProperty("text", "Alex")
        self.click("rangeSearch")
        self.until(lambda: not d.shelf.busy)
        self.assertEqual(api.get.call_count, 1)
        self.assertEqual(d.shelf.state["rangeMonths"], [latest, earlier])
        submit = self.item("rangeSubmit")
        self.assertLessEqual(submit.mapToScene(QPointF(submit.width(), 0)).x(), self.window.width() / 2 + 265)
        self.assertEqual(d.shelf.name, "")
        for name in ("rangeFirst", "rangeLast"):
            self.item(name).setProperty("currentIndex", 1)
        self.click("rangeSubmit")
        self.until(lambda: not d.shelf.busy)
        self.assertEqual(api.get.call_args.args[0], endpoint("alex", earlier))
        self.assertEqual(d.shelf.state["range"]["fresh"], 1)
        self.assertEqual(d.library.list_games(), [])
        self.key(Qt.Key_Escape)
        self.assertEqual(d.library.list_games(), [])
        self.assertEqual(d.shelf.name, "")
        self.assertEqual(d.shelf.state["rangePlayer"], "")
        self.assertEqual(d.lab.filters["player"], "")

    def test_range_preview_cached_then_forced_sync(self):
        d = self.desk
        shelf = d.shelf
        api = Mock()
        shelf.client = api
        latest, earlier = "2024/03", "2024/01"
        game = replace(entry(GAME), source="https://www.chess.com/game/live/1")
        other = replace(entry(GAME.replace("Beth", "Cris")), source="https://www.chess.com/game/live/2")
        now = int(time.time())
        def cached(month):
            return Cache(endpoint("alex", month), now, now + 600)
        api.get.side_effect = [
            Download(cached(""), months=(latest, earlier)),
            Download(cached(latest), games=(game,)),
            Download(cached(earlier), games=(other,), skipped=1),
            Download(cached(latest)), Download(cached(earlier)),
        ]
        shelf.search("Alex")
        self.until(lambda: not shelf.busy)
        shelf.requestRange(earlier, latest, False)
        self.until(lambda: not shelf.busy)
        data = shelf.state["range"]
        self.assertEqual((data["fresh"], data["duplicates"], data["skipped"]), (1, 1, 1))
        self.assertEqual(len(d.library.list_games()), 1)
        shelf.commitRange()
        self.assertEqual(len(d.library.list_games()), 2)
        shelf.requestRange(latest, earlier, False)
        self.assertEqual(shelf.state["range"]["duplicates"], 2)
        self.assertEqual(api.get.call_count, 3)
        shelf.discardRange()
        shelf.requestRange(latest, earlier, True)
        self.until(lambda: not shelf.busy)
        self.assertEqual(api.get.call_count, 5)
        self.assertEqual(shelf.state["range"]["duplicates"], 2)
        shelf.commitRange()
        self.assertEqual(len(d.library.list_games()), 2)

    def test_library_selection_filters_player_and_unknown_pgn_side(self):
        d = self.desk
        unknown = d.library.add_game(entry('[White "?"]\n[Black "?"]\n[Result "1-0"]\n\n1. d4 d5 1-0'))
        d.library.add_game(entry(GAME))
        d.library.add_game(entry(GAME.replace("Beth", "Cris").replace(".03.", ".02.")))
        self.click("page_1")
        self.until(lambda: not d.lab.status["busy"])
        lab = d.lab
        self.assertEqual(lab.status["personal"], 2)
        self.assertEqual(lab.status["matches"], 3)
        self.item("chooseSide_2").activated.emit(2)
        self.assertEqual(lab.status["personal"], 3)
        lab.setFilter("side", "b")
        self.assertEqual(lab.games[0]["id"], unknown)
        self.assertTrue(lab.openAt(unknown, 1, 0))
        self.assertEqual(d.game["side"], "b")
        self.assertTrue(d.flipped)
        self.click("page_1")
        lab.reset()
        for key, value in [("side", "w"), ("opponent", "BE"), ("first", "2024/03"),
                           ("last", "2024/03"), ("result", "loss"), ("control", "t:60+2")]:
            lab.setFilter(key, value)
        self.assertEqual(lab.status["matches"], 1)
        self.assertEqual(lab.games[0]["opponent"], "Beth")
        lab.reset()
        tick(60)
        self.click("catalogCheck_0")
        self.assertEqual(lab.plan()["count"], 1)
        self.click("batchPlan")
        self.assertTrue(self.item("queueLimit").isVisible())
        self.key(Qt.Key_Escape)
        self.click("selectAll")
        self.assertEqual(lab.status["selected"], 3)
        self.restart()
        self.index()
        self.assertEqual(self.desk.lab.status["personal"], 3)

    def test_stats_selected_version_drill_down_and_no_study_data(self):
        d = self.desk
        d.probe.automatic(False)
        d.importText(GAME)
        game_id = d.game_id
        d.playLine("d2d4 d7d5", False)
        history = Line.read(GAME).history
        library = d.library
        first = Profile("Fixture", "a", (), Budget())
        second = replace(first, budget=Budget(300_000))
        for profile in (first, second):
            report = library.begin_report(game_id, history, profile, 7)
            for i, ev in values().items():
                library.save_position(report, i, ev if profile == first else replace(ev, wdl=(0, 1000, 0)))
            library.finish_report(report)
        partial = replace(first, name="Partial")
        library.begin_report(game_id, history, partial, 7)
        self.click("page_2")
        self.until(lambda: not d.lab.status["busy"])
        lab = d.lab
        self.assertEqual(len(lab.filters["profiles"]), 2)
        self.assertEqual(lab.stats["total"]["above"], 0)
        lab.setFilter("profile", first.key)
        self.until(lambda: not lab.status["busy"])
        self.assertEqual(lab.stats["total"]["above"], 1)
        self.assertEqual(lab.stats["total"]["n"], 3)
        self.assertEqual(len(lab.explorer.state["rows"]), 1)
        self.assertEqual(lab.explorer.state["rows"][0]["san"], "e4")
        tick(60)
        self.click("stat_all/above")
        self.assertEqual(lab.detail["total"], 1)
        self.click("source_0")
        self.assertEqual(d.position["shown"], "2. Nf3")
        self.assertEqual(d.reports["active"]["key"], first.key)
        self.assertEqual(self.window.property("page"), 0)

    def test_book_order_and_open_original_analysis(self):
        d = self.desk
        d.probe.automatic(False)
        library = d.library
        first = library.add_game(entry('[White "Alex"]\n[Black "Beth"]\n\n1. Nf3 Nf6 2. g3 g6 3. Bg2 1-0'))
        second = library.add_game(entry('[White "Alex"]\n[Black "Cris"]\n\n1. g3 g6 2. Nf3 Nf6 3. d4 0-1'))
        self.click("page_3")
        self.until(lambda: not d.lab.status["busy"])
        explorer = d.lab.explorer
        for uci in ["g1f3", "g8f6", "g2g3", "g7g6"]:
            self.click("bookMove_" + uci)
        self.assertEqual(explorer.state["visits"], 2)
        self.click("bookSource_d2d4")
        self.assertEqual(d.lab.detail["rows"][0]["id"], second)
        self.click("closeSources")
        self.click("bookStudy")
        self.assertEqual(d.game_id, first)
        self.assertTrue(d.position["study"])
        self.assertEqual(d.position["shown"], "2... g6")
        self.assertEqual(route_key(d._study.board()), route_key(explorer.board))
        self.assertTrue(d.playLine("f1g2", False))
        d.explore()
        self.assertEqual(explorer.state["visits"], 1)
        explorer.reset()
        self.assertEqual(explorer.state["visits"], 2)
        self.assertEqual(explorer.position["fen"], chess.STARTING_FEN)

    @skipUnless(ENGINE, "Set STOCKFISH_PATH to check live MultiPV")
    def test_multipv_outside_three_forced_choice_stale_response_and_cache(self):
        d = self.desk
        d.runner.path = ENGINE
        self.assertTrue(d.importText(PGN))
        d.probe.limit(10_000)
        d.startStudy(False)
        self.until(lambda: not d.probe.busy, 20)
        options = d.probe.state["lines"]
        top = {line["uci"] for line in options if line["rank"]}
        self.assertEqual(len(top), 3, d.probe.error)
        self.assertIn("f2f3", {line["uci"] for line in options if line["played"]})
        own = next(move.uci() for move in chess.Board().legal_moves if move.uci() not in top | {"f2f3"})
        self.assertTrue(d.playLine(own, False))
        self.until(lambda: not d.probe.busy, 20)
        before = d.probe.state["previous"]
        manual = next(row for row in before if row["chosen"])
        self.assertEqual(manual["uci"], own)
        self.assertEqual(manual["rank"], 0)
        self.assertIn("f2f3", {row["uci"] for row in before if row["played"]})
        self.assertEqual(d.reports["items"], [])
        self.assertEqual(len(d.probe.state["lines"]), 3)
        score = d.probe.state["score"]
        d.flip()
        self.assertEqual(d.probe.state["score"], score)
        d.step(-1)
        d.step(1)
        self.assertTrue(d.probe.state["cached"])
        old_serial = d.probe._serial
        d.visit(0)
        current = d.probe.state
        d.probe._receive(old_serial, None, "stale", [])
        d.probe._finish(old_serial, "stale")
        self.assertEqual(d.probe.state, current)
        d.probe.limit(3_000_000)
        tick(270)
        d.endStudy()
        d.select(4)
        tick(300)
        self.assertEqual(d.position["shown"], "2... Qh4#")
        self.assertEqual(d.probe.state["lines"], [])
        self.assertFalse(d.runner.priority.is_set())

    @skipUnless(ENGINE, "Set STOCKFISH_PATH to check the persistent analysis queue")
    def test_queue_partial_restart_failure_retry_and_skip(self):
        d = self.desk
        d.runner.path = ENGINE
        d.runner.setLimits(30_000, 1, 16)
        gid = d.library.add_game(entry(GAME))
        invalid = d.library.add_game(replace(entry(EXAMPLE), pgn="1. e4 *", source="broken"))
        last = d.library.add_game(entry(PGN))
        self.index()
        def pause(game, report, ply, ev):
            if game == gid and ply == 0:
                d.queue.pause()
        d.runner.positionReady.connect(pause)
        d.queue.enqueue([gid, invalid, last])
        self.until(lambda: d.queue.paused and not d.runner.job, 30)
        self.assertEqual(d.queue.state["remaining"], 3)
        first = d.queue.state["items"][0]
        self.assertGreaterEqual(first["saved"], 1)
        self.assertLess(first["saved"], first["total"])
        self.restart()
        d = self.desk
        self.assertTrue(d.queue.paused)
        self.assertEqual(d.queue.state["items"][0]["saved"], first["saved"])
        d.queue.resume()
        self.until(lambda: d.queue.paused, 60)
        self.assertEqual((d.queue.state["done"], d.queue.state["failed"]), (2, 1))
        self.assertEqual(d.queue.state["items"][0]["gameId"], invalid)
        self.assertEqual(d.queue.state["items"][1]["total"], 7)
        with d.library.db:
            d.library.db.execute("UPDATE games SET pgn=? WHERE id=?", (EXAMPLE, invalid))
        launched = []
        d.runner.reportStarted.connect(lambda game, report: launched.append(game))
        d.queue.retry()
        self.until(lambda: d.queue.paused, 60)
        self.assertEqual(launched, [invalid])
        self.assertEqual(d.queue.state["done"], 3)
        d.lab.setFilter("player", "")
        self.index()
        self.assertEqual(d.lab.plan()["ready"], 3)
        self.assertEqual(d.lab.plan()["count"], 0)
        d.runner.setLimits(100_000, 1, 16)
        self.assertEqual(d.lab.plan()["count"], 3)
        d.queue.clearDone()
        self.assertEqual(d.queue.state["items"], [])
        self.assertEqual(len(d.library.list_games()), 3)

    def test_keyboard_input_transaction_and_saved_position_after_relaunch(self):
        d = self.desk
        d.probe.automatic(False)
        d.select(0)
        self.key(Qt.Key_M, Qt.ControlModifier)
        field = self.item("notation")
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.assertEqual(self.window.property("page"), 0)
        field.setProperty("text", "1. d4 e5 2. Qg8")
        self.click("submitMoves")
        self.assertFalse(d.position["study"])
        self.assertEqual(d.study["count"], 0)
        field.setProperty("text", "1. d4 e7e5 2. dxe5")
        self.key(Qt.Key_Return)
        self.assertEqual(d.position["shown"], "2. dxe5")
        self.assertEqual(d.study["count"], 3)
        self.key(Qt.Key_B, Qt.ControlModifier)
        self.restart()
        self.assertTrue(self.desk.study["marked"])
        self.assertEqual(self.desk.position["shown"], "2. dxe5")

    @skipUnless(ENGINE, "Set STOCKFISH_PATH to check targeted searches")
    def test_deep_checks_and_previous_budget_do_not_update_report(self):
        d = self.desk
        d.runner.path = ENGINE
        d.probe.automatic(False)
        primary = d.library.positions(d.report_id)
        d.checkLosses("", 10_000)
        self.until(lambda: not d.probe.busy, 25)
        self.assertEqual(d.probe.state["completed"], 3, d.probe.error)
        leading = d.timeline["maximum"]
        score = d.probe.state["checked"][str(leading)]
        d.select(leading)
        d.startStudy(True)
        self.assertEqual(d.probe.state["score"], score)
        d.probe.limit(30_000)
        self.until(lambda: not d.probe.busy, 25)
        self.assertEqual(len(d.probe.state["profiles"]), 2)
        d.probe.recall(1)
        self.assertTrue(d.probe.cached)
        self.assertEqual(d.probe.state["score"], score)
        self.assertEqual(d.probe.state["nodes"], 10_000)
        self.assertEqual(d.library.positions(d.report_id), primary)
        self.assertEqual(len(d.reports["items"]), 1)

    def test_stale_background_filter_and_reopen(self):
        d = self.desk
        d.library.add_game(entry(GAME))
        d.library.add_game(entry(GAME.replace('White "Alex"', 'White "Beth"').replace('Black "Beth"', 'Black "Alex"')))
        d.lab.suggest("Alex")
        self.index()
        with patch("chess_analyze.lab.BACKGROUND_PLIES", 1):
            d.lab.setFilter("side", "w")
            self.assertTrue(d.lab.status["aggregating"])
            d.lab.setFilter("side", "b")
            self.until(lambda: not d.lab.status["busy"])
            self.assertEqual(d.lab.status["matches"], 1)
            self.assertEqual(d.lab.explorer.state["own"], 0)
            d.lab.reset()
            self.assertTrue(d.lab.status["busy"])
            self.restart()
            tick(250)
            self.index()
            self.assertEqual(self.desk.lab.status["matches"], 2)

    def test_rebuild_corrupted_index_from_pgn(self):
        d = self.desk
        gid = d.library.add_game(entry(GAME))
        self.index()
        with d.library.db:
            d.library.db.execute("UPDATE game_index SET data=X'FF00' WHERE game_id=?", (gid,))
        d.lab.refresh()
        self.until(lambda: not d.lab.status["busy"])
        self.assertEqual(d.lab.status["invalid"], 0)
        self.assertEqual(d.lab.games[0]["plies"], 6)
        row = d.library.db.execute("SELECT data FROM game_index WHERE game_id=?", (gid,)).fetchone()
        self.assertGreater(len(row[0]), 2)

    def test_newer_library_remains_untouched_and_has_a_visible_diagnostic(self):
        other = self.directory / "Новая версия"
        other.mkdir()
        path = other / "library.sqlite3"
        db = sqlite3.connect(path)
        db.execute("PRAGMA user_version=9999")
        db.close()
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "более новой версии") as error:
            create_window(other)
        engine = open_error(other, error.exception)
        try:
            tick(70)
            window = engine.rootObjects()[0]
            self.assertTrue(window.isVisible())
            self.assertIn("более новой версии", window.property("diagnostic"))
            self.assertEqual(window.property("location"), str(path))
        finally:
            engine.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(other.iterdir()), [path])

    def test_backup_from_settings_and_small_layout(self):
        d = self.desk
        d.importText(GAME)
        self.click("settingsOpen")
        self.click("backup")
        self.assertTrue(list(self.directory.glob("library.backup-*.sqlite3")))
        self.key(Qt.Key_Escape)
        self.window.resize(450, 475)
        tick(75)
        for i, key in enumerate([Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4]):
            self.key(key, Qt.ControlModifier)
            self.assertEqual(self.window.property("page"), i)
        self.until(lambda: not d.lab.status["busy"])
        self.assertLess(self.item("bookBoard").width(), self.window.width())

    @skipUnless(ENGINE, "Set STOCKFISH_PATH to check restricted positions")
    def test_multipv_uses_only_legal_options(self):
        d = self.desk
        d.runner.path = ENGINE
        d.probe.limit(10_000)
        for fen, count in (("k7/8/K7/8/8/8/8/R7 b - - 0 1", 1), ("k7/8/8/8/8/8/8/RK6 b - - 0 1", 2)):
            text = f'[SetUp "1"]\n[FEN "{fen}"]\n[Result "1-0"]\n\n1... Kb8 1-0'
            self.assertTrue(d.importText(text))
            d.startStudy(False)
            self.until(lambda: not d.probe.busy, 20)
            lines = d.probe.state["lines"]
            self.assertEqual(len(lines), count, d.probe.error)
            self.assertEqual({line["uci"] for line in lines}, {m.uci() for m in chess.Board(fen).legal_moves})

    def test_no_engine_when_position_is_terminal(self):
        d = self.desk
        d.probe.automatic(False)
        d.importText(PGN)
        d.select(4)
        d.startStudy(False)
        self.assertEqual(d.probe.state["score"], "0–1")
        self.assertEqual(d.probe.state["lines"], [])
        self.assertEqual(d.legal(chess.E1), [])
        self.assertFalse(d.playLine("e1e2", False))
