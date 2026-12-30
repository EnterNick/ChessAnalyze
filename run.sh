#!/bin/sh
set -eu
project=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
if [ -x "$project/.venv/bin/python" ]; then
    exec "$project/.venv/bin/python" "$project/main.py" "$@"
fi
exec python3 "$project/main.py" "$@"
