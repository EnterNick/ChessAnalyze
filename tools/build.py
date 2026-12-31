"""Build the native desktop package or a portable Windows x64 folder from Linux."""

import argparse
import os
import runpy
import shutil
import subprocess
import sys
from hashlib import file_digest
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DIST = ROOT / "dist"
RUNTIME = ROOT / ".runtime" / "usr"
CURSOR = RUNTIME / "lib/x86_64-linux-gnu/libxcb-cursor.so.0"
NAME = "ChessAnalyze"
VERSION = runpy.run_path(str(ROOT / "chess_analyze/__init__.py"))["__version__"]
ENGINES = {
    "darwin": ("stockfish-macos-universal",
               "8eed61129d1493c5d1f2fd9323f0c54c47ac49319911fbde18c6b9c87e8b13c5"),
    "linux": ("stockfish-linux-x86-64-universal",
              "0f83d24cc46d2c66c60f16001af5444873bc112b7d028594513426894c12da19"),
    "win32": ("stockfish-windows-x86-64.exe",
              "55aa40c857de30b79dbe4f8e4c335ee2b23815cf2f100a6630d54761fcad3b85"),
}


def check_engine(directory: Path, platform: str):
    if platform not in ENGINES:
        raise SystemExit("Для этой платформы выберите движок в настройках готового приложения.")
    filename, expected = ENGINES[platform]
    if not all((directory / f).is_file() for f in (filename, "Copying.txt", "src/Makefile")):
        raise SystemExit("Нужна полная распакованная папка официального релиза Stockfish.")
    with (directory / filename).open("rb") as binary:
        if file_digest(binary, "sha256").hexdigest() != expected:
            raise SystemExit("Сборка Stockfish отличается от проверенной версии. См. docs/build.md.")


def notice_files():
    """Documents copied into every installer and archive, including the .app itself."""
    yield ROOT / "LICENSE", "LICENSE"
    yield ROOT / "docs/third-party.md", "third-party.md"
    for src in sorted((ROOT / "docs/notices").iterdir()):
        if src.is_file() and not src.is_symlink() and src.suffix in {".txt", ".md"}:
            yield src, "notices/" + src.name


def add_notices(target):
    for src, name in notice_files():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, path)


def windows_icon():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication, QIcon

    app = QGuiApplication.instance() or QGuiApplication([])
    icon = QIcon(str(ROOT / "chess_analyze/ui/images/logo.svg"))
    path = BUILD / "ChessAnalyze.ico"
    if not app or not icon.pixmap(128, 128).save(str(path), "ICO"):
        raise SystemExit("Не удалось создать значок для Windows.")
    return path


def native_package(destination=DIST):
    args = [sys.executable, "-m", "PyInstaller", "--name", NAME, "--onedir", "--windowed",
            "--specpath", "build", "--distpath", str(destination), "--log-level", "WARN", "--noupx",
            "--hidden-import", "PySide6.QtSvg", "--hidden-import", "_cffi_backend"]
    for folder in ("chess_analyze/data", "chess_analyze/ui"):
        args += ["--add-data", f"{ROOT / folder}:{folder}"]
    for package in ("chess", "pyinstaller", "PyNaCl", "cffi", "pycparser"):
        for item in distribution(package).files or ():
            if "/licenses/" in str(item) and item.locate().is_file():
                args += ["--add-data", f"{item.locate()}:notices/{package}"]
    for license_name in ("GPL-3", "LGPL-3"):
        path = Path("/usr/share/common-licenses", license_name)
        if path.is_file():
            args += ["--add-data", f"{path}:notices"]
    if sys.platform == "linux" and CURSOR.is_file():
        args += ["--add-binary", f"{CURSOR}:.",
                 "--add-data", f"{RUNTIME / 'share/doc/libxcb-cursor0/copyright'}:notices/xcb"]
    if sys.platform == "darwin":
        args += ["--osx-bundle-identifier", "local.chessanalyze.desktop"]
    if sys.platform == "win32":
        args += ["--icon", str(windows_icon())]
    subprocess.run([*args, str(ROOT / "main.py")], cwd=ROOT, check=True)
    target = destination / NAME
    return target.with_suffix(".app") if sys.platform == "darwin" else target


