"""Signed delivery, user consent, failure paths and an actual UCI queue boundary."""

import hashlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import Request

from nacl.signing import SigningKey
from PySide6.QtCore import Qt, QUrl
from test_desktop import ENGINE, PGN, DesktopCase, tick
from test_variations import GAME, entry

from chess_analyze import __version__, delivery
from chess_analyze.releases import (
    INDEX,
    PRODUCT,
    RELEASES,
    AssetRedirects,
    Cancelled,
    GitHub,
    ReleaseError,
    latest,
    order,
    package_name,
    read_manifest,
)
from tools.sign_release import create_key, sign

DATA = b"example for an offline update test"
MAJOR, MINOR, PATCH = order(__version__)[:3]
NEXT = f"{MAJOR}.{MINOR}.{PATCH + 1}"
LATER = f"{MAJOR}.{MINOR}.{PATCH + 2}"


def published(version, *, draft=False):
    return {"draft": draft, "tag_name": "v" + version, "prerelease": "-" in version}


def build_release(folder, key, version=NEXT, target="linux"):
    folder.mkdir(exist_ok=True)
    (folder / package_name(target, version)).write_bytes(DATA)
    sign(folder, key, version, ["Проверка обновления"], trusted=bytes(key.verify_key))
    return delivery.local_release(folder / "updates.json", target)


class Signed:
    def signer(self, path):
        self.publisher = SigningKey.generate()
        public = path / "test.pub"
        public.parent.mkdir(parents=True, exist_ok=True)
        public.write_text(bytes(self.publisher.verify_key).hex(), encoding="ascii")
        patcher = patch("chess_analyze.releases.PUBLIC_KEY", public)
        self.addCleanup(patcher.stop)
        patcher.start()
        self.folder = path / "Новый выпуск"
        self.release = build_release(self.folder, self.publisher)


