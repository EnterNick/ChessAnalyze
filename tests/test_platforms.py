"""Qt acceptance tests for two platforms, with deterministic local responses."""

from threading import Event
from unittest.mock import Mock

from PySide6.QtCore import Qt, QUrl
from test_desktop import DesktopCase, tick
from test_insights import add_report
from test_lichess import MONTH, PUBLIC, exported, local
from test_variations import GAME

from chess_analyze.accounts import CHESS, LICHESS, MY_GAMES
from chess_analyze.archive import ArchiveError, Cache, Download
from chess_analyze.engine import Evaluation
from chess_analyze.game import parse_pgn
from chess_analyze.lichess import parse_entry
from chess_analyze.review import Review


def sample_game(site, number, above, size):
    """Numbers from the 1.6 design. Only immutable PGN, no live engine."""
    game = parse_pgn(PUBLIC["pgn"])
    nodes = list(game.mainline())
    nodes[2 * size - 1].variations.clear()
    del game.headers["GameId"]
    if site == CHESS:
        game.headers.update(Site="Chess.com", Link=f"https://www.chess.com/game/live/{number}",
                            White="RookLight", Black=f"Guest{number}")
    else:
        game.headers.update(Site=f"https://lichess.org/Test{number:04d}", White=f"Friend{number}",
                            Black="NightFile")
    text = str(game)
    scores = {}
    for ply, frame in enumerate(Review(parse_pgn(text)).frames):
        own = ply % 2 == (1 if site == CHESS else 0)
        wins = 500
        if ply and own and (ply + 1) // 2 <= above:
            wins += -100 if site == CHESS else 100
        scores[ply] = Evaluation(frame.fen, (wins, 0, 1000 - wins), cp=wins - 500, pv=("other",))
    return local(text), scores


