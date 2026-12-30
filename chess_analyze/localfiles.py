"""Commit a local file only once all writes, validation and flushing have succeeded."""

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def atomic_file(destination):
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
        part = Path(out.name)
        try:
            yield out
            out.flush()
            os.fsync(out.fileno())
            out.close()
            part.replace(destination)
        finally:
            out.close()
            part.unlink(missing_ok=True)
