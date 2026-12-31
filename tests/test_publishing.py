"""Round-trip a complete but tiny local release. No publisher credentials or network."""

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from nacl.signing import SigningKey

from chess_analyze import __version__
from chess_analyze.releases import (
    MANAGED,
    PRODUCT,
    RELEASES,
    ReleaseError,
    package_name,
)
from tools import build, release_page
from tools.sign_release import sign


class BuildVersionTests(unittest.TestCase):
    def test_numeric_platform_versions_preserve_beta_and_stable_metadata(self):
        for suffix, mac, win in [("-beta.1", "1.10.0b1", "1,10,0,1"), ("", "1.10.0", "1,10,0,0")]:
            version = "1.10.0" + suffix
            self.assertEqual(build.mac_versions(version), {
                "CFBundleShortVersionString": "1.10.0", "CFBundleVersion": mac})
            with patch.object(build, "VERSION", version):
                data = build.windows_resource(Path("ChessAnalyze.ico"))
                self.assertIn("FILEVERSION " + win, data)
                self.assertIn(f'"ProductVersion", "{version}"', data)
        with self.assertRaises(ValueError):
            build.mac_versions("1.10.0-beta.256")


class PublishingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.stage = Path(temp.name)
        self.key = SigningKey.generate()
        self.public = self.stage / "test.pub"
        self.public.write_text(bytes(self.key.verify_key).hex(), encoding="ascii")
        for path in ("chess_analyze.releases.PUBLIC_KEY", "tools.release_page.PUBLIC_KEY"):
            replacement = patch(path, self.public)
            replacement.start()
            self.addCleanup(replacement.stop)
        for target in release_page.REQUIRED - MANAGED:
            self.path(target).write_bytes(target.encode("ascii"))
        self.bundle("win")
        self.bundle("linux")

    def path(self, target):
        return self.stage / package_name(target, __version__)

    def bundle(self, target, version=__version__):
        with zipfile.ZipFile(self.path(target), "w") as archive:
            archive.writestr(PRODUCT + ".nuspec",
                             f"<package><metadata><id>{PRODUCT}</id><version>{version}</version>"
                             f"<channel>{target}</channel></metadata></package>")
            if target == "linux":
                archive.write(self.path("linux-installer"), f"lib/app/{PRODUCT}.AppImage")
            else:
                archive.write(self.public, "lib/app/chess_analyze/data/release.pub")

    def signed(self):
        return sign(self.stage, self.key, __version__, ["Новая версия <готово>"], trusted=bytes(self.key.verify_key))

    def test_release_checksums_and_download_page(self):
        self.assertEqual(set(self.signed()), release_page.REQUIRED)
        website = self.stage / "online.html"
        assets = release_page.finalize(self.stage, web=website)
        self.assertEqual(release_page.finalize(self.stage, verify=True), assets)
        self.assertNotIn("test.pub", assets)
        self.assertNotIn("online.html", assets)
        local = (self.stage / "index.html").read_text(encoding="utf-8")
        online = website.read_text(encoding="utf-8")
        self.assertIn("Новая версия &lt;готово&gt;", local)
        for target in release_page.REQUIRED - MANAGED:
            self.assertIn(f'href="{self.path(target).name}"', local)
            self.assertIn(f"{RELEASES}/download/v{__version__}/{self.path(target).name}", online)
        sums = {}
        for line in (self.stage / "SHA256SUMS").read_text().splitlines():
            sha, name = line.split("  ")
            self.assertEqual(hashlib.sha256((self.stage / name).read_bytes()).hexdigest(), sha)
            sums[name] = sha
        self.assertEqual(sorted(sums), assets)
        self.path("win-installer").write_bytes(b"modified")
        with self.assertRaises(ReleaseError):
            release_page.finalize(self.stage, verify=True)

    def test_standalone_release_uses_only_tagged_download_urls(self):
        self.signed()
        files = release_page.finalize(self.stage, online=True)
        self.assertEqual(release_page.finalize(self.stage, online=True, verify=True), files)
        html = (self.stage / "index.html").read_text(encoding="utf-8")
        base = f"{RELEASES}/download/v{__version__}/"
        for target in release_page.REQUIRED - MANAGED:
            self.assertIn(f'href="{base}{self.path(target).name}"', html)
        self.assertIn(f'href="{base}{release_page.SUMS}"', html)
        with self.assertRaisesRegex(ValueError, "index.html"):
            release_page.finalize(self.stage, verify=True)

    def test_mismatch_between_appimage_and_update_is_rejected(self):
        self.path("linux-installer").write_bytes(b"same version, different content")
        self.signed()
        with self.assertRaisesRegex(ValueError, "AppImage"):
            release_page.finalize(self.stage)
        self.assertFalse((self.stage / "index.html").exists())

    def test_incomplete_release_is_rejected(self):
        self.path("linux").unlink()
        self.signed()
        with self.assertRaisesRegex(ValueError, "linux"):
            release_page.finalize(self.stage)

    def test_wrong_version_inside_windows_bundle(self):
        self.bundle("win", "0.0.1")
        self.signed()
        with self.assertRaisesRegex(ValueError, "внутри"):
            release_page.finalize(self.stage)
