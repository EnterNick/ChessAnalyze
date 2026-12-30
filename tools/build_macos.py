"""Assemble an unsigned local macOS bundle from previously verified resources.

'inputs' contains the two extracted CPython archives, the prepared 'packages'
directory and the full official macOS Stockfish release. See docs/build.md.
"""

import argparse
import os
import plistlib
import shutil
from pathlib import Path

from build import DIST, ROOT, VERSION, add_notices, check_engine

STARTUP = """#!/bin/sh
set -eu
resources="$(cd "$(dirname "$0")/../Resources" && pwd)"
case "$(/usr/bin/uname -m)" in
    arm64) cpu=aarch64 ;;
    x86_64) cpu=x86_64 ;;
    *) exit 1 ;;
esac
export SSL_CERT_FILE="$resources/app/certifi/cacert.pem"
export QT_PLUGIN_PATH="$resources/app/PySide6/Qt/plugins"
export QML_IMPORT_PATH="$resources/app/PySide6/Qt/qml"
exec "$resources/$cpu/bin/python3.12" -s -E -B "$resources/app/main.py" "$@"
"""


def assemble(inputs: Path, destination=DIST):
    check_engine(inputs / "stockfish", "darwin")
    for filename in ("x86_64/python/bin/python3.12", "aarch64/python/bin/python3.12",
                     "packages/PySide6/Qt/plugins/platforms/libqcocoa.dylib",
                     "packages/shiboken6", "packages/chess", "packages/nacl",
                     "aarch64/python/lib/python3.12/site-packages/velopack",
                     "x86_64/python/lib/python3.12/site-packages/velopack", "packages/certifi/cacert.pem"):
        if not (inputs / filename).exists():
            raise SystemExit(f"Отсутствует {filename}")
    target = destination / "ChessAnalyze-macOS" / "ChessAnalyze.app"
    if target.exists():
        raise SystemExit(f"Перенесите предыдущий результат из {target}")
    resources = target / "Contents" / "Resources"
    binaries = target / "Contents" / "MacOS"
    binaries.mkdir(parents=True)
    resources.mkdir()
    add_notices(resources)
    plist = {
        "CFBundleName": "ChessAnalyze", "CFBundleDisplayName": "ChessAnalyze",
        "CFBundleIdentifier": "local.chessanalyze.desktop", "CFBundleExecutable": "ChessAnalyze",
        "CFBundlePackageType": "APPL", "CFBundleIconFile": "ChessAnalyze.icns",
        "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
        "CFBundleDevelopmentRegion": "ru", "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
        "CFBundleDocumentTypes": [{"CFBundleTypeName": "Portable Game Notation",
                                   "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
                                   "CFBundleTypeExtensions": ["pgn"],
                                   "CFBundleTypeMIMETypes": ["application/vnd.chess-pgn"]}],
    }
    (target / "Contents/Info.plist").write_bytes(plistlib.dumps(plist))
    start = binaries / "ChessAnalyze"
    start.write_text(STARTUP, encoding="utf-8", newline="\n")
    start.chmod(0o755)
    for arch in ("aarch64", "x86_64"):
        shutil.copytree(inputs / arch / "python", resources / arch, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    app = resources / "app"
    # The Essentials wheel also ships plugins for optional Qt Add-ons.
    unused = shutil.ignore_patterns("__pycache__", "*.pyc", "pyside6-*", "VirtualKeyboard", "Scene2D",
                                    "Scene3D", "StateMachine", "Pdf",
                                    "designer", "sqldrivers", "qmltooling", "libqpdf.dylib",
                                    "libqtvirtualkeyboardplugin.dylib")
    shutil.copytree(inputs / "packages", app, symlinks=True, ignore=unused)
    shutil.copytree(inputs / "stockfish", app / "stockfish")
    shutil.copytree(ROOT / "chess_analyze", app / "chess_analyze",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(ROOT / "main.py", app)
    shutil.copy2(ROOT / "docs/start.txt", target.parent / "Start.txt")
    for license_name in ("GPL-3", "LGPL-3"):
        path = Path("/usr/share/common-licenses", license_name)
        if path.is_file():
            shutil.copy2(path, resources / (license_name + ".txt"))

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication, QIcon
    qt = QGuiApplication.instance() or QGuiApplication([])
    icon = QIcon(str(ROOT / "chess_analyze/ui/images/logo.svg"))
    if not qt or not icon.pixmap(512, 512).save(str(resources / "ChessAnalyze.icns"), "ICNS"):
        raise SystemExit("Не удалось создать значок приложения.")
    print("Тестовый комплект для macOS", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--distpath", type=Path, default=DIST)
    args = parser.parse_args()
    assemble(args.inputs, args.distpath)
