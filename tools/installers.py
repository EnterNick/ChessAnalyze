"""Package the verified desktop folders. No upload or changes to a live installation."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build import DIST, ROOT, VERSION

sys.path.insert(0, str(ROOT))
from chess_analyze.releases import PRODUCT, package_name
from tools.package import verify_bundle

BUNDLE = {"linux": "ChessAnalyze", "win": "ChessAnalyze-Windows-x64", "osx": "ChessAnalyze-macOS"}
FORMATS = {"linux": "*.AppImage", "win": "*Setup.exe", "osx": "*.pkg"}


def save_icon(path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication, QIcon
    app = QGuiApplication.instance() or QGuiApplication([])
    icon = QIcon(str(ROOT / "chess_analyze/ui/images/logo.svg"))
    if not app or not icon.pixmap(256, 256).save(str(path)):
        raise ValueError("Не удалось создать значок установщика.")


def deliver(source, target):
    if target.exists():
        raise FileExistsError(target)
    source.rename(target)
    print("Готово", target, flush=True)


def velopack(folder, destination, os_name, vpk):
    if os_name == "osx" and sys.platform != "darwin":
        raise ValueError("Установщик Velopack для macOS собирается на Mac.")
    pattern = FORMATS[os_name]
    filename = package_name(os_name + "-installer", VERSION)
    package = package_name(os_name, VERSION)
    if (destination / package).exists() or (destination / filename).exists():
        raise ValueError("Выберите отдельный каталог для нового выпуска.")
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        work = Path(tmp)
        extras = []
        if os_name == "linux":
            icon = work / "ChessAnalyze.png"
            save_icon(icon)
            extras = ["--icon", str(icon), "--categories", "Game;BoardGame;"]
        elif os_name == "win":
            icon = work / "ChessAnalyze.ico"
            save_icon(icon)
            extras = ["--icon", str(icon), "--noPortable", "--shortcuts", "StartMenuRoot"]
        else:
            extras = ["--noPortable", "--bundleId", "local.chessanalyze.desktop"]
        args = [vpk, f"[{os_name}]", "pack", "-x", "-y", "--skip-updates",
                "--packId", PRODUCT, "--packTitle", "ChessAnalyze", "--packAuthors", "EnterNick",
                "--packVersion", VERSION, "--packDir", str(folder), "--outputDir", str(work),
                "--mainExe", "ChessAnalyze" + (".exe" if os_name == "win" else ""),
                "--delta", "None", *extras]
        if os_name != "osx":
            args += ["--runtime", os_name + "-x64"]
        subprocess.run(args, check=True)
        feed = json.loads((work / f"releases.{os_name}.json").read_bytes())
        [asset] = feed["Assets"]
        with (work / package).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if (asset["FileName"] != package or asset["PackageId"] != PRODUCT or asset["Type"] != "Full"
                or asset["Version"] != VERSION or asset["SHA256"].lower() != digest):
            raise ValueError("Некорректный результат сборки Velopack.")
        [installer] = work.glob(pattern)
        deliver(installer, destination / filename)
        deliver(work / package, destination / package)


def debian(folder, destination):
    name = package_name("deb", VERSION)
    if (destination / name).exists():
        raise FileExistsError(destination / name)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        root = Path(tmp) / "ubuntu"
        app = root / "opt/chessanalyze"
        shutil.copytree(folder, app, symlinks=True)
        (app / ".deb-install").touch()
        apps = root / "usr/share/applications"
        icons = root / "usr/share/icons/hicolor/scalable/apps"
        commands = root / "usr/bin"
        for path in (apps, icons, commands, root / "DEBIAN"):
            path.mkdir(parents=True)
        shutil.copy2(ROOT / "chess_analyze/ui/images/logo.svg", icons / "chessanalyze.svg")
        (commands / "chessanalyze").symlink_to("../../opt/chessanalyze/ChessAnalyze")
        launcher = apps / "chessanalyze.desktop"
        launcher.write_text("""[Desktop Entry]
Type=Application
Name=ChessAnalyze
Comment=Review completed chess games with Stockfish
Comment[ru]=Локальный разбор шахматных партий со Stockfish
TryExec=/usr/bin/chessanalyze
Exec=/usr/bin/chessanalyze %f
Terminal=false
Icon=chessanalyze
Categories=Game;BoardGame;
MimeType=application/vnd.chess-pgn;
""", encoding="utf-8")
        subprocess.run(["desktop-file-validate", str(launcher)], check=True)
        size = sum((p.stat().st_size + 1023) // 1024 for p in app.rglob("*") if not p.is_symlink())
        (root / "DEBIAN/control").write_text(f"""Package: chessanalyze
Version: {VERSION.replace("-beta.", "~beta.")}
Architecture: amd64
Section: games
Priority: optional
Installed-Size: {size}
Maintainer: EnterNick <151045256+EnterNick@users.noreply.github.com>
Homepage: https://github.com/EnterNick/ChessAnalyze
Depends: libc6 (>= 2.39), libstdc++6, libgl1, libegl1, libglib2.0-0t64, libx11-6,
 libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0,
 libxcb-randr0, libxcb-xinerama0, libxcb-render-util0, libfontconfig1, libdbus-1-3, ca-certificates
Description: Offline chess game analysis with a bundled Stockfish engine
 Review completed games from Chess.com, Lichess and PGN files.
""", encoding="utf-8")
        subprocess.run(["dpkg-deb", "--root-owner-group", "--threads-max=4", "-Zxz", "-z5",
                        "--build", str(root), str(Path(tmp) / name)], check=True)
        deliver(Path(tmp) / name, destination / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distpath", type=Path, default=DIST)
    parser.add_argument("--vpk", default="vpk")
    parser.add_argument("targets", nargs="+", choices=["linux", "win", "osx", "deb", "dmg"])
    args = parser.parse_args()
    destination = args.distpath.resolve()
    for target in args.targets:
        system = {"deb": "linux", "dmg": "osx"}.get(target, target)
        folder = destination / BUNDLE[system]
        if system == "osx" and (destination / "ChessAnalyze.app").exists():
            folder = destination / "ChessAnalyze.app"
        else:
            verify_bundle(folder, {"win": "win32", "linux": "linux", "osx": "darwin"}[system])
            if system == "osx":
                folder = folder / "ChessAnalyze.app"
        if target == "deb":
            debian(folder, destination)
        elif target == "dmg":
            from mac_image import make_dmg
            make_dmg(folder, destination / package_name("dmg", VERSION))
        else:
            velopack(folder, destination, system, args.vpk)


if __name__ == "__main__":
    main()
