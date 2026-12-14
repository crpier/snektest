#!/usr/bin/env bash
set -euo pipefail

checkout=$(pwd -P)
bundle=$(cd -- "$(dirname -- "$0")" && pwd -P)
if [[ $# -gt 1 || ! -f uv.lock || ! -d snektest ]]; then
    echo 'From the Snektest checkout root: bash path/to/repairs/replay.sh [external-parent]' >&2
    exit 2
fi
parent=$(cd -- "${1:-${TMPDIR:-/tmp}}" && pwd -P)
case "$parent/" in
    "$checkout/"*) echo 'Replay requires a parent directory outside the checkout' >&2; exit 2 ;;
esac

export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
scratch=$(mktemp -d "$parent/snek-repairs-XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/cache" "$scratch/tmp"
export XDG_CACHE_HOME="$scratch/cache" TMPDIR="$scratch/tmp"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 NO_COLOR=1 PYTHON_COLORS=0
unset VIRTUAL_ENV UV_RUN_RECURSION_DEPTH PYTHONOPTIMIZE PYTHONPATH PYTHONHOME FORCE_COLOR
uv run --offline --locked --no-sync python -B "$bundle/replay.py.txt"
