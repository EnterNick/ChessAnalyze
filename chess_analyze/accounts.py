"""Stable identities for sites, accounts, and PGN files. No network access."""

import re
from urllib.parse import urlsplit

CHESS = "chess"
LICHESS = "lichess"
LOCAL = "local"
MY_GAMES = "@me"
PLATFORMS = {CHESS: "Chess.com", LICHESS: "Lichess", LOCAL: "PGN"}
GAME_ID = r"[a-zA-Z0-9]{8}"
CHESS_URL = re.compile(r"https://www\.chess\.com/game/(live|daily)/([\w-]+)")
USERNAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


def account(site, username):
    return f"{site}:{username.casefold()}" if username else ""


def split_account(key):
    site, sep, name = key.partition(":")
    if sep and site in PLATFORMS:
        return site, name
    return "", key


def lichess_id(value):
    """Only public spectator URLs. Never pass user input, query or fragment to HTTP."""
    if not isinstance(value, str) or re.search(r"[\x00-\x20\\]", value):
        return ""
    try:
        url = urlsplit(value)
    except ValueError:
        return ""
    if url.scheme != "https" or url.netloc.lower() != "lichess.org":
        return ""
    match = re.fullmatch(rf"/(?:game/)?({GAME_ID})(?:/(?:white|black))?/?", url.path)
    return match[1] if match else ""


def origin(source, headers, uuid=""):
    """A plain GameId or a player name alone is not evidence of a platform."""
    if source == "demo":
        return LOCAL, ""
    urls = (headers.get("Site", ""), headers.get("Link", ""))
    chess = {url for url in (source, *urls) if CHESS_URL.fullmatch(url)}
    # PubAPI can use a numeric URL in JSON and the same game's UUID in the PGN.
    # Only the API record can prove the alias, within the same live/daily pool.
    remote = CHESS_URL.fullmatch(source)
    if remote and remote[2].isdigit() and re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", uuid):
        chess.discard(f"https://www.chess.com/game/{remote[1]}/{uuid}")
    ids = {gid for url in urls if (gid := lichess_id(url))}
    if source.startswith("lichess:"):
        ids.add(source.removeprefix("lichess:"))
    if (len(chess) + len(ids) > 1 or
            (ids and headers.get("GameId") and headers["GameId"] not in ids)):
        raise ValueError("Разные идентификаторы одной партии. Проверьте ссылку и PGN.")
    if ids:
        return LICHESS, ids.pop()
    if chess:
        return CHESS, chess.pop().removeprefix("https://www.chess.com/game/")
    return LOCAL, ""


def identity_for_pgn(site, name):
    if name.strip() in ("", "?", "-"):
        return ""
    if site != LOCAL and not USERNAME.fullmatch(name):
        return ""
    if site == LICHESS and name.casefold() in ("anonymous", "guest"):
        return ""
    return name.casefold()
