"""Deterministic public-export, stream, storage, and migration tests. No network."""

import json
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from threading import Event, Thread
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from chess_analyze.accounts import CHESS, LICHESS, LOCAL, lichess_id
from chess_analyze.archive import ArchiveError, Cache, Cancelled, Download
from chess_analyze.catalog import controls, matches
from chess_analyze.game import Entry, InvalidGame, parse_pgn
from chess_analyze.importer import read_batch
from chess_analyze.library import SCHEMA_VERSION, Library
from chess_analyze.lichess import (
    LichessClient,
    NoRedirect,
    bounds,
    export_url,
    parse_entry,
    parse_search,
)
from chess_analyze.records import Line
from chess_analyze.staging import Staging

ROOT = Path(__file__).parents[1]
PUBLIC = json.loads((ROOT / "examples/lichess-k5TxuPeu.json").read_text(encoding="utf-8"))
MONTH = "2024/03"


def exported(gid="CaseID01", white="Alex", black="Beth", month=MONTH):
    start, _ = bounds(month)
    pgn = (f'[Site "https://lichess.org/{gid}"]\n[GameId "{gid}"]\n'
           f'[White "{white}"]\n[Black "{black}"]\n'
           f'[Date "{month.replace("/", ".")}.01"]\n[TimeControl "60+2"]\n[Result "0-1"]\n\n'
           '1. e4 {[%clk 0:00:25]} e5 {[%clk 0:00:40]} 2. Nf3 Nc6 3. Bc4 Nf6 0-1')
    def player(name):
        return {"user": {"id": name.lower(), "name": name}, "rating": 1500}
    return {"id": gid, "pgn": pgn, "moves": "e4 e5 Nf3 Nc6 Bc4 Nf6", "speed": "blitz",
            "createdAt": start, "lastMoveAt": start + 90_000, "variant": "standard",
            "rated": True, "status": "resign", "winner": "black",
            "players": {"white": player(white), "black": player(black)},
            "clock": {"initial": 60, "increment": 2}}


def local(pgn):
    return Entry.from_pgn(pgn, parse_pgn(pgn))


class Reply(BytesIO):
    def __init__(self, request, body, length=None):
        super().__init__(body)
        self.headers = {} if length is None else {"Content-Length": str(length)}
        self.url = request.full_url

    def geturl(self):
        return self.url


