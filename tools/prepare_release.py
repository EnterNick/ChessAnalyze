"""Build the complete unsigned pilot set on Ubuntu x86-64, using only local inputs."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from build import ROOT, VERSION, check_engine

sys.path.insert(0, str(ROOT))
from tools.ubuntu_notices import ubuntu_notices

RUNTIME = ROOT / ".runtime"
BIN = RUNTIME / "packaging/bin"
COMMANDS = ("x86_64-w64-mingw32-gcc", "x86_64-w64-mingw32-windres", "dpkg-deb",
            "desktop-file-validate", "dpkg-query", "mksquashfs", "xorriso", "dmg", "dmg2img", "vpk")


def preflight():
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise SystemExit("Для полной кросс-сборки используйте Ubuntu 24.04 x86-64. См. docs/build.md.")
    if not (ROOT / "docs/start.txt").read_text(encoding="utf-8").startswith(f"ChessAnalyze {VERSION} "):
        raise SystemExit("Обновите номер выпуска в docs/start.txt.")
    os.environ["PATH"] = str(BIN) + os.pathsep + os.environ.get("PATH", os.defpath)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    if missing := [name for name in COMMANDS if not shutil.which(name)]:
        raise SystemExit("Не найдены программы сборки: " + ", ".join(missing))
    help_text = subprocess.check_output(["vpk", "-h"], text=True)
    if f"Velopack CLI {version('velopack')}," not in help_text:
        raise SystemExit("Используйте одну версию vpk и библиотеки velopack.")
    for name in ("PyInstaller", "PySide6-Essentials", "PyNaCl", "velopack"):
        print(name, version(name))
    for system, prefix in (("linux", ""), ("win32", "win"), ("darwin", "apple")):
        check_engine(RUNTIME / prefix / "stockfish", system)
    for name in ("win/py/pythonw.exe", "apple/x86_64/python/bin/python3.12",
                 "apple/aarch64/python/bin/python3.12", "apple/packages/PySide6"):
        if not (RUNTIME / name).exists():
            raise SystemExit("Не найден ресурс сборки " + name)
    print("Проверены инструменты и три сборки Stockfish.", flush=True)


def build(destination):
    destination.mkdir(parents=True, exist_ok=False)

    def run(script, *args):
        subprocess.run([sys.executable, "-B", ROOT / "tools" / script, "--distpath", destination, *args],
                       cwd=ROOT, check=True)

    run("build.py", "--stockfish", RUNTIME / "stockfish")
    ubuntu_notices(ROOT / "build/ChessAnalyze/COLLECT-00.toc", destination / "ChessAnalyze/notices/ubuntu")
    run("build.py", "--portable-windows", RUNTIME / "win/py", "--stockfish", RUNTIME / "win/stockfish")
    run("build_macos.py", RUNTIME / "apple")
    run("installers.py", "linux", "win", "deb", "dmg")
    run("package.py")
    print("Собрано без подписи выпуска и публикации.", destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check dependencies without building")
    parser.add_argument("--distpath", type=Path, default=ROOT / "build/releases" / ("v" + VERSION))
    args = parser.parse_args()
    preflight()
    if not args.check:
        build(args.distpath.resolve())


if __name__ == "__main__":
    main()
