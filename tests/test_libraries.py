"""Checks for profile hand-off, data recovery, engine selection and first use."""

import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QUrl
from test_desktop import PGN, DesktopCase, tick
from test_variations import GAME, entry

from chess_analyze.libraries import (
    FILENAME,
    Libraries,
    Preferences,
    details,
    open_library,
    restore,
)
from chess_analyze.library import SCHEMA_VERSION, Library
from chess_analyze.menu import MenuEntry, command
from chess_analyze.runner import Runner
from main import create_window, open_error


class LibrarySafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "Мои партии"
        self.path = self.folder / FILENAME
        self.prefs = Preferences(self.root / "profile" / "desktop.json")
        with closing(open_library(self.folder, allow_new=True)) as lib:
            lib.add_game(entry(GAME))
            lib.change(engine="foo", categories=False)
            self.snapshot = lib.backup()

    def test_existing_legacy_wal_and_concurrent_windows_block(self):
        with closing(Library(self.path)) as old:
            self.assertEqual(len(old.list_games()), 1)
            with self.assertRaisesRegex(ValueError, "уже открыта"):
                open_library(self.folder)
        with closing(open_library(self.folder)) as first:
            with self.assertRaisesRegex(ValueError, "уже открыта"):
                open_library(self.folder)
            self.assertEqual(len(first.list_games()), 1)
        with closing(open_library(self.folder)) as again:
            self.assertEqual(len(again.list_games()), 1)

    def test_missing_damaged_unrelated_and_future_refuse_empty_creation(self):
        other = self.root / "не существует"
        with self.assertRaises(ValueError):
            open_library(other)
        self.assertFalse(other.exists())
        for data in (b"", b"not a database"):
            self.path.write_bytes(data)
            with self.assertRaises((ValueError, sqlite3.Error)):
                open_library(self.folder, allow_new=True)
            self.assertEqual(self.path.read_bytes(), data)
        self.path.unlink()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE unrelated(a INTEGER)")
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            open_library(self.folder, allow_new=True)
        self.assertEqual(original, self.path.read_bytes())
        with closing(sqlite3.connect(self.snapshot)) as db:
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
        with self.assertRaisesRegex(ValueError, "более новой"):
            restore(self.snapshot, self.root)

    def test_restore_preserves_source_snapshots_and_newer_changes(self):
        with closing(open_library(self.folder)) as lib:
            lib.add_game(entry(PGN))
            self.assertEqual(len(lib.list_games()), 2)
        original, snapshot = self.path.read_bytes(), self.snapshot.read_bytes()
        info = details(self.snapshot, snapshot=True)
        self.assertEqual(info["games"], 1)
        recovered = restore(self.snapshot, self.root)
        self.assertNotEqual(recovered, restore(self.snapshot, self.root))
        with closing(open_library(recovered)) as lib:
            self.assertEqual(len(lib.list_games()), 1)
            self.assertFalse(lib.setting("categories"))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.snapshot.read_bytes(), snapshot)
        self.assertFalse(Path(str(self.snapshot) + "-wal").exists())

    def test_wal_sidecar_and_failed_copy_never_replace_existing_data(self):
        sidecar = Path(str(self.snapshot) + "-wal")
        sidecar.touch()
        with self.assertRaises(ValueError):
            restore(self.snapshot, self.root)
        sidecar.unlink()
        before = set(self.root.iterdir())
        with patch("chess_analyze.libraries.copy_database", side_effect=OSError()), self.assertRaises(OSError):
            restore(self.snapshot, self.root)
        self.assertEqual(set(self.root.iterdir()), before)
        with patch("shutil.disk_usage", return_value=Mock(free=0)), self.assertRaises(ValueError):
            restore(self.snapshot, self.root)

    def test_remember_only_opened_folders_and_explicit_override(self):
        workspace = Libraries(self.folder, self.prefs)
        workspace.attach(Mock())
        second = restore(self.snapshot, self.root)
        Libraries(second, self.prefs, explicit=True).attach(Mock())
        self.assertEqual(Preferences(self.prefs.path).values["directory"], str(self.folder))
        Libraries(second, self.prefs).attach(Mock())
        data = Preferences(self.prefs.path).values
        self.assertEqual(data["directory"], str(second))
        self.assertEqual(data["recent"], [str(second), str(self.folder)])

    def test_bundled_path_follows_new_program_even_if_old_one_exists(self):
        old = self.root / "old" / "stockfish" / "stockfish-linux-x86-64-universal"
        old.parent.mkdir(parents=True)
        old.touch()
        with closing(open_library(self.folder)) as lib, patch("chess_analyze.runner.bundled_engine", return_value="new"):
            lib.change(engine=str(old))
            runner = Runner(lib, preferences=self.prefs)
            self.assertEqual(runner.path, "new")
            self.assertEqual(runner.task_path(str(old)), "new")
            lib.change(engine=str(old), engine_kind="custom")
            self.prefs.change(trustedEngine=str(old))
            custom = Runner(lib, preferences=self.prefs)
            self.assertEqual(custom.path, str(old))
            self.assertEqual(custom.task_path(str(old)), str(old))

    @unittest.skipUnless(sys.platform == "linux", "AppImage")
    def test_menu_entry_tracks_appimage_path_and_does_not_replace_other_apps(self):
        image = self.root / "Мои шахматы 100%.AppImage"
        image.touch(mode=0o700)
        entry = MenuEntry(self.root, image)
        self.assertIn("100%%", command(image))
        with self.assertRaises(ValueError):
            command(self.root / "bad\nName=other")
        with patch("chess_analyze.menu.QProcess.startDetached"):
            entry.change("add")
            self.assertEqual(entry.action(), "remove")
            self.assertIn(command(image), entry.launcher.read_text())
            self.assertTrue(entry.icon.is_file())
            entry.image = image.rename(self.root / "Новая папка с игрой.AppImage")
            self.assertEqual(entry.action(), "move")
            entry.change("move")
            self.assertIn(command(entry.image), entry.launcher.read_text())
            entry.change("remove")
            self.assertFalse(entry.icon.exists())
            self.assertFalse(entry.launcher.exists())
            entry.launcher.write_text("Another application")
            with self.assertRaises(ValueError):
                entry.change("add")
            self.assertEqual(entry.launcher.read_text(), "Another application")

    def test_imported_untrusted_custom_engine_needs_confirmation(self):
        with closing(open_library(self.folder)) as lib:
            runner = Runner(lib, preferences=self.prefs)
            self.assertFalse(runner.path)
            self.assertEqual(runner.pending_path, "foo")
            with self.assertRaises(ValueError):
                runner.task_path("foo")
            self.prefs.change(trustedEngine="foo")
            self.assertEqual(Runner(lib, preferences=self.prefs).path, "foo")