class LichessTests(unittest.TestCase):
    def setUp(self):
        self.api = LichessClient()
        self.api.opener = Mock()
        self.stop = Event()

    def feed(self, *rows, length=None):
        body = b"\n".join(row if isinstance(row, bytes) else json.dumps(row).encode() for row in rows)
        self.api.opener.open.side_effect = lambda req, timeout: Reply(req, body, length)

    def test_spectator_urls_and_opaque_ids(self):
        gid = "k5TxuPeu"
        for path in (gid, "game/" + gid, gid + "/black#54", "game/" + gid + "/white/?a=1#4"):
            url = "https://lichess.org/" + path
            self.assertEqual(parse_search(url), ("", gid))
            self.assertEqual(lichess_id(url), gid)
        for bad in ("http://lichess.org/" + gid, "https://lichess.org/" + gid + "abcd",
                    "https://lichess.org@elsewhere.org/" + gid, "https://lichess.org.evil/" + gid,
                    "https://lichess.org:8080/" + gid, "https://lichess.org/game/" + gid + "/xx",
                    "https://lichess.org/../" + gid, "https://lichess.org/" + gid + "/%20",
                    "https://lichess.org/" + gid + "\n/white", "a/b", "___?x"):
            with self.subTest(bad=bad), self.assertRaises(ArchiveError):
                parse_search(bad)
        self.assertEqual(parse_search("https://lichess.org/@/Some_Player?x=1"), ("some_player", ""))
        self.assertIsNone(NoRedirect().redirect_request(None, None, 301, "", {}, "https://example.org"))
        with self.assertRaises(ArchiveError):
            export_url(game_id=gid + "abcd")

    def test_public_regression_77_moves_and_78_clock_values(self):
        self.feed(PUBLIC)
        entry = self.api.get("", "", self.stop, "k5TxuPeu").games[0]
        self.assertEqual((entry.platform, entry.external_id, entry.result, entry.control),
                         (LICHESS, "k5TxuPeu", "0-1", "180+0"))
        self.assertEqual(entry.pgn.count("[%clk"), 77)
        self.assertEqual(len(PUBLIC["clocks"]), 78)
        line = Line.read(entry.pgn, entry.control)
        self.assertEqual(len(line.points), 77)
        self.assertEqual(line.points[-1].clock, 94)
        req = self.api.opener.open.call_args.args[0]
        self.assertEqual(req.get_header("Accept"), "application/json")
        self.assertIsNone(req.get_header("Authorization"))
        self.assertEqual(urlsplit(req.full_url).path, "/game/export/k5TxuPeu")
        self.assertEqual(parse_qs(urlsplit(req.full_url).query)["evals"], ["false"])

    def test_recent_skips_variants_active_games_and_wrong_users(self):
        item = exported()
        self.feed(b"", item, b" ", item, dict(item, status="started"), dict(item, variant="chess960"),
                  exported("BetaBeta", "Other"))
        result = self.api.get("alex", "", self.stop)
        self.assertEqual((len(result.games), result.skipped), (1, 3))
        self.assertEqual(len(result.issues), 3)
        req = self.api.opener.open.call_args.args[0]
        self.assertEqual(req.get_header("Accept"), "application/x-ndjson")
        params = parse_qs(urlsplit(req.full_url).query)
        self.assertEqual([params[k][0] for k in ("max", "ongoing", "finished", "sort", "pgnInJson")],
                         ["20", "false", "true", "dateDesc", "true"])

    def test_millisecond_boundaries_and_long_correspondence(self):
        start, end = bounds("2024/02")
        self.assertEqual(end - start, 29 * 86400 * 1000)
        self.assertEqual(bounds("2023/12")[1], bounds("2024/01")[0])
        item = exported()
        self.feed(dict(item, createdAt=start-1), dict(item, createdAt=start, speed="correspondence",
                                                      daysPerTurn=3, clock=None),
                  dict(exported("NewID002"), createdAt=end-1), dict(exported("NewID003"), createdAt=end))
        response = self.api.get("alex", "2024/02", self.stop)
        self.assertEqual([g.created_at for g in response.games], [start, end-1])
        self.assertEqual(response.games[0].category, "daily")
        self.assertEqual(response.games[0].control, "1/259200")
        self.assertGreater(response.games[0].last_move_at, end)
        params = parse_qs(urlsplit(self.api.opener.open.call_args.args[0].full_url).query)
        self.assertEqual(params["since"], [str(start - 1)])
        self.assertEqual(params["until"], [str(end)])
        self.assertNotIn("max", params)
        self.feed()
        self.assertFalse(self.api.get("alex", "2024/01", self.stop).games)

    def test_unknown_status_or_inconsistent_record_is_rejected(self):
        item = exported()
        changes = [{"status": status} for status in ("started", "created", "aborted", "noStart",
                                                      "unknownFinish", "new", "mate", "draw")]
        changes += [{"variant": "standard2"}, {"winner": "white"}, {"winner": None}, {"pgn": None},
                    {"id": "caseID01"}, {"moves": "e4 e5"}, {"moves": "d4 e5 Nf3 Nc6 Bc4 Nf6"},
                    {"initialFen": "8/1k6/8/8/8/8/6K1/8 w - - 0 1"},
                    {"lastMoveAt": 5}, {"createdAt": None}, {"players": {}},
                    {"pgn": item["pgn"].replace("Alex", "Other")}]
        for updated in changes:
            with self.subTest(updated=updated), self.assertRaises(ArchiveError):
                self.feed(dict(item, **updated))
                self.api.get("", "", self.stop, "CaseID01")

    def test_anonymous_or_computer_does_not_create_an_account(self):
        item = exported(black="Stockfish")
        item["players"]["black"] = {"aiLevel": 3}
        entry = parse_entry(item)
        self.assertEqual((entry.black, entry.black_id), ("Stockfish", ""))
        self.assertEqual(parse_entry(dict(item, speed="classical")).category, "classical")
        self.assertEqual(parse_entry(dict(item, speed="ultraBullet")).category, "ultraBullet")
        with self.assertRaises(InvalidGame):
            parse_entry(item, player="stockfish")
        plain = dict(item, pgn=item["pgn"].replace("{[%clk 0:00:25]}", ""))
        line = Line.read(parse_entry(plain).pgn)
        self.assertIsNone(line.points[2].clock)
        self.assertEqual(line.points[3].clock, 40)

    def test_repeated_id_must_have_the_same_players_even_when_moves_match(self):
        self.feed(exported(), exported(black="Another"))
        with self.assertRaisesRegex(ArchiveError, "Один ID"):
            self.api.get("alex", MONTH, self.stop)

    def test_truncated_oversized_and_broken_streams_are_never_committed(self):
        for body in (b"{", b'{"error":"unknown"}', b"[]", b"\xff"):
            self.feed(exported(), body)
            with self.assertRaises(ArchiveError):
                self.api.get("alex", MONTH, self.stop)
        self.feed(exported(), length=9999)
        with self.assertRaises(ArchiveError):
            self.api.get("alex", MONTH, self.stop)
        self.feed(exported())
        with patch("chess_analyze.lichess.MAX_LINE", 20), self.assertRaises(ArchiveError):
            self.api.get("alex", "", self.stop)
        with patch("chess_analyze.lichess.MAX_BYTES", 40), self.assertRaises(ArchiveError):
            self.api.get("alex", "", self.stop)
        self.feed(*[exported()] * 21)
        with self.assertRaises(ArchiveError):
            self.api.get("alex", "", self.stop)

    def test_http_errors_and_shared_rate_limit(self):
        for code in (404, 403, 502):
            self.api.opener.open.side_effect = HTTPError("", code, "", {}, None)
            with self.assertRaises(ArchiveError):
                self.api.get("alex", "", self.stop)
        for seconds in (2, 98):
            self.api.resume_at = 0
            self.api.opener.open.reset_mock()
            self.api.opener.open.side_effect = HTTPError("", 429, "", {"Retry-After": str(seconds)}, None)
            before = time.monotonic()
            with self.assertRaisesRegex(ArchiveError, "ограничил"):
                self.api.get("alex", MONTH, self.stop)
            self.assertGreaterEqual(self.api.resume_at - before, max(60, seconds))
            with self.assertRaises(ArchiveError):
                self.api.get("", "", self.stop, "CaseID01")
            self.assertEqual(self.api.opener.open.call_count, 1)
        self.stop.set()
        with self.assertRaises(Cancelled):
            self.api.get("alex", "", self.stop)

    def test_cancelled_request_never_overlaps_the_next(self):
        started, release = Event(), Event()
        cancelled = []
        def block(request, timeout):
            started.set()
            release.wait(5)
            return Reply(request, b"")
        self.api.opener.open.side_effect = block
        def fetch(stop):
            try:
                self.api.get("alex", "", stop)
            except Cancelled:
                cancelled.append(True)
        first = Thread(target=fetch, args=(self.stop,))
        second = Thread(target=fetch, args=(Event(),))
        first.start()
        self.assertTrue(started.wait(3))
        self.stop.set()
        second.start()
        try:
            self.assertEqual(self.api.opener.open.call_count, 1)
        finally:
            release.set()
            first.join(3)
            second.join(3)
        self.assertEqual(cancelled, [True])
        self.assertEqual(self.api.opener.open.call_count, 2)


class SiteStorageTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(":memory:")
        self.addCleanup(self.lib.close)
        self.remote = parse_entry(exported())

    def test_reverse_order_aliases_and_cross_account_memberships(self):
        original = self.remote.pgn.replace(
            "lichess.org/", "lichess.org/game/").replace('[GameId "CaseID01"]', '[Round "2"]')
        for pgn_first in (True, False):
            with self.subTest(pgn_first=pgn_first):
                lib = Library(":memory:")
                self.addCleanup(lib.close)
                if pgn_first:
                    initial_id = lib.add_game(local(original))
                    lib.save_study(initial_id, self.remote.line_key, {"mark": 4})
                gid = lib.save_lichess(self.remote, "alex")
                self.assertEqual(lib.save_lichess(self.remote, "beth"), gid)
                self.assertEqual(lib.save_lichess(self.remote), gid)
                self.assertEqual(lib.add_game(local(original)), gid)
                if pgn_first:
                    self.assertEqual(initial_id, gid)
                    self.assertEqual(lib.study(gid, self.remote.line_key), {"mark": 4})
                self.assertEqual(lib.original_pgn(gid), original if pgn_first else self.remote.pgn)
                self.assertEqual(len(lib.list_games()), 1)
                self.assertEqual(lib.list_games("alex", MONTH, LICHESS)[0]["side"], "w")
                self.assertEqual(lib.list_games("beth", MONTH, LICHESS)[0]["side"], "b")
                self.assertEqual(lib.month_pgn("beth", MONTH, LICHESS), self.remote.pgn)
                self.assertEqual(lib.checked("alex", MONTH), 0)
                self.assertEqual(lib.months("alex"), [])
                lib.delete_game(gid)
                self.assertFalse(lib.aliases())

    def test_same_moves_and_same_name_do_not_merge_sites_or_case_sensitive_ids(self):
        lib = self.lib
        lichess = lib.save_lichess(self.remote, "alex")
        other = lib.save_lichess(parse_entry(exported("caseID01")), "alex")
        chess = replace(local(self.remote.pgn.split("\n", 2)[2]), source="https://www.chess.com/game/live/1")
        lib.store_download("alex", MONTH, Download(Cache(), games=(chess,)))
        third = lib.list_games("alex", MONTH)[0]["id"]
        self.assertEqual(len({lichess, other, third}), 3)
        self.assertEqual(lib.list_games("alex", MONTH)[0]["platform"], CHESS)
        self.assertEqual(len(lib.list_games("alex", MONTH, LICHESS)), 2)
        text = self.remote.pgn.split("\n", 1)[1]
        self.assertEqual(local(text).platform, LOCAL)
        self.assertIsNone(lib.duplicate(local(text)))
        with self.assertRaises(ValueError):
            local(self.remote.pgn.replace('GameId "CaseID01"', 'GameId "caseID01"'))

    def test_changed_history_cannot_replace_a_report_or_original(self):
        gid = self.lib.save_lichess(self.remote, "alex")
        self.lib.save_study(gid, self.remote.line_key, {"cursor": 2})
        data = exported()
        changed = parse_entry(dict(data, moves=data["moves"].replace("Nf6", "a6"),
                                   pgn=data["pgn"].replace("Nf6", "a6")))
        self.assertEqual(self.lib.classify(changed), "conflicts")
        with self.assertRaises(ValueError):
            self.lib.save_lichess(changed, "alex")
        self.assertEqual(self.lib.get_game(gid).pgn, self.remote.pgn)
        self.assertEqual(self.lib.study(gid, self.remote.line_key), {"cursor": 2})

    def test_staged_range_rollback_updates_and_non_destructive_sync(self):
        lib = self.lib
        stage = Staging()
        self.addCleanup(stage.close)
        old = parse_entry(dict(exported(), pgn=self.remote.pgn.replace("{[%clk 0:00:25]}", "")))
        gid = lib.save_lichess(old, "alex")
        lib.db.execute("INSERT INTO game_index VALUES(?,?,?,?)", (gid, "2", old.line_key, b"data"))
        lib.db.commit()
        new = parse_entry(exported("NewID002"))
        incoming = Download(Cache(checked=999), games=(self.remote, new))
        self.assertEqual(stage.add(MONTH, incoming, lib),
                         {"fresh": 1, "updates": 1, "duplicates": 0, "conflicts": 0})
        self.assertEqual(len(lib.list_games()), 1)
        def failure():
            yield from stage
            raise sqlite3.DatabaseError("disk error")
        with self.assertRaises(sqlite3.DatabaseError):
            lib.store_range("alex", failure(), LICHESS)
        self.assertEqual(lib.checked("alex", MONTH), 0)
        self.assertEqual(len(lib.list_games()), 1)
        self.assertEqual(lib.get_game(gid).pgn, old.pgn)
        self.assertEqual(len(lib.store_range("alex", stage, LICHESS)), 1)
        self.assertFalse(lib.store_range("alex", stage, LICHESS))
        self.assertEqual(lib.checked("alex", MONTH), 999)
        self.assertFalse(lib.db.execute("SELECT * FROM game_index").fetchall())
        self.assertEqual(lib.original_pgn(gid), old.pgn)
        self.assertEqual(lib.get_game(gid).pgn, self.remote.pgn)
        lib.store_range("alex", {MONTH: Download(Cache(checked=1000), games=())}, LICHESS)
        self.assertEqual(len(lib.list_games("alex", MONTH, LICHESS)), 2)
        lib.delete_game(gid)
        self.assertEqual(lib.checked("alex", MONTH), 0)

    def test_schema_104_migration_and_rollback_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Партии.sqlite3"
            lib = Library(path)
            gid = lib.add_game(local(self.remote.pgn))
            lib.change(active={"id": gid, "owner": "Alex"}, analysis_player="Alex")
            lib.db.executescript("""
                DELETE FROM game_refs;
                DROP INDEX by_site;
                ALTER TABLE games DROP COLUMN platform;
                ALTER TABLE games DROP COLUMN external_id;
                ALTER TABLE games DROP COLUMN white_id;
                ALTER TABLE games DROP COLUMN black_id;
                ALTER TABLE games DROP COLUMN line_key;
                ALTER TABLE games DROP COLUMN created_at;
                ALTER TABLE games DROP COLUMN last_move_at;
                DROP TABLE membership;
                CREATE TABLE membership(player TEXT,month TEXT,game_id INTEGER);
                DROP TABLE lichess_sync;
                PRAGMA user_version=104;
            """)
            lib.close()
            from chess_analyze.migration import upgrade
            def reject(db, fields):
                upgrade(db, fields)
                raise sqlite3.DatabaseError("forced rollback")
            with patch("chess_analyze.library.upgrade", side_effect=reject), self.assertRaises(sqlite3.DatabaseError):
                Library(path)
            db = sqlite3.connect(path)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 104)
            self.assertNotIn("platform", [r[1] for r in db.execute("PRAGMA table_info(games)")])
            self.assertEqual(db.execute("SELECT pgn FROM games").fetchone()[0], self.remote.pgn)
            db.close()
            migrated = Library(path)
            self.assertIn("before-1.6", migrated.migration_backup.name)
            self.assertEqual(migrated.get_game(gid).platform, LICHESS)
            self.assertEqual(migrated.save_lichess(self.remote), gid)
            self.assertEqual(migrated.setting("active")["id"], gid)
            self.assertEqual(migrated.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            migrated.close()
            again = Library(path)
            self.assertIsNone(again.migration_backup)
            again.close()

    def test_exact_time_and_bulk_pgn_conflicts(self):
        chess = local(self.remote.pgn.split("\n", 2)[2].replace("60+2", "180"))
        self.lib.add_game(replace(chess, source="https://www.chess.com/game/live/441"))
        self.lib.save_lichess(replace(self.remote, control="180+0"), "alex")
        choices = controls(matches(self.lib.db))
        self.assertEqual([r for r in choices if r["key"].startswith("t:")],
                         [{"key": "t:180+0", "label": "3+0"}])
        conflict = self.remote.pgn.replace("Nf6", "a6")
        bundle = self.remote.pgn + "\n\n" + conflict
        batch = read_batch(bundle, {})
        self.assertEqual((len(batch.games), batch.skipped, batch.duplicates), (1, 1, 0))
        batch = read_batch(bundle, self.lib.aliases())
        batch.verify_aliases(self.lib)
        self.assertEqual((len(batch.games), batch.skipped, batch.duplicates), (0, 1, 1))
        self.assertIn("ID", batch.issues[0])
