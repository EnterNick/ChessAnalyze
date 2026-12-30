"""Temporary range preview. Publish complete months only after confirmation."""

import json
from dataclasses import asdict
from tempfile import TemporaryFile

from .archive import ArchiveError, Cache, Download
from .game import Entry

MAX_STAGED = 256 * 1024 * 1024


class Staging:
    def __init__(self):
        self.file = TemporaryFile(mode="w+b")  # noqa: SIM115 - Shelf closes it after asynchronous preview or cancellation.
        self.seen = {}

    def add(self, month, result, library):
        """Rewind on failure so a retry never confirms a partial month."""
        counts = {"fresh": 0, "updates": 0, "duplicates": 0, "conflicts": 0}
        entries, keys = [], {}
        for record in result.games or ():
            entry = record.identified()
            ref = entry.uuid or entry.source
            signature = entry.line_key, entry.result, entry.white_id, entry.black_id
            other = keys.get(ref) or self.seen.get(ref)
            if other:
                kind = "conflicts" if signature != other else "duplicates"
            else:
                kind = library.classify(entry)
            counts[kind] += 1
            if kind != "conflicts" and not other:
                entries.append(entry)
                keys[ref] = signature
        index = self.file.seek(0, 2)
        try:
            number = None if result.games is None else len(entries)
            self._write([month, asdict(result.cache), result.skipped, number])
            for entry in entries:
                self._write(asdict(entry))
            self.file.flush()
        except (OSError, ArchiveError):
            self.file.seek(index)
            self.file.truncate()
            raise
        self.seen.update(keys)
        return counts

    def _write(self, record):
        self.file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
        if self.file.tell() > MAX_STAGED:
            raise ArchiveError("Превышен размер предпросмотра. Сократите период.")

    def __iter__(self):
        self.file.seek(0)
        while header := self.file.readline():
            month, cache, skipped, n = json.loads(header)
            games = None if n is None else tuple(Entry(**json.loads(self.file.readline())) for _ in range(n))
            yield month, Download(Cache(**cache), games=games, skipped=skipped)

    def close(self):
        self.file.close()
