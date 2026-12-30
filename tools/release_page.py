"""Build the local or public download page and verify signed packages and checksums."""

import argparse
import base64
import hashlib
import html
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chess_analyze import __version__
from chess_analyze.delivery import local_release, verify_package
from chess_analyze.library import SCHEMA_VERSION
from chess_analyze.localfiles import atomic_file
from chess_analyze.releases import MANAGED, PRODUCT, PUBLIC_KEY, RELEASES

SYSTEMS = ("win-installer", "linux-installer", "deb", "dmg")
ARCHIVES = ("win-archive", "linux-archive", "osx-archive", "source")
REQUIRED = {"win", "linux", *SYSTEMS, *ARCHIVES}
TEMPLATE = Path(__file__).with_name("download.html")
SUMS = f"ChessAnalyze-{__version__}-SHA256SUMS"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_bundle(directory, item, packages):
    with zipfile.ZipFile(directory / item.filename) as package:
        info = package.getinfo(PRODUCT + ".nuspec")
        if info.file_size > 65536 or package.testzip():
            raise ValueError(f"Повреждён пакет {item.filename}")
        metadata = ET.fromstring(package.read(info)).find("{*}metadata")
        expected = {"id": PRODUCT, "version": item.version, "channel": item.target}
        if metadata is None or any(metadata.findtext("{*}" + field) != value for field, value in expected.items()):
            raise ValueError(f"Неверные данные внутри {item.filename}")
        if item.target == "win" and package.read("lib/app/chess_analyze/data/release.pub") != PUBLIC_KEY.read_bytes():
            raise ValueError("Ключ Windows отличается от ключа выпуска.")
        if item.target == "linux":
            with package.open(f"lib/app/{PRODUCT}.AppImage") as image:
                checksum = hashlib.file_digest(image, "sha256").hexdigest()
            if checksum != packages["linux-installer"].digest:
                raise ValueError("Образ в пакете обновления отличается от AppImage.")


def catalog(directory):
    manifest = directory / "updates.json"
    first = local_release(manifest, "source")
    if first.version != __version__ or first.schema != SCHEMA_VERSION:
        raise ValueError("Версия или схема выпуска отличается от исходников.")
    targets = json.loads(first.payload)["packages"]
    if missing := REQUIRED.difference(targets):
        raise ValueError("Отсутствуют файлы для " + ", ".join(sorted(missing)))
    packages = {}
    for target in targets:
        item = local_release(manifest, target)
        if item.payload != first.payload or item.signature != first.signature:
            raise ValueError("Выпуск изменился во время проверки.")
        verify_package(directory / item.filename, item)
        packages[target] = item
    for target in MANAGED.intersection(packages):
        verify_bundle(directory, packages[target], packages)
    return packages


def embedded(path):
    return base64.b64encode((ROOT / path).read_bytes()).decode("ascii")


def render(packages, *, online=False):
    release = packages["source"]
    base = f"{RELEASES}/download/v{release.version}/" if online else ""
    tokens = {"logo": embedded("chess_analyze/ui/images/logo.svg"),
              "screen": embedded("docs/review-1.9.png"), "releases": RELEASES, "version": release.version,
              "notes": "".join("<li>" + html.escape(note) + "</li>" for note in release.notes),
              "sums": base + SUMS}
    for target in SYSTEMS + ARCHIVES:
        item = packages[target]
        tokens[target] = base + item.filename
        tokens[target + "-size"] = f"{item.size / (1024 ** 2):.1f}".replace(".", ",") + " МиБ"
    body = TEMPLATE.read_text(encoding="utf-8")
    for name, value in tokens.items():
        key = "{{" + name + "}}"
        if key not in body:
            raise ValueError(f"Проверьте шаблон, пропущено поле {name}")
        body = body.replace(key, value)
    if "{{" in body:
        raise ValueError("В шаблоне остались незаполненные поля.")
    return body.encode("utf-8")


def finalize(directory, *, verify=False, web=None, online=False):
    packages = catalog(directory)
    page = render(packages, online=online)
    files = {item.filename: item.digest for item in packages.values()}
    for name in ("updates.json", "updates.json.sig"):
        files[name] = digest(directory / name)
    files["index.html"] = hashlib.sha256(page).hexdigest()
    sums = "".join(f"{value}  {name}\n" for name, value in sorted(files.items())).encode("ascii")
    for name, data in (("index.html", page), (SUMS, sums)):
        target = directory / name
        if verify or target.exists():
            if target.is_symlink() or target.read_bytes() != data:
                raise ValueError(f"Изменён файл {name}. Используйте новый каталог для нового выпуска.")
        else:
            with target.open("xb") as out:
                out.write(data)
    if not verify:
        combined = directory / "SHA256SUMS"
        if combined.exists():
            for line in combined.read_text(encoding="ascii").splitlines():
                if line.partition("  ")[2] not in {*files, SUMS}:
                    raise ValueError("Для сборки используйте отдельную папку без файлов других версий.")
        with atomic_file(combined) as out:
            out.write(sums)
            out.write(f"{hashlib.sha256(sums).hexdigest()}  {SUMS}\n".encode("ascii"))
    if web is not None:
        with web.open("xb") as out:
            out.write(render(packages, online=True))
    return sorted([*files, SUMS])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distpath", type=Path, default=ROOT / "dist")
    parser.add_argument("--verify", action="store_true", help="Verify existing output without rebuilding")
    parser.add_argument("--online", action="store_true", help="Use GitHub URLs in the release index.html")
    parser.add_argument("--web", type=Path, help="Also write a standalone page pointing at GitHub Releases")
    parser.add_argument("--list", action="store_true", help="Print verified GitHub assets, one path per line")
    args = parser.parse_args()
    directory = args.distpath.resolve()
    files = finalize(directory, verify=args.verify or args.list, web=args.web, online=args.online)
    if args.list:
        for name in files:
            print(directory / name)
    else:
        print(f"ChessAnalyze {__version__} · файлов {len(files)} · {directory}")


if __name__ == "__main__":
    main()
