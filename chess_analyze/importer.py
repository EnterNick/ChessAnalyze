"""Read bundles of completed PGNs without losing the text of each game."""

from dataclasses import dataclass, field
from io import StringIO

import chess.pgn

from .game import Entry, InvalidGame, parse_pgn

MAX_BUNDLE = 64 * 1024 * 1024


@dataclass
class Batch:
    games: list[Entry] = field(default_factory=list)
    skipped: int = 0
    duplicates: int = 0
    issues: list[str] = field(default_factory=list)
    pending: list[tuple[int, Entry]] = field(default_factory=list)

    def verify_aliases(self, library):
        # The worker has no access to the desktop's SQLite connection.
        for number, entry in self.pending:
            if library.classify(entry) == "conflicts":
                self.duplicates -= 1
                self.skipped += 1
                if len(self.issues) < 3:
                    self.issues.append(f"№ {number} · ID занят партией с другими данными. Старая запись сохранена.")
        self.pending.clear()

    @property
    def size(self):
        return len(self.games) + self.duplicates + self.skipped


def segments(text):
    stream = StringIO(text, newline="")
    while True:
        start = stream.tell()
        try:
            if chess.pgn.read_headers(stream) is None:
                return
        except (ValueError, KeyError, IndexError, AssertionError, RecursionError):
            if stream.tell() == start:
                stream.readline()
        end = stream.tell()
        if end <= start:
            return
        yield text[start:end]


def multiple(text):
    games = segments(text.lstrip("\ufeff"))
    next(games, None)
    return next(games, None) is not None


def read_batch(text, known, stop=None):
    if len(text) > MAX_BUNDLE:
        raise InvalidGame("Размер одного файла PGN ограничен 64 МиБ.")
    batch = Batch()
    seen = {}
    for number, item in enumerate(segments(text.lstrip("\ufeff")), 1):
        if stop and stop.is_set():
            return None
        try:
            game = parse_pgn(item)
            entry = Entry.from_pgn(item, game)
            keys = entry.aliases()
            if prior := next((seen[key] for key in keys if key in seen), None):
                if prior.conflicts_with(entry):
                    raise InvalidGame("Один ID относится к разным партиям в файле.")
                batch.duplicates += 1
            elif any(key in known for key in keys):
                if entry.source not in known:
                    batch.pending.append((number, entry))
                batch.duplicates += 1
            else:
                batch.games.append(entry)
                seen.update(dict.fromkeys(keys, entry))
        except (ValueError, KeyError) as exc:
            batch.skipped += 1
            if len(batch.issues) < 3:
                batch.issues.append(f"№ {number} · {exc}")
    if not batch.size:
        raise InvalidGame("В PGN не найдены ходы партии.")
    return batch
