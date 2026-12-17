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
"${deny[@]}" "$tmp/env/bin/passport" demo --json > "$out/demo.json"
"$py" - "$out/demo.json" <<'PYCODE'
import json
import sys
from pathlib import Path
demo = json.loads(Path(sys.argv[1]).read_bytes())
assert len(demo["receipts"]) == 6
assert [row["delta_usd"] for row in demo["receipts"] if row["status"] == "VALUE_MISMATCH"] == [
    "8490000000", "-3100000"
]
PYCODE
"${deny[@]}" "$py" -I -m passport demo --format json > "$out/module-demo.json"
cmp "$out/demo.json" "$out/module-demo.json"
# The explicit snapshot job and its plan use only the two public input paths.
"${deny[@]}" "$py" -I -m passport verify "$root/examples/etsy/warehouse.csv" \
  --bundle "$root/examples/etsy/before" --dry-run > "$out/bundle-plan.json"
"${deny[@]}" "$tmp/env/bin/passport" verify "$root/examples/etsy/warehouse.csv" \
  --bundle "$root/examples/etsy/before" > "$out/bundle-check.json"
"$py" - "$out" <<'PYCODE'
import json
import sys
from pathlib import Path

out = Path(sys.argv[1])
plan = json.loads((out / "bundle-plan.json").read_bytes())
assert (plan["kind"], plan["mode"], plan["state"]) == ("verification_plan", "bundle", "ready")
assert "rows" not in plan
report = json.loads((out / "bundle-check.json").read_bytes())
assert report["mode"] == "bundle" and report["counts"]["matched"] == 1
assert report["purpose"] == "inspection" and report["declaration_status"] == "BLOCKED"
PYCODE
git -C "$root" rev-parse HEAD > "$out/checkout.sha"
shasum -a 256 "$dist" "$lock" > "$out/distribution.sha256"
"${deny[@]}" "$py" "$root/scripts/benchmark_verify.py" \
  --corpus "$corpus" --split "$split" --output-dir "$out/benchmark" --check
