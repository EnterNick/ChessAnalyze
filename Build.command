#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    if ! command -v python3.12 >/dev/null 2>&1; then
        printf '%s\n' 'Нужен Python 3.12. Инструкция находится в README.md.'
        exit 1
    fi
    python3.12 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python tools/build.py
