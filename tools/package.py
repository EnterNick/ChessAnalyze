"""Create local release archives from prepared packages, never from a live library."""

import argparse
import tarfile
import tempfile
import zipfile
from hashlib import file_digest
from pathlib import Path

from build import DIST, ROOT, VERSION, check_engine, notice_files

PREFIX = f"ChessAnalyze-{VERSION}"
BUNDLES = {
    "Linux-x86_64.tar.gz": ("ChessAnalyze", "linux"),
    "Windows-x64.zip": ("ChessAnalyze-Windows-x64", "win32"),
    "macOS-test.tar.gz": ("ChessAnalyze-macOS", "darwin"),
}


def source_files():
    for name in (".gitignore", "LICENSE", "main.py", "README.md", "requirements.txt", "requirements-build.txt",
                 "run.sh", "run.cmd", "Build.command", "build.cmd"):
        yield ROOT / name
    for folder in ("chess_analyze", "tests", "docs", "tools", "examples"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts and (
                    path.suffix in {".qml", ".py", ".md", ".txt", ".svg", ".png", ".c", ".ttf"} or
                    path.name in {"qmldir", "demo.pgn", "demo.json", "fools-mate.pgn", "openings.tsv",
                                  "release.pub", "download.html", "ux-1.5.html", "ux-1.6.html", "ux-1.7.html", "ux-1.8.html",
                                  "lichess-k5TxuPeu.json", "grading-1.7.json", "facts-1.8.json"}):
                yield path


def verify_bundle(folder, system):
    resources = folder / "ChessAnalyze.app/Contents/Resources/app" if system == "darwin" else folder
    check_engine(resources / "stockfish", system)
    notices = resources.parent if system == "darwin" else folder
    for source, name in notice_files():
        if (notices / name).read_bytes() != source.read_bytes():
            raise ValueError(f"{folder} содержит другую версию {name}")
    if (folder / "Start.txt").read_bytes() != (ROOT / "docs/start.txt").read_bytes():
        raise ValueError(f"{folder} содержит другую версию Start.txt")
    if system == "linux":
        resources = folder / "_internal"
    for src in source_files():
        local = src.relative_to(ROOT)
        if local.parts[0] not in {"chess_analyze", "main.py"} or (system == "linux" and src.suffix == ".py"):
            continue
        if (resources / local).read_bytes() != src.read_bytes():
            raise ValueError(f"Файлы сборки отличаются от текущих исходников. Проверьте {local}")
    for path in folder.rglob("*"):
        if (".sqlite" in path.name or "__pycache__" in path.parts or
                path.suffix.lower() in {".pyc", ".key", ".pfx", ".p12", ".log"} or
                path.name in {".env", "desktop.json", "updates.json", "updates.json.sig"} or
                (path.parent.name == "bin" and path.name.startswith("pyside6-")) or
                (path.is_symlink() and (not path.exists() or not path.resolve().is_relative_to(folder)))):
            raise ValueError(f"Проверьте содержимое пакета. Лишний файл или внешняя ссылка {path}")


def portable_info(item):
    item.uid = item.gid = 0
    item.uname = item.gname = ""
    return item


def write_package(target, folder):
    if target.suffix == ".zip":
        with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
            if folder is None:
                for path in source_files():
                    archive.write(path, Path(PREFIX) / path.relative_to(ROOT))
            else:
                for path in sorted(folder.rglob("*")):
                    archive.write(path, path.relative_to(folder.parent))
    else:
        with tarfile.open(target, "x:gz", compresslevel=5, dereference=False) as archive:
            archive.add(folder, arcname=folder.name, filter=portable_info)


def package(destination, source_only):
    destination.mkdir(parents=True, exist_ok=True)
    jobs = {}
    if not source_only:
        for suffix, (name, system) in BUNDLES.items():
            folder = destination / name
            verify_bundle(folder, system)
            jobs[f"{PREFIX}-{suffix}"] = folder
    jobs[f"{PREFIX}-source.zip"] = None
    sums = destination / "SHA256SUMS"
    previous = sums.read_text(encoding="utf-8").splitlines() if sums.exists() else []
    for name in jobs:
        if (destination / name).exists() or any(line.endswith("  " + name) for line in previous):
            raise FileExistsError(f"Уже есть {name}. Выберите новый каталог для сборки.")
    with tempfile.TemporaryDirectory(dir=destination) as stage:
        for name, folder in jobs.items():
            target = Path(stage) / name
            write_package(target, folder)
            with target.open("rb") as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            previous.append(f"{digest}  {name}")
            print(previous[-1], flush=True)
        for name in jobs:
            (Path(stage) / name).rename(destination / name)
        manifest = Path(stage) / "SHA256SUMS"
        manifest.write_text("\n".join(previous) + "\n", encoding="utf-8", newline="\n")
        manifest.replace(sums)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distpath", type=Path, default=DIST, help="directory with prepared packages")
    parser.add_argument("--source-only", action="store_true", help="zip only the source and documentation")
    args = parser.parse_args()
    package(args.distpath.resolve(), args.source_only)
