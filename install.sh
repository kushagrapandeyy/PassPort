#!/bin/sh
# Install a user-scoped CLI, verify it, then switch the active command.
set -eu
(
    python=${PASSPORT_PYTHON:-python3}
    if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        echo 'Install Python 3.11+ with venv, or set PASSPORT_PYTHON to its executable.' >&2
        exit 1
    fi
    root=${XDG_DATA_HOME:-"$HOME/.local/share"}/passport-cli
    bin=${PASSPORT_BIN_DIR:-"$HOME/.local/bin"}
    case "$root:$bin" in /*:/*) ;; *) echo 'Install locations must be absolute.' >&2; exit 1;; esac
    mkdir -p "$root" "$bin"
    target="$bin/passport"
    if [ -e "$target" ] || [ -L "$target" ]; then
        if [ "$(readlink "$target" || true)" != "$root/current/bin/passport" ]; then
            echo "Another command exists at $target. Set PASSPORT_BIN_DIR to another directory." >&2
            exit 1
        fi
    fi
    source=${1:-https://codeload.github.com/kushagrapandeyy/PassPort/zip/refs/heads/dev}
    runtime=$(mktemp -d "$root/runtime.XXXXXXXX")
    trap 'if [ -n "$runtime" ]; then rm -rf "$runtime"; fi' EXIT
    "$python" -m venv "$runtime"
    "$runtime/bin/python" -m pip --disable-pip-version-check install --quiet "$source"
    "$runtime/bin/passport" demo
    # Publish only a verified environment. Existing readers can finish in their old one.
    ln -s "$runtime" "$runtime/next"
    if [ ! -L "$target" ]; then ln -s "$root/current/bin/passport" "$target"; fi
    "$python" -c 'import os, sys; os.replace(sys.argv[1], sys.argv[2])' "$runtime/next" "$root/current"
    runtime=''
    echo "Verified. Open your personal desk: $target start"
    case ":${PATH:-}:" in *":$bin:"*) ;; *) echo "For the short command, add $bin to PATH.";; esac
)