class FirstRunTests(DesktopCase):
    def launch(self):
        self.desk, self.engine, self.window = create_window(self.directory, onboarding=True)
        self.notes = []
        self.window.resize(1300, 780)
        self.window.requestActivate()
        tick(80)

    def test_first_demo_and_later_return_without_onboarding(self):
        self.window.resize(450, 475)
        tick(70)
        self.click("firstAutomatic")
        self.assertTrue(self.desk.updates.state["automatic"])
        self.click("firstDemoCompact")
        self.assertEqual(self.desk.position["ply"], 10)
        self.shutdown()
        self.launch()
        self.assertFalse(self.desk.welcome)
        self.assertEqual(self.desk.position["ply"], 10)
        self.assertTrue(self.desk.updates.state["automatic"])

    def test_first_search_reuses_archive_flow(self):
        nick = self.item("firstNickname")
        nick.setProperty("text", "alexa")
        with patch.object(self.desk.shelf, "_request") as fetch:
            self.key(Qt.Key_Return)
            self.assertEqual(self.desk.shelf.name, "alexa")
            self.assertEqual(self.desk.shelf.site, "chess")
            fetch.assert_called_once()

    def test_inspect_change_folder_and_restore_without_touching_original(self):
        self.click("firstDemo")
        self.desk.importText(GAME)
        self.click("settingsOpen")
        self.click("backup")
        self.click("manageLibraries")
        self.click("recentBackup0")
        manager = self.desk.locations
        self.assertEqual(manager.state["preview"]["games"], 1)
        self.click("libraryConfirm")
        self.assertNotEqual(manager.next_directory, self.directory)
        self.assertEqual(details(manager.next_directory / FILENAME)["games"], 1)
        self.assertTrue((self.directory / FILENAME).exists())
        manager.inspect(QUrl.fromLocalFile(str(manager.next_directory)), False)
        self.assertEqual(manager.state["preview"]["games"], 1)
        manager.inspect(QUrl.fromLocalFile(str(self.directory)), False)
        self.assertTrue(manager.state["error"])

    def test_error_screen_recovery_keeps_damaged_database(self):
        broken = self.directory / "не открывается"
        broken.mkdir()
        (broken / FILENAME).write_bytes(b"corrupt")
        snapshot = self.desk.library.backup()
        locations = Libraries(broken, self.desk.locations.preferences)
        engine = open_error(broken, ValueError("Повреждение"), locations)
        try:
            tick(70)
            self.assertTrue(engine.rootObjects()[0].isVisible())
            locations.inspect(QUrl.fromLocalFile(str(snapshot)), True)
            locations.confirm()
            self.assertTrue((locations.next_directory / FILENAME).is_file())
            self.assertEqual((broken / FILENAME).read_bytes(), b"corrupt")
        finally:
            engine.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