class DeliveryTests(Signed, unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.signer(self.root)
        self.cache = self.root / "cache"

    def test_numeric_order_and_channels(self):
        self.assertGreater(order("1.10.0"), order("1.9.12"))
        self.assertGreater(order("1.9.2"), order("1.9.2-beta.9"))
        self.assertGreater(order("1.9.2-beta.10"), order("1.9.2-beta.2"))
        rows = [published("1.10.0-beta.2"), published("1.9.9"), published("2.0.0", draft=True),
                published("1.9.11"), published("../../tool"), {}, {**published("3.0.0"), "prerelease": True}]
        self.assertEqual(latest(json.dumps(rows), False), "1.9.11")
        self.assertEqual(latest(json.dumps(rows), True), "1.10.0-beta.2")
        self.assertEqual(latest(b"[]", False), "")
        for value in (b"<html>", b"{}", b"[1]"):
            with self.assertRaises(ReleaseError):
                latest(value, False)

    def test_public_urls_no_tokens_or_supplied_links(self):
        client = GitHub()
        data = {INDEX: json.dumps([{**published(NEXT), "url": "https://example.invalid"}]).encode(),
                f"{RELEASES}/download/v{NEXT}/updates.json": self.release.payload,
                f"{RELEASES}/download/v{NEXT}/updates.json.sig": self.release.signature,
                f"{RELEASES}/download/v{NEXT}/{self.release.filename}": DATA}
        urls = []

        def fetch(req, timeout):
            self.assertFalse(req.has_header("Authorization"))
            self.assertLessEqual(timeout, 15)
            urls.append(req.full_url)
            return io.BytesIO(data[req.full_url])

        client.opener.open = fetch
        self.assertEqual(client.check("linux", False, __version__), (NEXT, self.release))
        with client.package(self.release) as file:
            self.assertEqual(file.read(), DATA)
        self.assertEqual(urls, list(data))
        urls.clear()
        self.assertEqual(client.check("linux", False, NEXT), (NEXT, None))
        self.assertEqual(urls, [INDEX])

    def test_redirect_host_scheme_size_and_wrong_tag(self):
        redirects = AssetRedirects()
        for url in ("file:///tmp/no", "http://objects.githubusercontent.com/asset",
                    "https://other.invalid/", "https://release-assets.githubusercontent.com@other.invalid/"):
            with self.assertRaises(ReleaseError):
                redirects.redirect_request(Request(INDEX), None, 302, "", {}, url)
        client = GitHub()
        client.opener.open = Mock(return_value=io.BytesIO(b"abc"))
        with self.assertRaises(ReleaseError):
            client.read(INDEX, 2)
        client.read = Mock(side_effect=[json.dumps([published(LATER)]),
                                        self.release.payload, self.release.signature])
        with self.assertRaisesRegex(ReleaseError, "не совпадает"):
            client.check("linux", False, __version__)

    def test_signing_key_and_overwrite_guard(self):
        path, public = self.root / "publisher" / "secret", self.root / "key.pub"
        create_key(path, public)
        self.assertEqual(bytes(SigningKey(path.read_bytes()).verify_key).hex(), public.read_text().strip())
        with self.assertRaises(ValueError):
            create_key(path, public)
        with self.assertRaises(ValueError):
            sign(self.folder, SigningKey.generate(), NEXT, ["test"])
        with self.assertRaises(ValueError):
            sign(self.folder, self.publisher, NEXT, ["test"])

    def test_authenticity_product_platform_and_filename(self):
        r = self.release
        self.assertEqual(r.digest, hashlib.sha256(DATA).hexdigest())
        for data, signature in ((r.payload + b" ", r.signature), (r.payload, b"x" * 64), (r.payload, b"")):
            with self.assertRaises(ReleaseError):
                read_manifest(data, signature, "linux")
        with self.assertRaises(ReleaseError):
            read_manifest(r.payload, r.signature, "win")
        manifest = json.loads(r.payload)
        for override in ({"product": "another"}, {"schema": -1}, {"version": "2.0.1"},
                         {"changes": []}, {"packages": {"linux": {
                             "file": "../ChessAnalyze.exe", "size": len(DATA), "sha256": r.digest}}}):
            payload = json.dumps({**manifest, **override}).encode()
            with self.assertRaises(ReleaseError):
                read_manifest(payload, self.publisher.sign(payload).signature, "linux")

    def test_transfer_atomic_cancel_truncated_too_large_corrupt(self):
        path = self.root / "old"
        path.write_bytes(b"old")
        before = set(self.root.iterdir())
        for data in (b"", DATA[:-1], DATA + b"x", b"r" * len(DATA)):
            with self.assertRaises(ReleaseError):
                delivery.transfer(io.BytesIO(data), path, self.release, Mock(), threading.Event())
            self.assertEqual(path.read_bytes(), b"old")
            self.assertEqual(set(self.root.iterdir()), before)
        stop = threading.Event()
        stop.set()
        with self.assertRaises(Cancelled):
            delivery.transfer(io.BytesIO(DATA), path, self.release, Mock(), stop)
        self.assertEqual(path.read_bytes(), b"old")

    def test_cache_revalidated_on_cold_start(self):
        source = Mock()
        source.package.return_value = io.BytesIO(DATA)
        path = delivery.stage(self.cache, self.release, source, None, Mock(), threading.Event())
        self.assertEqual(delivery.cached(self.cache, "linux", False), self.release)
        path.write_bytes(b"a" * len(DATA))
        with self.assertRaises(ReleaseError):
            delivery.cached(self.cache, "linux", False)
        with patch("chess_analyze.delivery.distribution", return_value="linux"), self.assertRaises(ReleaseError):
            delivery.prepare(self.cache, self.release)

    def test_installed_version_reclaims_only_its_cached_package(self):
        path = delivery.stage(self.cache, self.release, None, self.folder, Mock(), threading.Event())
        other = self.cache / "my-other-file.nupkg"
        other.write_bytes(b"untouched")
        packages = self.cache / "packages"
        packages.mkdir()
        (packages / path.name).write_bytes(DATA)
        with patch("chess_analyze.delivery.__version__", NEXT):
            self.assertIsNone(delivery.cached(self.cache, "linux", False))
        self.assertFalse(path.exists())
        self.assertFalse((packages / path.name).exists())
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_out_of_space_never_opens_remote_package(self):
        provider = Mock()
        with patch("shutil.disk_usage", return_value=Mock(free=0)), self.assertRaisesRegex(ReleaseError, "места"):
            delivery.stage(self.cache, self.release, provider, None, Mock(), threading.Event())
        provider.package.assert_not_called()

    def test_only_local_authenticated_feed_reaches_installer(self):
        delivery.stage(self.cache, self.release, None, self.folder, Mock(), threading.Event())
        packages = self.root / "packages"
        packages.mkdir()
        manager = Mock()
        manager.get_current_version.return_value = __version__
        manager.get_app_id.return_value = PRODUCT
        info = manager.check_for_updates.return_value
        info.IsDowngrade = False
        info.DeltasToTarget = []
        info.TargetFullRelease.FileName = self.release.filename
        info.TargetFullRelease.Version = self.release.version
        target = packages / self.release.filename
        with (patch("chess_analyze.delivery.distribution", return_value="linux"),
              patch("chess_analyze.delivery._paths", return_value=(packages, None)),
              patch("velopack.UpdateManager", return_value=manager) as create):
            target.write_bytes(b"wrong")
            with self.assertRaises(ReleaseError):
                delivery.prepare(self.cache, self.release)
            target.write_bytes(DATA)
            installation = delivery.prepare(self.cache, self.release)
            create.assert_called_with(str(self.cache), locator=None)
            self.assertFalse(manager.wait_exit_then_apply_updates.called)
            installation.restart(["--data-dir", "Мои партии"])
            manager.wait_exit_then_apply_updates.assert_called_once_with(info, restart_args=["--data-dir", "Мои партии"])
            info.IsDowngrade = True
            with self.assertRaises(ReleaseError):
                delivery.prepare(self.cache, self.release)


class UpdateWindowTests(Signed, DesktopCase):
    def setUp(self):
        super().setUp()
        self.signer(self.directory)
        self.service = self.desk.updates
        self.service.target = "linux"
        self.service.provider = Mock()
        self.service.provider.check.return_value = (NEXT, self.release)
        self.service.provider.package.return_value = io.BytesIO(DATA)

    def ready(self):
        self.service.inspect(QUrl.fromLocalFile(str(self.folder / "updates.json")))
        self.until(lambda: not self.service.busy)
        self.assertEqual(self.service.phase, "available", self.service.message)
        self.service.download()
        self.until(lambda: not self.service.busy)
        self.assertEqual(self.service.phase, "ready", self.service.message)

    def test_explicit_consent_once_daily_and_no_install_by_itself(self):
        self.service.start()
        self.until(lambda: not self.service.busy)
        self.service.provider.check.assert_not_called()
        self.service.option("automatic", True)
        self.service.option("download", True)
        self.service.start()
        self.until(lambda: not self.service.busy)
        self.assertEqual(self.service.phase, "ready")
        self.assertTrue(self.service.banner)
        self.assertFalse(self.desk.queue.deferred)
        self.assertIsNone(self.service.installation)
        self.service._automatic()
        self.service.provider.check.assert_called_once_with("linux", False, __version__)
        self.service.later()
        self.assertFalse(self.service.banner)
        self.assertEqual(self.service.phase, "ready")
        self.service.option("beta", True)
        self.service.check()
        self.until(lambda: not self.service.busy)
        self.service.provider.check.assert_called_with("linux", True, __version__)

    def test_older_beta_and_untrusted_local_feed(self):
        beta = self.directory / "beta"
        build_release(beta, self.publisher, LATER + "-beta.2")
        self.service.inspect(QUrl.fromLocalFile(str(beta / "updates.json")))
        self.until(lambda: not self.service.busy)
        self.assertIn("бета", self.service.message)
        self.service.option("beta", True)
        self.service.inspect(QUrl.fromLocalFile(str(beta / "updates.json")))
        self.until(lambda: not self.service.busy)
        self.assertEqual(self.service.phase, "available")
        self.service.check()
        self.until(lambda: not self.service.busy)
        self.assertTrue(self.service.error)
        self.assertIsNone(self.service.release)
        (beta / "updates.json.sig").write_bytes(b"x" * 64)
        self.service.inspect(QUrl.fromLocalFile(str(beta / "updates.json")))
        self.until(lambda: not self.service.busy)
        self.assertIn("Подпись", self.service.message)
        self.assertFalse(self.desk.queue.deferred)

    def test_settings_real_buttons_no_releases_offline_and_available(self):
        self.window.resize(450, 475)
        tick(75)
        self.service.provider.check.return_value = ("", None)
        self.click("settingsOpen")
        self.click("showUpdates")
        self.click("checkUpdates")
        self.until(lambda: not self.service.busy)
        self.assertIn("пока нет", self.service.message)
        self.service.provider.check.side_effect = TimeoutError()
        self.click("checkUpdates")
        self.until(lambda: not self.service.busy)
        self.assertTrue(self.service.error)
        self.assertTrue(self.desk.game["demo"])
        self.window.resize(1340, 800)
        tick(75)
        self.service.provider.check.side_effect = None
        self.service.provider.check.return_value = (NEXT, self.release)
        self.click("checkUpdates")
        self.until(lambda: not self.service.busy)
        self.click("updateAction")
        self.until(lambda: not self.service.busy)
        self.assertTrue(self.service.state["managed"])
        self.assertEqual(self.service.phase, "ready")
        self.key(Qt.Key_Escape)
        self.assertIsNone(self.service.installation)

    def test_staged_file_changed_during_session_can_be_replaced(self):
        self.ready()
        target = self.service.cache / self.release.filename
        target.write_bytes(b"changed")
        with patch("chess_analyze.delivery.distribution", return_value="linux"):
            self.service.install()
            self.until(lambda: not self.service.busy)
        self.assertEqual(self.service.phase, "available")
        self.assertTrue(self.service.error)
        self.assertFalse(self.desk.queue.deferred)
        self.assertIsNone(self.service.installation)
        self.service.download()
        self.until(lambda: not self.service.busy)
        self.assertEqual(target.read_bytes(), DATA)
        self.assertEqual(self.service.phase, "ready")

    def test_scheduled_check_in_a_long_session_and_opt_out(self):
        self.service.provider.check.return_value = ("", None)
        self.service.option("automatic", True)
        self.service._automatic()
        self.until(lambda: not self.service.busy)
        self.service._automatic()
        self.assertEqual(self.service.provider.check.call_count, 1)
        self.service.preferences.change(attempt=1)
        self.service._automatic()
        self.until(lambda: not self.service.busy)
        self.assertEqual(self.service.provider.check.call_count, 2)
        self.assertTrue(self.service._schedule.isActive())
        self.service.option("automatic", False)
        self.assertFalse(self.service._schedule.isActive())
        self.service.preferences.change(attempt=1)
        self.service._automatic()
        self.assertEqual(self.service.provider.check.call_count, 2)

    def test_ready_survives_offline_recheck_and_refresh(self):
        self.ready()
        self.service.provider.check.side_effect = TimeoutError()
        self.service.check()
        self.until(lambda: not self.service.busy)
        self.assertTrue(self.service.error)
        self.assertEqual(self.service.phase, "ready")
        self.assertEqual(self.service.release, self.release)
        self.service.provider.check.side_effect = None
        for response in (("", None), (NEXT, self.release)):
            self.service.provider.check.return_value = response
            self.service.check()
            self.until(lambda: not self.service.busy)
            self.assertEqual(self.service.phase, "ready")
            self.assertFalse(self.service.error)
            self.assertEqual(self.service.release, self.release)
        self.service.provider.package.assert_not_called()

    def test_restart_receipt_checks_running_version_and_never_retries(self):
        prefs = self.service.preferences
        for expected, error in ((NEXT, True), (__version__, False)):
            prefs.change(pendingUpdate={"version": expected, "target": "linux"})
            self.service.start()
            self.until(lambda: not self.service.busy)
            self.assertIsNone(prefs.values["pendingUpdate"])
            self.assertEqual(self.notes[-1][1], error)
            self.assertEqual(self.service.phase, "idle")
            self.assertIsNone(self.service.installation)
            self.assertFalse(self.desk.queue.deferred)
        self.service.provider.check.assert_not_called()

    def test_hold_and_cancel_during_import(self):
        self.ready()
        self.desk.importer.busy = True
        self.service.install()
        tick(400)
        self.assertEqual(self.service.phase, "waiting")
        self.service.later()
        self.assertTrue(self.service.banner)
        self.assertTrue(self.desk.queue.deferred)
        self.service.cancel()
        self.assertEqual(self.service.phase, "ready")
        self.assertFalse(self.desk.queue.deferred)
        self.desk.importer.busy = False

    def test_failed_backup_or_session_write_cancels_exit(self):
        self.ready()
        restart = Mock()
        self.service.requested.connect(restart)
        with patch("chess_analyze.delivery.prepare", return_value=Mock()):
            for method in ("save_session", "backup"):
                obj = self.desk if method == "save_session" else self.desk.library
                with patch.object(obj, method, side_effect=OSError("test")):
                    self.service.install()
                    self.until(lambda: self.service.phase == "ready")
                    self.assertTrue(self.service.error)
                    self.assertFalse(self.desk.queue.deferred)
                    self.assertIsNone(self.service.installation)
                    restart.assert_not_called()

    @unittest.skipUnless(ENGINE, "needs Stockfish")
    def test_wait_for_current_report_before_restart(self):
        self.ready()
        d = self.desk
        d.runner.path = ENGINE
        d.runner.setLimits(10_000, 1, 16)
        ids = [d.library.add_game(entry(pgn)) for pgn in (GAME, PGN)]
        d.select(7)
        restart = Mock()
        self.service.requested.connect(restart)
        with patch("chess_analyze.delivery.prepare", return_value=Mock()):
            d.queue.enqueue(ids)
            self.until(lambda: d.runner.job is not None)
            self.service.install()
            self.assertFalse(d.runner.state["stopping"])
            self.until(lambda: restart.called, 25)
        self.assertEqual(d.queue.state["pending"], 1)
        self.assertEqual(d.queue.state["done"], 1)
        self.assertEqual(d.library.setting("active")["ply"], 7)
        self.assertEqual(d.queue.state["running"], 0)
        self.assertEqual(len(list(self.directory.glob(f"library.before-{NEXT}-*.sqlite3"))), 1)
        self.assertEqual(self.service.phase, "restarting")
        self.assertEqual(self.service.preferences.values["pendingUpdate"], {"target": "linux", "version": NEXT})
