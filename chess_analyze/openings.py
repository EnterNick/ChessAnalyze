"""Offline opening lookup, keyed by side, pieces, castling and legal en passant."""

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def dictionary():
    source = Path(__file__).parent / "data" / "openings.tsv"
    try:
        return dict(line.split("\t", 1) for line in source.read_text(encoding="utf-8").splitlines())
    except (OSError, ValueError):
        return {}


def position_key(board):
    return board.epd(en_passant="legal")


def opening(frames):
    names = dictionary()
    for frame in reversed(frames):
        key = frame.fen.rsplit(" ", 2)[0]
        if key in names:
            return names[key]
    return ""
