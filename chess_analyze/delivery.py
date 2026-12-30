"""Download into the user's cache and give Velopack only an authenticated local feed."""

import hashlib
import json
import os
import platform
import shutil
import sys
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .localfiles import atomic_file
from .releases import (
    MANAGED,
    MAX_MANIFEST,
    PRODUCT,
    Cancelled,
    ReleaseError,
    order,
    read_manifest,
)


def binary_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def distribution():
    root = binary_dir()
    arch = platform.machine().lower()
    if sys.platform != "darwin" and arch not in {"amd64", "x86_64"}:
        return "unsupported"
    if sys.platform == "win32":
        if (root / "sq.version").is_file() and (root.parent / "Update.exe").is_file():
            return "win"
        return "win-archive" if (root / "ChessAnalyze.exe").is_file() else "source"
    if sys.platform == "darwin":
        if (root / "sq.version").is_file() and (root / "UpdateMac").is_file():
            return "osx"
        return "dmg" if getattr(sys, "frozen", False) or root.parent.name == "Resources" else "source"
    if sys.platform == "linux":
        if (root / "sq.version").is_file() and (root / "UpdateNix").is_file() and os.getenv("APPIMAGE"):
            return "linux"
        if (root / ".deb-install").is_file():
            return "deb"
        return "linux-archive" if getattr(sys, "frozen", False) else "source"
    return "unsupported"


def ensure_space(directory, size):
    if shutil.disk_usage(directory).free < size:
        raise ReleaseError("Недостаточно места для загрузки и распаковки обновления.")


def verify_package(path, release):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != release.size:
        raise ReleaseError("Файл обновления отсутствует или загружен не полностью.")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != release.digest:
            raise ReleaseError("Контрольная сумма пакета не совпала. Установка заблокирована.")


def local_release(manifest, target):
    if manifest.name != "updates.json":
        raise ReleaseError("Выберите файл updates.json из папки выпуска.")
    with manifest.open("rb") as stream, manifest.with_suffix(".json.sig").open("rb") as signature:
        return read_manifest(stream.read(MAX_MANIFEST + 1), signature.read(65), target)


def transfer(source, destination, release, progress, stop):
    """Never expose a partial file as a candidate for installation."""
    digest = hashlib.sha256()
    total = 0
    with atomic_file(destination) as out:
        while not stop.is_set():
            chunk = source.read(min(512 * 1024, release.size - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > release.size:
                raise ReleaseError("Получено больше данных, чем указано в выпуске.")
            out.write(chunk)
            digest.update(chunk)
            progress(total * 100 // release.size)
        if stop.is_set():
            raise Cancelled()
        if total != release.size or digest.hexdigest() != release.digest:
            raise ReleaseError("Пакет повреждён или загружен не полностью. Повторите загрузку.")


def stage(cache, release, provider, folder, progress, stop):
    if release.target not in MANAGED:
        raise ReleaseError("Для этой сборки используйте ручное обновление.")
    cache.mkdir(parents=True, mode=0o700, exist_ok=True)
    ensure_space(cache, release.size * 3)
    path = cache / release.filename
    if folder is not None:
        source = folder / release.filename
        if not source.is_file() or source.is_symlink():
            raise ReleaseError("В выбранной папке нет файла " + release.filename)
        stream = source.open("rb")
    else:
        stream = provider.package(release)
    with stream:
        transfer(stream, path, release, progress, stop)
    # A failed write of either file makes the cache unusable, never trusted.
    for name, content in (("updates.json.sig", release.signature), ("updates.json", release.payload)):
        with atomic_file(cache / name) as out:
            out.write(content)
    return path


def cached(cache, target, beta):
    if target not in MANAGED or not (cache / "updates.json").exists():
        return None
    release = local_release(cache / "updates.json", target)
    if order(release.version) <= order(__version__):
        # Only the two application-owned copies of the signed package. Keep library snapshots.
        for directory in (cache, cache / "packages"):
            if not directory.is_symlink() and not cache.is_symlink():
                with suppress(OSError):
                    (directory / release.filename).unlink(missing_ok=True)
        return None
    if not beta and "-" in release.version:
        return None
    verify_package(cache / release.filename, release)
    return release


@dataclass
class Installation:
    manager: object
    update: object
    package: Path
    version: str

    def restart(self, arguments):
        # Wait until the main process has closed every SQLite connection and Stockfish.
        self.manager.wait_exit_then_apply_updates(self.update, restart_args=arguments)


def _paths(cache, target):
    import velopack

    root = binary_dir()
    if target == "win":
        return root.parent / "packages", None
    if target == "linux":
        image = Path(os.environ["APPIMAGE"]).resolve(strict=True)
        if not os.access(image.parent, os.W_OK) or not image.is_file():
            raise ReleaseError("Перенесите AppImage в доступную для записи папку и повторите.")
        ensure_space(image.parent, image.stat().st_size + 64 * 1024 ** 2)
        # Keep the second copy out of the system-wide /var/tmp/velopack directory.
        packages = cache / "packages"
        packages.mkdir(mode=0o700, exist_ok=True)
        return packages, velopack.VelopackLocatorConfig(
            image, root / "UpdateNix", packages, root / "sq.version", root, True)
    packages = cache / "packages"
    packages.mkdir(mode=0o700, exist_ok=True)
    return packages, velopack.VelopackLocatorConfig(
        root.parent.parent, root / "UpdateMac", packages, root / "sq.version", root, False)


def prepare(cache, expected):
    """Revalidate the cache at install time, including after a cold start."""
    import velopack

    target = distribution()
    if target not in MANAGED or expected.target != target or order(expected.version) <= order(__version__):
        raise ReleaseError("Обновление несовместимо с установленной версией.")
    release = local_release(cache / "updates.json", target)
    if release != expected:
        raise ReleaseError("Описание обновления изменилось. Повторите проверку.")
    path = cache / release.filename
    verify_package(path, release)
    # The legacy SHA1 field is required by the local Velopack feed, never used for trust.
    with path.open("rb") as stream:
        legacy = hashlib.file_digest(stream, "sha1").hexdigest().upper()
    asset = {"PackageId": PRODUCT, "Version": release.version, "Type": "Full",
             "FileName": path.name, "SHA1": legacy, "SHA256": release.digest.upper(), "Size": release.size}
    feed = cache / f"releases.{target}.json"
    with atomic_file(feed) as out:
        out.write(json.dumps({"Assets": [asset]}).encode("utf-8"))
    packages, locator = _paths(cache, target)
    ensure_space(packages, release.size * 4)
    manager = velopack.UpdateManager(str(cache), locator=locator)
    if manager.get_app_id() != PRODUCT or manager.get_current_version() != __version__:
        raise ReleaseError("Установка не соответствует этой версии ChessAnalyze.")
    info = manager.check_for_updates()
    if (not info or info.IsDowngrade or info.DeltasToTarget or info.TargetFullRelease.FileName != path.name
            or info.TargetFullRelease.Version != release.version):
        raise ReleaseError("Не удалось подобрать совместимое обновление.")
    manager.download_updates(info)
    verify_package(packages / path.name, release)
    return Installation(manager, info, packages / path.name, release.version)
