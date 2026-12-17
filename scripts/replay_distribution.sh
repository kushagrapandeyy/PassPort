#!/usr/bin/env bash
# Replay one built distribution outside the checkout on macOS arm64 / CPython 3.12.
set -euo pipefail
if [[ $# != 3 ]]; then
  echo "Usage: bash scripts/replay_distribution.sh DIST WHEELHOUSE NEW_OUTPUT_DIR" >&2
  exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
python=${PASSPORT_PYTHON:-python3.12}
dist=$("$python" -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).resolve(strict=True))' "$1")
wheels=$(cd "$2" && pwd)
mkdir "$3"
out=$(cd "$3" && pwd)
"$python" -c 'import platform,sys; assert (sys.platform,platform.machine(),sys.version_info[:2]) == ("darwin","arm64",(3,12))'
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
unset PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONTZPATH='' PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export PYTHONDONTWRITEBYTECODE=1
corpus=${PASSPORT_CORPUS:-"$root/benchmarks/verify/v1/smoke"}
split=${PASSPORT_SPLIT:-dev}
lock="$root/benchmarks/verify/v1/requirements.lock"
deny=(/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)')
"${deny[@]}" "$python" -m venv env
py="$tmp/env/bin/python"
"${deny[@]}" "$py" -m pip install --no-index --find-links "$wheels" --require-hashes -r "$lock" > "$out/install.log"
"${deny[@]}" "$py" -m pip install --no-build-isolation --no-deps "$dist" >> "$out/install.log"
"${deny[@]}" "$py" - <<'PY'
import errno
import pathlib
import socket
import sys
import zoneinfo
import passport
assert pathlib.Path(passport.__file__).is_relative_to(sys.prefix)
assert not zoneinfo.TZPATH
with socket.socket() as s:
    try:
        s.bind(("127.0.0.1", 0))
    except PermissionError as exc:
        assert exc.errno in (errno.EPERM, errno.EACCES)
    else:
        raise RuntimeError("network sandbox failed")
PY
shasum -a 256 "$dist" "$lock" > "$out/distribution.sha256"
"${deny[@]}" "$py" "$root/scripts/benchmark_verify.py" \
  --corpus "$corpus" --split "$split" --output-dir "$out/benchmark" --check
