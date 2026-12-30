"""Create an offline publisher key or sign the exact contents of a local release."""

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from nacl.signing import SigningKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chess_analyze import __version__
from chess_analyze.library import SCHEMA_VERSION
from chess_analyze.releases import (
    FILES,
    MANAGED,
    PRODUCT,
    PUBLIC_KEY,
    order,
    package_name,
    read_manifest,
)


def create_key(path, public):
    if path.resolve().is_relative_to(ROOT) or path.exists() or public.exists():
        raise ValueError("Храните новый закрытый ключ вне проекта. Перезапись ключей запрещена.")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    key = SigningKey.generate()
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(bytes(key))
    with public.open("x", encoding="ascii") as stream:
        stream.write(bytes(key.verify_key).hex() + "\n")


def sign(directory, key, version, notes, *, trusted=None):
    order(version)
    if trusted is None:
        trusted = bytes.fromhex(PUBLIC_KEY.read_text(encoding="ascii").strip())
    if bytes(key.verify_key) != trusted:
        raise ValueError("Закрытый ключ не соответствует ключу в сборке.")
    packages = {}
    for target in sorted(MANAGED | FILES.keys()):
        path = directory / package_name(target, version)
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                packages[target] = {"file": path.name, "size": path.stat().st_size,
                                    "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}
    if not packages:
        raise ValueError("В папке нет пакетов указанной версии.")
    payload = json.dumps({"format": 1, "product": PRODUCT, "version": version,
                          "published": datetime.now(UTC).date().isoformat(), "schema": SCHEMA_VERSION,
                          "changes": notes, "packages": packages},
                         ensure_ascii=False, indent=2).encode("utf-8")
    signature = key.sign(payload).signature
    for target in packages:
        read_manifest(payload, signature, target, key=key.verify_key)
    for name in ("updates.json", "updates.json.sig"):
        if (directory / name).exists():
            raise ValueError(f"{name} уже существует. Подготовьте новый каталог выпуска.")
    for name, data in (("updates.json.sig", signature), ("updates.json", payload)):
        with (directory / name).open("xb") as stream:
            stream.write(data)
    return sorted(packages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, required=True, help="Local private seed, outside the project")
    commands = parser.add_subparsers(dest="action", required=True)
    generate = commands.add_parser("keygen")
    generate.add_argument("--public", type=Path, default=PUBLIC_KEY)
    release = commands.add_parser("sign")
    release.add_argument("directory", type=Path)
    release.add_argument("--notes", type=Path, required=True, help="One short release note per line")
    args = parser.parse_args()
    if args.action == "keygen":
        create_key(args.key, args.public)
        print("Открытый ключ", args.public)
        return
    if os.name == "posix" and args.key.stat().st_mode & 0o077:
        raise ValueError("Доступ к ключу должен быть только у владельца.")
    notes = [x.strip() for x in args.notes.read_text(encoding="utf-8").splitlines() if x.strip()]
    print("Подписано", sign(args.directory, SigningKey(args.key.read_bytes()), __version__, notes))


if __name__ == "__main__":
    main()
