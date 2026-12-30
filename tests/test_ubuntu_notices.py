"""Exercise package attribution without dpkg or a particular host OS."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ubuntu_notices as notices


class UbuntuNoticesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "notices"
        self.toc = self.root / "COLLECT-00.toc"

    def test_empty_collection_does_not_query_installed_packages(self):
        self.toc.write_text(repr(([("style", "/usr/lib/theme", "DATA")],)), encoding="utf-8")
        with patch.object(notices, "query") as query, self.assertRaises(ValueError):
            notices.ubuntu_notices(self.toc, self.output)
        query.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_missing_ownership_is_rejected(self):
        with patch.object(notices, "ubuntu_libraries", return_value={self.root / "missing.so"}), \
                patch.object(notices, "query", return_value=[]), self.assertRaises(ValueError):
            notices.ubuntu_notices(self.toc, self.output)
        self.assertFalse(self.output.exists())

    def test_names_and_source_versions_without_host_paths(self):
        notice = self.root / "doc/libexample/copyright"
        notice.parent.mkdir(parents=True)
        notice.write_bytes(b"Example notice")
        common = self.root / "common-licenses"
        common.mkdir()
        (common / "MIT").write_bytes(b"Example license")
        libs = {self.root / "libfoo.so", self.root / "libbar.so"}
        owners = [f"libexample:amd64: {path}" for path in libs]
        metadata = ["libexample:amd64\texample\t1:2.1+ubuntu1"]
        with patch.object(notices, "ubuntu_libraries", return_value=libs), \
                patch.object(notices, "query", side_effect=[owners, metadata]), \
                patch.object(notices, "SHARE", self.root):
            notices.ubuntu_notices(self.toc, self.output)
        table = (self.output / "sources.tsv").read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), table)
        self.assertEqual(len(table.splitlines()), 3)
        self.assertEqual(table.count("https://launchpad.net/ubuntu/+source/example/1:2.1+ubuntu1"), 2)
        self.assertEqual((self.output / "libexample.txt").read_bytes(), notice.read_bytes())
        self.assertEqual((self.output / "common-licenses/MIT").read_bytes(), b"Example license")
