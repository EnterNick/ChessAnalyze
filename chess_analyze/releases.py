"""Public GitHub releases. Only publisher-signed metadata may select a package."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

from . import __version__

REPOSITORY = "EnterNick/ChessAnalyze"
RELEASES = f"https://github.com/{REPOSITORY}/releases"
INDEX = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
PRODUCT = "ChessAnalyzeDesktop"  # Must not coincide with the Windows data directory.
PUBLIC_KEY = Path(__file__).parent / "data/release.pub"
MANAGED = {"win", "linux", "osx"}
FILES = {
    "linux-installer": "Linux-x86_64.AppImage", "win-installer": "Windows-x64-Setup.exe",
    "osx-installer": "macOS.pkg", "dmg": "macOS-test.dmg", "deb": "Ubuntu-amd64.deb",
    "linux-archive": "Linux-x86_64.tar.gz", "win-archive": "Windows-x64.zip",
    "osx-archive": "macOS-test.tar.gz", "source": "source.zip",
}
MAX_MANIFEST = 64 * 1024
MAX_PACKAGE = 1024 ** 3
PART = r"(?:0|[1-9][0-9]{0,5})"
VERSION = re.compile(rf"({PART})\.({PART})\.({PART})(?:-beta\.([1-9][0-9]{{0,5}}))?", re.ASCII)


class ReleaseError(Exception):
    """A message safe to display without disclosing paths or temporary URLs."""


class Cancelled(Exception):
    pass


def order(value):
    match = VERSION.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ReleaseError("Неверный номер версии.")
    major, minor, patch, beta = match.groups()
    return int(major), int(minor), int(patch), beta is None, int(beta or 0)


def package_name(target, version):
    if target in MANAGED:
        suffix = "" if target == "win" else "-" + target
        return f"{PRODUCT}-{version}{suffix}-full.nupkg"
    return f"ChessAnalyze-{version}-{FILES[target]}"


@dataclass(frozen=True)
class Release:
    version: str
    notes: tuple[str, ...]
    schema: int
    target: str
    size: int
    digest: str
    payload: bytes
    signature: bytes

    @property
    def filename(self):
        return package_name(self.target, self.version)

    @property
    def page(self):
        return f"{RELEASES}/tag/v{self.version}"


def read_manifest(payload, signature, target, *, key=None):
    if len(payload) > MAX_MANIFEST or len(signature) != 64:
        raise ReleaseError("Неверный размер описания выпуска или его подписи.")
    try:
        if key is None:
            key = VerifyKey(bytes.fromhex(PUBLIC_KEY.read_text(encoding="ascii").strip()))
        key.verify(payload, signature)
    except (OSError, ValueError, BadSignatureError) as exc:
        raise ReleaseError("Подпись выпуска не подтверждена. Установка заблокирована.") from exc
    try:
        data = json.loads(payload)
        if type(data["format"]) is not int or data["format"] != 1 or data["product"] != PRODUCT:
            raise ReleaseError("Описание выпуска предназначено для другой программы.")
        version = data["version"]
        order(version)
        issued = date.fromisoformat(data["published"])
        if issued > datetime.now(UTC).date() + timedelta(days=2):
            raise ReleaseError("Дата выпуска ещё не наступила. Проверьте часы компьютера.")
        notes, schema = data["changes"], data["schema"]
        if (type(schema) is not int or schema <= 0 or not isinstance(notes, list) or not 1 <= len(notes) <= 12
                or any(not isinstance(n, str) or not n.strip() or len(n) > 400 for n in notes)):
            raise ValueError()
        package = data["packages"].get(target)
        if not package:
            raise ReleaseError("Для этой сборки пока нет подходящего пакета.")
        size, digest = package["size"], package["sha256"]
        if (package["file"] != package_name(target, version) or type(size) is not int or not 0 < size <= MAX_PACKAGE
                or not re.fullmatch("[0-9a-f]{64}", digest)):
            raise ValueError()
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ReleaseError("Не удалось прочитать описание выпуска.") from exc
    return Release(version, tuple(notes), schema, target, size, digest, payload, signature)


def latest(raw, beta):
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ReleaseError("GitHub вернул некорректный список выпусков.") from exc
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ReleaseError("Не удалось прочитать список выпусков GitHub.")
    versions = []
    for row in rows:
        tag = row.get("tag_name")
        if row.get("draft") is not False or not isinstance(tag, str) or not tag.startswith("v"):
            continue
        version = tag[1:]
        if not VERSION.fullmatch(version) or row.get("prerelease") is not ("-" in version):
            continue
        if beta or "-" not in version:
            versions.append(version)
    return max(versions, key=order, default="")


class AssetRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != "https" or parts.netloc not in {
                "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                "github-releases.githubusercontent.com"}:
            raise ReleaseError("GitHub перенаправил запрос на неизвестный адрес.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class GitHub:
    def __init__(self):
        self.opener = build_opener(AssetRedirects())

    def open(self, url):
        request = Request(url, headers={"User-Agent": f"ChessAnalyze/{__version__}"})
        try:
            return self.opener.open(request, timeout=12)
        except HTTPError as exc:
            exc.close()
            if exc.code in (403, 429):
                raise ReleaseError("GitHub ограничил запросы. Повторите проверку позже.") from exc
            if exc.code == 404:
                raise ReleaseError("Выпуск или его файлы недоступны на GitHub.") from exc
            raise ReleaseError(f"GitHub временно недоступен (HTTP {exc.code}).") from exc

    def read(self, url, limit):
        with self.open(url) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ReleaseError("Размер ответа GitHub превышает допустимый.")
        return data

    def check(self, target, beta, current):
        version = latest(self.read(INDEX, 2 * 1024 ** 2), beta)
        if not version or order(version) <= order(current):
            return version, None
        url = f"{RELEASES}/download/v{version}/updates.json"
        release = read_manifest(self.read(url, MAX_MANIFEST), self.read(url + ".sig", 64), target)
        if version != release.version:
            raise ReleaseError("Версия в подписи не совпадает с выпуском GitHub.")
        return version, release

    def package(self, release):
        return self.open(f"{RELEASES}/download/v{release.version}/{release.filename}")