def mac_versions(version):
    """Info.plist uses a numeric release and an optional build suffix such as b1."""
    core, _, beta = version.partition("-beta.")
    if beta and not 1 <= int(beta) <= 255:
        raise ValueError("Для бета-сборки macOS нужен номер от 1 до 255.")
    return {"CFBundleShortVersionString": core, "CFBundleVersion": core + ("b" + beta if beta else "")}


def windows_resource(icon):
    # Windows requires four numeric components even for a SemVer prerelease.
    core, _, beta = VERSION.partition("-beta.")
    components = (*map(int, core.split(".")), int(beta or 0))
    version = ",".join(map(str, components))
    return f'''#include <winver.h>
1 ICON "{icon.name}"
1 VERSIONINFO
FILEVERSION {version}
PRODUCTVERSION {version}
FILEOS 0x40004
FILETYPE 1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904B0"
    BEGIN
      VALUE "FileDescription", "ChessAnalyze"
      VALUE "FileVersion", "{VERSION}"
      VALUE "ProductName", "ChessAnalyze"
      VALUE "ProductVersion", "{VERSION}"
      VALUE "OriginalFilename", "ChessAnalyze.exe"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
'''


def portable_windows(runtime: Path, destination=DIST):
    """Assemble a local Windows embeddable Python runtime with the GUI launcher."""
    target = destination / "ChessAnalyze-Windows-x64"
    if target.exists():
        raise SystemExit(f"Сначала перенесите предыдущий результат из {target}")
    for path in ("pythonw.exe", "python312.zip", "packages/PySide6", "packages/chess", "packages/shiboken6",
                 "packages/velopack/velopack.pyd", "packages/nacl", "packages/cffi"):
        if not (runtime / path).exists():
            raise SystemExit(f"В подготовленном окружении отсутствует {path}")
    compiler = "x86_64-w64-mingw32"
    resource = BUILD / "launcher.rc"
    resource.write_text(windows_resource(windows_icon()), encoding="ascii")
    subprocess.run([compiler + "-windres", "launcher.rc", "-O", "coff", "-o", "launcher.res"],
                   cwd=BUILD, check=True)
    subprocess.run([compiler + "-gcc", "-municode", "-mwindows", "-Os", "-Wall", "-Wextra",
                    "-Werror", str(ROOT / "tools/launcher.c"), "launcher.res", "-o", NAME + ".exe"],
                   cwd=BUILD, check=True)
    target.mkdir(parents=True)
    # Cross-installed Qt CLI wrappers point to the build host interpreter.
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "pyside6-*")
    shutil.copytree(runtime, target / "py", ignore=ignore)
    (target / "py/python312._pth").write_text("python312.zip\n.\npackages\n..\nimport site\n",
                                              encoding="ascii", newline="\r\n")
    shutil.copytree(ROOT / "chess_analyze", target / "chess_analyze", ignore=ignore)
    shutil.copy2(ROOT / "main.py", target)
    shutil.copy2(BUILD / (NAME + ".exe"), target)
    for name in ("GPL-3", "LGPL-3"):
        source = Path("/usr/share/common-licenses", name)
        if source.exists():
            shutil.copy2(source, target / (name + ".txt"))
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distpath", type=Path, default=DIST, help="directory for the completed build")
    parser.add_argument("--stockfish", type=Path, help="directory of a verified official Stockfish release")
    parser.add_argument("--portable-windows", type=Path, metavar="PYTHON_DIR",
                        help="build a Windows x64 folder on Linux with MinGW and a prepared runtime")
    args = parser.parse_args()
    if args.stockfish:
        check_engine(args.stockfish, "win32" if args.portable_windows else sys.platform)
    BUILD.mkdir(exist_ok=True)
    target = (portable_windows(args.portable_windows, args.distpath) if args.portable_windows
              else native_package(args.distpath.resolve()))
    if args.stockfish:
        engine_root = target / "Contents/MacOS" if target.suffix == ".app" else target
        shutil.copytree(args.stockfish, engine_root / "stockfish")
    add_notices(target / "Contents/Resources" if target.suffix == ".app" else target)
    if target.suffix != ".app":
        shutil.copy2(ROOT / "docs/start.txt", target / "Start.txt")
    print("Сборка готова", target)


if __name__ == "__main__":
    main()
