#!/usr/bin/env bash
set -euo pipefail
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pytest
python -m build
