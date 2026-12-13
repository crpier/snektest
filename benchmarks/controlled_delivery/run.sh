#!/usr/bin/env bash
set -euo pipefail
unset CDPATH
umask 077

usage() {
    echo "Usage: bash $0 REDIS_SERVER REDIS_CLI {frozen|cleanup-pending|early-publish} [--collect-only]" >&2
    exit 2
}
[[ $# == 3 || ( $# == 4 && $4 == --collect-only ) ]] || usage
redis_server=$1 redis_cli=$2 variant=$3
shift 3
case "$variant" in frozen|cleanup-pending|early-publish) ;; *) usage ;; esac
for binary in "$redis_server" "$redis_cli"; do
    [[ $binary == /* && -f $binary && -x $binary ]] || {
        echo "Supply absolute paths to local redis-server and redis-cli executables." >&2
        exit 2
    }
done
python=$(command -v python) || { echo "Python 3.15 environment required." >&2; exit 2; }
timeout=$(command -v gtimeout || command -v timeout) || {
    echo "GNU timeout is required (gtimeout on macOS)." >&2
    exit 2
}
[[ $python == /* && $timeout == /* ]] || exit 2
assets=$(cd -- "$(dirname -- "$0")" && pwd -P)

# Fixed short prefix keeps Unix socket paths within platform limits. Never
# accept a caller's workspace, state directory, socket, or Redis config.
work=$(mktemp -d /tmp/snek-delivery.XXXXXXXX)
[[ $work == /tmp/snek-delivery.???????? && -d $work && ! -L $work && -O $work ]] || exit 2
server=
cleanup() {
    if [[ -n $server ]]; then
        kill -TERM "$server" 2>/dev/null || :
        wait "$server" 2>/dev/null || :
    fi
    if [[ $work == /tmp/snek-delivery.???????? && -d $work && ! -L $work && -O $work ]]; then
        cd / && rm -rf -- "$work"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
cd -- "$work"
# Resolve /tmp on systems where it is a symlink; settings check socket paths.
workspace=$(pwd -P)
state=$workspace/state
socket=$state/redis.sock
mkdir -- docservice "$state"
for module in __init__ api cleanup jobs settings store; do
    cp -- "$assets/docservice/$module.py.txt" "docservice/$module.py"
done
cp -- "$assets/test_publication.py.txt" test_publication.py
: > pyproject.toml  # Do not inherit settings from a parent directory.
if [[ $variant != frozen ]]; then
    patch -f -p1 < "$assets/$variant.patch"
fi

# Strip inherited app, broker, Python, authentication and proxy settings.
clean=(env -i PATH=/usr/bin:/bin HOME="$workspace" TMPDIR="$workspace"
       UV_CACHE_DIR="$workspace/uv" XDG_CACHE_HOME="$workspace/cache")
"${clean[@]}" "$timeout" -k 2s 35s "$redis_server" --port 0 --unixsocket "$socket" \
    --unixsocketperm 700 --save '' --appendonly no --dir "$state" --daemonize no \
    >redis.log 2>&1 &
server=$!
for ((i = 0; i < 40; i++)); do
    kill -0 "$server" 2>/dev/null || break
    if [[ -S $socket && ! -L $socket ]] &&
       [[ $("${clean[@]}" "$timeout" -k 1s 0.3s "$redis_cli" -s "$socket" PING) == PONG ]]; then
        "${clean[@]}" "$timeout" -k 2s 18s env PYTHONPATH="$workspace" \
            PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 DOC_STATE="$state" \
            DOC_REDIS_SOCKET="$socket" HYPOTHESIS_STORAGE_DIRECTORY="$workspace/hypothesis" \
            "$python" -m snektest --no-cache "$@" test_publication.py::test_publication_order
        exit
    fi
    sleep 0.05
done
echo 'Private Redis did not become ready.' >&2
tail -n 20 redis.log >&2
exit 2
