import json
import unittest
from email.message import Message
from io import BytesIO
from threading import Event
from unittest.mock import Mock
from urllib.error import HTTPError

from chess_analyze.archive import (
    ArchiveClient,
    ArchiveError,
    ArchiveRedirects,
    Cache,
    Cancelled,
    check_url,
    endpoint,
    normalize_name,
    parse_response,
    retry_delay,
    updated_cache,
)
from chess_analyze.game import Entry, parse_pgn
from chess_analyze.library import Library


class Reply(BytesIO):
    def __init__(self, data, url):
        super().__init__(json.dumps(data).encode())
        self.headers = {"ETag": "v1", "Cache-Control": "public, max-age=120", "Age": "10"}
        self.geturl = lambda: url


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.url = endpoint("Test_User")
        self.client = ArchiveClient()
        self.client.opener = Mock()
        self.stop = Event()

    def test_allowed_urls(self):
        self.assertEqual(normalize_name(" TeSt_UsEr  "), "test_user")
        for nick in ("", "user/../../evil", "api.chess.com/a", "?nick", "a a"):
            with self.assertRaises(ArchiveError):
                endpoint(nick)
        for url in (self.url + "?other", self.url + "/../test", self.url.replace("https:", "http:"),
                    self.url.replace("chess.com", "chess.com.x"), self.url.replace("archives", "2024/13")):
            with self.assertRaises(ArchiveError):
                ArchiveRedirects().redirect_request(None, None, 301, "", {}, url)
        self.assertEqual(check_url(self.url), self.url)

    def test_months_and_server_cache(self):
        archives = [endpoint("test_user", "2024/01"), endpoint("test_user", "2025/03"),
                    endpoint("another", "2025/04"), "https://elsewhere.invalid/2026/01"]
        self.client.opener.open.return_value = Reply({"archives": archives}, self.url)
        result = self.client.get(self.url, Cache(), self.stop)
        self.assertEqual(result.months, ("2025/03", "2024/01"))
        self.assertEqual(result.cache.etag, "v1")
        self.assertEqual(result.cache.expires - result.cache.checked, 110)
        no_cache = updated_cache(self.url, {"Cache-Control": "max-age=90,no-cache"})
        self.assertEqual(no_cache.expires, no_cache.checked)

    def test_filter_broken_one_variant_and_unfinished(self):
        item = {"url":"https://www.chess.com/game/daily/10", "rules":"chess",
                "white":{"username":"A"}, "black":{"username":"b"},
                "end_time":1254670734, "pgn":'[Result "1-0"]\n\n1. e4 1-0\n'}
        data = {"games": [None, dict(item, white={}), dict(item, rules="chess960"),
                          dict(item, pgn="1. e4 *"), item]}
        parsed = parse_response(data, endpoint("a", "2020/08"), Cache(), self.stop)
        self.assertEqual(len(parsed.games), 1)
        self.assertEqual(parsed.skipped, 4)
        self.assertEqual(parsed.games[0].result, "1-0")

    def test_chess_numeric_url_and_verified_pgn_uuid_are_one_game(self):
        uid = "a87aef2c-af77-11de-83cf-00000001000b"
        for kind in ("daily", "live"):
            base = f"https://www.chess.com/game/{kind}/"
            pgn = (f'[Link "{base}{uid}"]\n[White "A"]\n[Black "B"]\n'
                   '[Result "1-0"]\n\n1. e4 1-0\n')
            item = {"url": base+"123", "uuid": uid, "rules": "chess", "end_time": 1254670734,
                    "white": {"username": "A"}, "black": {"username": "B"}, "pgn": pgn}
            other = "daily" if kind == "live" else "live"
            cases = [item, dict(item, uuid=""), dict(item, pgn=pgn.replace(uid, "124")),
                     dict(item, pgn=pgn.replace(uid, uid[:-1]+"e")),
                     dict(item, pgn=pgn.replace(f"/{kind}/", f"/{other}/"))]
            parsed = parse_response({"games": cases}, endpoint("a", "2009/10"), Cache(), self.stop)
            self.assertEqual(parsed.skipped, 4)
            self.assertEqual(parsed.games[0].external_id, kind+"/123")
            self.assertEqual(parsed.games[0].pgn, pgn)
            local = Entry.from_pgn(pgn, parse_pgn(pgn))
            for file_first in (True, False):
                db = Library(":memory:")
                self.addCleanup(db.close)
                if file_first:
                    db.add_game(local)
                db.store_download("a", "2009/10", parsed)
                self.assertEqual(db.duplicate(local), db.duplicate(parsed.games[0]))
                self.assertEqual(len(db.list_games()), 1)

    def test_refresh_pre_17_month_with_skips_once_before_reusing_validators(self):
        db = Library(":memory:")
        self.addCleanup(db.close)
        url = endpoint("a", "2009/10")
        old = json.dumps({"checked": 10, "etag": "old"})
        db.db.execute("INSERT INTO responses VALUES(?,?,NULL,?)", (url, old, 4))
        self.assertEqual(db.cache(url), Cache())
        cache = Cache(url, checked=20, etag="new")
        result = parse_response({"games": [{}]}, url, cache, self.stop)
        db.store_download("a", "2009/10", result)
        self.assertEqual(db.cache(url), cache)
        db.clear_cache()
        self.assertIsNone(db.setting("uuid-links/" + url))

    def test_304_validators_and_missing_cache_recovery(self):
        def not_modified():
            return HTTPError(self.url, 304, "Not modified", Message(), None)
        old = Cache(self.url, checked=1, etag="abc", modified="yesterday")
        self.client.opener.open.side_effect = not_modified()
        update = self.client.get(self.url, old, self.stop)
        self.assertIsNone(update.months)
        self.assertEqual(update.cache.etag, "abc")
        request = self.client.opener.open.call_args.args[0]
        self.assertEqual(request.get_header("If-none-match"), "abc")
        self.assertEqual(request.get_header("If-modified-since"), "yesterday")
        self.client.opener.open.side_effect = [not_modified(), Reply({"archives":[]}, self.url)]
        self.assertEqual(self.client.get(self.url, old, self.stop, has_data=False).months, ())
        request = self.client.opener.open.call_args.args[0]
        self.assertIsNone(request.get_header("If-none-match"))

    def test_profile_only_caches_displayed_fields(self):
        url = endpoint("Test_User", None)
        self.assertEqual(url, "https://api.chess.com/pub/player/test_user")
        profile = {"username": "Test_User", "country": "https://api.chess.com/pub/country/US",
                   "title": "IM", "location": "unused", "followers": 120, "avatar": "unused"}
        self.client.opener.open.return_value = Reply(profile, url)
        result = self.client.get(url, Cache(), self.stop)
        self.assertEqual(result.profile["country"], "US")
        self.assertEqual(result.profile["followers"], 120)
        self.assertNotIn("location", result.profile)
        self.assertNotIn("avatar", result.profile)
        self.client.opener.open.return_value = Reply({"username": "other"}, url)
        with self.assertRaises(ArchiveError):
            self.client.get(self.url, Cache(), self.stop)

    def test_errors_cooldown_and_cancel(self):
        self.stop.set()
        with self.assertRaises(Cancelled):
            self.client.get(self.url, Cache(), self.stop)
        self.client.opener.open.assert_not_called()
        self.stop.clear()
        for code in (404, 410, 429):
            headers = Message()
            headers["Retry-After"] = "62"
            self.client.opener.open.side_effect = HTTPError(self.url, code, "test", headers, None)
            if code == 410:
                self.assertTrue(self.client.get(self.url, Cache(), self.stop).cache.gone)
            else:
                with self.assertRaises(ArchiveError):
                    self.client.get(self.url, Cache(), self.stop)
        with self.assertRaises(ArchiveError):
            self.client.get(self.url, Cache(), self.stop)
        self.assertEqual(self.client.opener.open.call_count, 3)
        self.assertEqual(retry_delay(None, 1), 4)