class PlatformDesktopTests(DesktopCase):
    def setUp(self):
        super().setUp()
        self.api = Mock()
        self.s = self.desk.shelf
        self.s.lichess = self.api
        self.lib = self.desk.library
        self.lab = self.desk.lab
        self.desk.probe.automatic(False)

    def settle(self):
        self.until(lambda: not self.s.busy and not self.lab.status["busy"], timeout=10)
        tick(60)

    def test_preview_opens_only_the_clicked_game_and_keeps_offline_access(self):
        first, second = parse_entry(exported()), parse_entry(exported("NewID002", "Beth", "Alex"))
        self.api.get.return_value = Download(Cache(), games=(first, second))
        self.click("site_lichess")
        self.item("nickname").setProperty("text", "Alex")
        self.click("search")
        self.settle()
        self.assertEqual(self.lib.list_games(), [])
        self.assertEqual(len(self.s.games), 2)
        self.item("sideFilter").activated.emit(2)
        self.assertEqual(self.item("games").property("count"), 1)
        self.click("game_-2")
        self.assertEqual(self.desk.game["side"], "b")
        self.assertTrue(self.desk.flipped)
        self.assertEqual(self.desk.game["site"], "Lichess")
        self.assertEqual(self.lib.months("alex", LICHESS), [MONTH])
        self.assertEqual(len(self.lib.list_games()), 1)
        self.assertEqual(self.lib.checked("alex", MONTH), 0)
        self.s.selectMonth(MONTH)
        output = self.directory / "month.pgn"
        self.desk.exportMonth(QUrl.fromLocalFile(str(output)))
        self.assertEqual(output.read_text().strip(), second.pgn)
        self.api.get.side_effect = ArchiveError("Нет сети.")
        self.s.refresh()
        self.settle()
        self.assertIn("локальная копия", self.s.error)
        self.assertEqual(len(self.s.games), 1)
        self.s.showLocal(True)
        self.assertTrue(self.desk.openGame(self.s.games[0]["id"], self.s.games[0]["owner"]))
        self.assertEqual(self.api.get.call_count, 2)

    def test_compact_keyboard_selection_and_profile_link_for_period(self):
        self.api.get.return_value = Download(Cache(), games=(
            parse_entry(exported()), parse_entry(exported("NewID002", "Beth", "Alex"))))
        self.window.resize(450, 475)
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.click("site_lichess")
        self.item("nickname").setProperty("text", "https://lichess.org/@/Alex")
        self.click("lichessRange")
        self.assertEqual(self.item("rangePlayer").property("text"), "alex")
        self.item("rangePlayer").setProperty("text", "")
        self.item("rangePlayer").forceActiveFocus()
        self.key(Qt.Key_Return)
        self.api.get.assert_not_called()
        self.key(Qt.Key_Escape)
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.item("nickname").setProperty("text", "Alex")
        self.key(Qt.Key_Return)
        self.settle()
        self.assertTrue(self.item("games").hasActiveFocus())
        self.key(Qt.Key_Down)
        self.key(Qt.Key_Return)
        self.settle()
        self.assertTrue(self.desk.flipped)
        self.assertEqual(self.lib.get_game(self.desk.game_id).external_id, "NewID002")
        self.assertEqual(len(self.lib.list_games()), 1)
        self.assertFalse(self.window.property("flyout"))

    def test_first_saved_preview_is_visible_after_restart_without_request(self):
        self.api.get.return_value = Download(Cache(), games=(parse_entry(exported()),))
        self.s.selectSite(LICHESS)
        self.s.search("Alex")
        self.settle()
        game_id = self.s.saveResult(0, "w")
        self.assertTrue(game_id)
        self.shutdown()
        self.launch()
        shelf = self.desk.shelf
        self.assertEqual((shelf.state["site"], shelf.name, shelf.month), (LICHESS, "alex", MONTH))
        self.assertFalse(shelf.busy or shelf.state["preview"])
        self.assertEqual([row["id"] for row in shelf.games], [game_id])
        self.assertEqual(self.desk.library.checked("alex", MONTH), 0)

    def test_single_game_link_color_and_ply_not_persisting_private_parameters(self):
        self.api.get.return_value = Download(Cache(), games=(parse_entry(PUBLIC),))
        self.click("site_lichess")
        self.item("nickname").setProperty("text", "https://lichess.org/game/k5TxuPeu/black?extra=1#54")
        self.click("search")
        self.settle()
        self.assertEqual(self.api.get.call_args.kwargs["game_id"], "k5TxuPeu")
        self.assertEqual(self.item("linkSide").property("currentIndex"), 1)
        self.assertEqual(self.lib.list_games(), [])
        self.click("game_-1")
        self.assertEqual(self.desk.position["ply"], 54)
        self.assertTrue(self.desk.flipped)
        self.assertEqual(self.desk.game["length"], 77)
        self.assertNotIn("extra=1", str([tuple(r) for r in self.lib.db.execute("SELECT * FROM settings")]))
        self.assertTrue(self.desk.importText(PUBLIC["pgn"].replace('[Round "-"]', '[Round "5"]')))
        self.assertEqual(len(self.lib.list_games()), 1)
        self.assertEqual(self.api.get.call_count, 1)

    def test_restart_after_opening_link_restores_participant_and_month_offline(self):
        self.api.get.return_value = Download(Cache(), games=(parse_entry(PUBLIC),))
        self.s.selectSite(LICHESS)
        self.s.search("https://lichess.org/k5TxuPeu/black#54")
        self.settle()
        self.click("game_-1")
        self.shutdown()
        self.launch()
        shelf = self.desk.shelf
        self.assertEqual((shelf.name, shelf.month), ("kops345", "2023/12"))
        self.assertFalse(shelf.busy or shelf.state["preview"])
        self.assertEqual([(row["id"], row["side"]) for row in shelf.games], [(self.desk.game_id, "b")])
        self.assertEqual(self.desk.position["ply"], 54)
        self.assertTrue(self.desk.flipped)
        self.assertEqual(self.desk.library.checked("kops345", "2023/12"), 0)

    def test_cancelled_response_cannot_override_new_source_or_player(self):
        started, release = Event(), Event()
        old = parse_entry(exported())
        new = parse_entry(exported("Other001", "New"))
        def reply(name, month, stop, **kwargs):
            if name == "alex":
                started.set()
                release.wait(5)
                return Download(Cache(), games=(old,))
            return Download(Cache(), games=(new,))
        self.api.get.side_effect = reply
        self.s.selectSite(LICHESS)
        self.s.search("Alex")
        self.assertTrue(started.wait(2))
        self.s.search("New")
        self.settle()
        release.set()
        tick(70)
        self.assertEqual((self.s.name, self.s.games[0]["white"]), ("new", "New"))
        started.clear()
        release.clear()
        self.s.search("Alex")
        self.assertTrue(started.wait(2))
        self.s.selectSite(CHESS)
        release.set()
        tick(70)
        self.assertEqual(self.s.state["site"], CHESS)
        self.assertEqual(self.s.games, [])
        self.assertFalse(self.lib.list_games())

    def test_period_retry_keeps_first_month_and_commit_needs_no_analysis(self):
        self.s.setRangeSite(LICHESS)
        self.s.lookupMonths("Alex")
        self.assertFalse(self.api.get.called)
        self.api.get.side_effect = [
            Download(Cache(checked=1), games=(parse_entry(exported()),), skipped=1, issues=("Вариант",)),
            ArchiveError("Обрыв."), Download(Cache(checked=2), games=(
                parse_entry(exported("Older001", month="2024/02")),))]
        self.s.requestRange("2024/02", MONTH, False)
        self.settle()
        self.assertTrue(self.s.state["range"]["retry"])
        staged = self.s._stage.file
        self.assertFalse(staged.closed)
        self.assertFalse(self.lib.list_games())
        self.assertFalse(self.s.commitRange())
        self.s.retryMonth()
        self.settle()
        preview = self.s.state["range"]
        self.assertEqual((preview["fresh"], preview["done"], preview["skipped"]), (2, 2, 1))
        self.assertEqual([call.args[1] for call in self.api.get.call_args_list], [MONTH, "2024/02", "2024/02"])
        self.assertFalse(self.lib.list_games())
        self.assertTrue(self.s.commitRange())
        self.assertTrue(staged.closed)
        self.lab.useImport(True)
        self.settle()
        self.assertEqual((self.lab.status["matches"], self.lab.status["selected"]), (2, 2))
        self.assertEqual(self.desk.queue.state["total"], 0)
        self.assertEqual(self.lib.checked("alex", "2024/02"), 2)
        self.assertEqual(self.lib.checked("alex", MONTH), 1)
        self.assertEqual(self.s.state["lastRange"], {"start": "2024/02", "end": MONTH})
        self.assertEqual(self.lab.filters["first"], "2024/02")
        self.s.setRangeSite(CHESS)
        self.assertFalse(self.s.state["lastRange"])

    def test_range_dialog_small_confirm_reset_and_reimport(self):
        self.api.get.return_value = Download(Cache(checked=1), games=(parse_entry(exported()),))
        self.window.resize(450, 475)
        self.key(Qt.Key_2, Qt.ControlModifier)
        self.click("addMonths")
        self.click("rangeSites", .75)
        self.item("rangePlayer").setProperty("text", "Alex")
        for name in ("rangeFirst", "rangeLast"):
            self.item(name).setProperty("currentIndex", self.s.state["rangeMonths"].index(MONTH))
        self.click("rangeSubmit")
        self.settle()
        self.assertEqual(self.s.state["range"]["fresh"], 1)
        staged = self.s._stage.file
        self.key(Qt.Key_Escape)
        self.assertTrue(staged.closed)
        self.assertEqual(self.lib.list_games(), [])
        self.assertFalse(self.s.state["range"])
        self.assertEqual(self.s.state["site"], CHESS)
        self.click("addMonths")
        self.click("rangeSites", .75)
        self.item("rangePlayer").setProperty("text", "Alex")
        for name in ("rangeFirst", "rangeLast"):
            self.item(name).setProperty("currentIndex", self.s.state["rangeMonths"].index(MONTH))
        self.click("rangeSubmit")
        self.settle()
        self.click("rangeSubmit")
        self.settle()
        self.assertEqual(self.s.state["site"], LICHESS)
        self.assertEqual(self.lab.status["selected"], 1)
        self.assertEqual(self.desk.queue.state["total"], 0)
        self.click("addMonths")
        self.click("rangeSubmit")
        self.settle()
        self.assertEqual(self.s.state["range"]["duplicates"], 1)
        self.assertEqual(self.s.state["range"]["fresh"], 0)
        self.key(Qt.Key_Escape)
        self.assertEqual(len(self.lib.list_games()), 1)

    def populate(self):
        for site, size, counts in ((CHESS, 30, (4, 6, 5, 3, 0)), (LICHESS, 20, (1, 1, 0))):
            for number, hits in enumerate(counts, 1):
                entry, scores = sample_game(site, number, hits, size)
                gid = self.lib.add_game(entry)
                if hits:
                    add_report(self.lib, gid, entry.pgn, scores)
        self.lib.save_lichess(parse_entry(exported("Clash001", "RookLight")), "rooklight")
        self.lib.add_game(local(GAME.replace("Alex", "RookLight")))
        self.lab.suggest("chess:rooklight")
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.settle()

    def test_explicit_pair_weighted_metrics_book_filters_and_black_return(self):
        self.populate()
        lab = self.lab
        self.assertEqual(lab.status["personal"], 5)
        self.assertEqual(lab.stats["total"]["share"], 15)
        self.assertFalse(lab.linkAccounts("chess:rooklight", "lichess:absent"))
        lab.setFilter("player", "lichess:rooklight")
        self.assertEqual(lab.status["personal"], 1)
        lab.setFilter("player", "local:rooklight")
        self.assertEqual(lab.status["personal"], 1)
        lab.setFilter("player", "chess:rooklight")
        self.click("accountsOpen")
        self.assertEqual(self.item("myLichess").property("currentIndex"), 0)
        self.assertFalse(self.item("saveAccounts").isEnabled())
        users = [r for r in lab.filters["accounts"] if r["site"] == LICHESS]
        index = 1 + next(i for i, row in enumerate(users) if row["name"] == "NightFile")
        self.item("myLichess").activated.emit(index)
        self.click("saveAccounts")
        self.settle()
        self.assertEqual(lab.filters["player"], MY_GAMES)
        self.assertEqual((lab.status["personal"], lab.status["complete"]), (8, 6))
        total = lab.stats["total"]
        self.assertEqual((total["above"], total["n"], total["share"]), (20, 160, 12.5))
        self.assertEqual(lab.explorer.state["visits"], 8)
        self.assertEqual(lab.plan()["total"], 8)
        lab.insights.breakdown("platform")
        self.assertEqual([row["n"] for row in lab.insights.view["rows"]], [160, 120, 40])
        self.assertEqual(lab.detail["total"], 20)
        lab.limits(10, 80)
        self.assertEqual(lab.stats["total"]["above"], 0)
        lab.limits(5, 80)
        self.click("siteFilter_lichess")
        self.assertEqual(lab.stats["total"]["share"], 5)
        self.assertEqual(lab.explorer.state["visits"], 3)
        self.assertEqual(lab.plan()["total"], 3)
        self.assertEqual(lab.detail["total"], 2)
        row = lab.detail["rows"][0]
        self.assertEqual((row["site"], row["side"]), ("Lichess", "b"))
        self.assertTrue(lab.openExample(0))
        self.assertTrue(self.desk.flipped)
        self.assertEqual(self.desk.position["ply"], row["ply"])
        self.assertEqual(self.desk.reports["active"]["id"], row["reportId"])
        self.desk.startStudy(False)
        self.key(Qt.Key_Left, Qt.AltModifier)
        self.assertEqual(self.window.property("page"), 2)
        self.assertEqual((lab.filters["platform"], lab.origin["index"]), (LICHESS, 0))
        self.assertEqual(self.desk.queue.state["total"], 0)

    def test_relaunch_change_and_unlink_leave_library_and_queue_intact(self):
        self.populate()
        self.assertTrue(self.lab.linkAccounts("chess:rooklight", "lichess:nightfile"))
        self.lab.setFilter("platform", LICHESS)
        self.shutdown()
        self.launch()
        self.lab = self.desk.lab
        self.lib = self.desk.library
        self.s = self.desk.shelf
        self.key(Qt.Key_3, Qt.ControlModifier)
        self.settle()
        self.assertEqual(self.lab.filters["player"], MY_GAMES)
        self.assertEqual(self.lab.filters["platform"], LICHESS)
        self.assertEqual(self.lab.status["personal"], 3)
        self.assertTrue(self.lab.linkAccounts("chess:rooklight", "lichess:rooklight"))
        self.assertEqual(self.lab.status["personal"], 6)
        self.assertTrue(self.lab.linkAccounts("chess:rooklight", "lichess:nightfile"))
        self.click("siteFilter_lichess")
        before = [tuple(row) for row in self.lib.db.execute("SELECT id,pgn FROM games ORDER BY id")]
        self.window.resize(450, 475)
        tick(60)
        self.click("accountsOpen")
        self.click("unlinkAccounts")
        self.click("cancelAccounts")
        self.assertTrue(self.lab.filters["linked"])
        self.click("unlinkAccounts")
        self.click("saveAccounts")
        self.assertEqual(self.lab.filters["player"], "lichess:nightfile")
        self.assertFalse(self.lib.setting("linked_accounts"))
        self.assertNotIn(MY_GAMES, [r["key"] for r in self.lab.filters["players"]])
        self.assertEqual(self.desk.queue.state["total"], 0)
        self.assertEqual(before, [tuple(row) for row in self.lib.db.execute("SELECT id,pgn FROM games ORDER BY id")])
        self.assertEqual(self.lib.db.execute("SELECT count(*) FROM reports WHERE game_id!=1").fetchone()[0], 6)
