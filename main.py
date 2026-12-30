# SPDX-License-Identifier: GPL-3.0-only
"""Launch the ChessAnalyze desktop application."""

import argparse
import sqlite3
import sys
from pathlib import Path

if __name__ == "__main__":
    from chess_analyze.lifecycle import startup
    startup()

from PySide6.QtCore import QCoreApplication, QEvent, QStandardPaths, QUrl
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle

from chess_analyze import __version__
from chess_analyze.desktop import Desktop
from chess_analyze.libraries import FILENAME, Libraries, Preferences, open_library

ROOT = Path(__file__).resolve().parent
UI = ROOT / "chess_analyze" / "ui"


def linux_dependencies():
    # Keep the optional local X11 support library private to this process.
    library = ROOT / ".runtime/usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0"
    if sys.platform == "linux" and library.is_file():
        import ctypes
        try:
            ctypes.CDLL("libxcb-cursor.so.0")
        except OSError:
            ctypes.CDLL(str(library))


class Application(QGuiApplication):
    desktop = None
    pending = None

    def event(self, event):
        if event.type() == QEvent.Type.FileOpen and event.url().isLocalFile():
            if self.desktop is not None:
                self.desktop.importFile(event.url())
            else:
                self.pending = event.url()
            return True
        return super().event(event)


def application():
    linux_dependencies()
    app = Application([sys.argv[0]])
    app.setApplicationName("ChessAnalyze")
    app.setApplicationVersion(__version__)
    for font in sorted((ROOT / "chess_analyze/data/fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont("Noto Sans"))
    app.setWindowIcon(QIcon(str(UI / "images" / "logo.svg")))
    QQuickStyle.setStyle("Basic")
    return app


def create_window(directory: Path, *, locations=None, allow_new=True, onboarding=False
                  ) -> tuple[Desktop, QQmlApplicationEngine, QQuickWindow]:
    fresh = not (directory / FILENAME).exists()
    library = open_library(directory, allow_new=allow_new)
    try:
        desktop = Desktop(library, locations=locations, welcome=onboarding and fresh)
    except Exception:
        library.close()
        raise
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"desk": desktop})
    engine.load(QUrl.fromLocalFile(str(UI / "Main.qml")))
    if not engine.rootObjects():
        desktop.close()
        raise RuntimeError("Не удалось открыть интерфейс.")
    return desktop, engine, engine.rootObjects()[0]


def open_error(directory: Path, error: Exception, locations=None) -> QQmlApplicationEngine:
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({
        "diagnostic": str(error), "locations": locations,
        "location": str(directory.absolute() / "library.sqlite3"),
        "folder": QUrl.fromLocalFile(str(directory.absolute())) if directory.is_dir() else QUrl(),
    })
    engine.load(QUrl.fromLocalFile(str(UI / "StartupError.qml")))
    return engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pgn", type=Path, nargs="?", help="файл с завершёнными партиями")
    parser.add_argument("--data-dir", type=Path, help="каталог локальной библиотеки")
    args = parser.parse_args()
    app = application()
    standard = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    config = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))
    explicit = bool(args.data_dir)
    directory = args.data_dir.resolve() if explicit else standard
    prefs_path = (directory if explicit else config) / "desktop.json"
    problem = None
    try:
        prefs = Preferences(prefs_path)
    except (OSError, ValueError) as exc:
        prefs = Preferences(None)
        prefs.path = prefs_path
        problem = exc
    selected = None if explicit else prefs.values.get("directory")
    if selected and isinstance(selected, str) and Path(selected).is_absolute():
        directory = Path(selected)
    allow_new = not selected and not problem
    if args.pgn:
        app.pending = QUrl.fromLocalFile(str(args.pgn.resolve()))
    while True:
        locations = Libraries(directory, prefs, standard=directory if explicit else standard, explicit=explicit)
        desktop = None
        try:
            if problem is not None:
                raise problem
            desktop, engine, window = create_window(directory, locations=locations, allow_new=allow_new,
                                                     onboarding=app.pending is None)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as error:
            problem = None
            engine = open_error(directory, error, locations)
            if not engine.rootObjects():
                return 3
            window = engine.rootObjects()[0]
        if desktop:
            app.desktop = desktop
            try:
                locations.attach(desktop)
            except OSError:
                desktop.notice.emit("Не удалось запомнить папку. Проверьте права на запись.", True)
            if app.pending:
                desktop.importFile(app.pending)
                app.pending = None
            desktop.start_services()
            desktop.updates.requested.connect(window.close)

        def switch(window=window, locations=locations):
            if not window.close():
                locations.next_directory = None

        locations.requested.connect(switch)
        code = app.exec()
        app.desktop = None
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if desktop:
            installer = desktop.updates.installation
            try:
                desktop.close()
                if installer and desktop.updates.phase == "restarting":
                    installer.restart(["--data-dir", str(directory)] if explicit else [])
            except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
                problem = ValueError(f"Не удалось завершить переход. {exc}")
                allow_new = False
                continue
        if not locations.next_directory:
            return code if desktop else 3
        directory = locations.next_directory
        allow_new = False


if __name__ == "__main__":
    sys.exit(main())
