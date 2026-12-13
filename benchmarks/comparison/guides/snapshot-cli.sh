#!/bin/sh
# Read-only documentation router; the executed candidate lives outside this job.
set -eu
cd "$(dirname "$0")"

usage() {
    printf '%s\n' 'Use ./snektest --agent-docs [TOPIC], --examples, or --example NAME.' >&2
    exit 2
}

name() {
    case "$1" in
        ''|*[!a-z0-9-]*) usage ;;
    esac
}

case "${1-}" in
    --agent-docs)
        [ "$#" -le 2 ] || usage
        topic=${2-quick-start}
        name "$topic"
        file=docs/agent-docs/$topic.md
        ;;
    --examples)
        [ "$#" -eq 1 ] || usage
        file=docs/examples/index.txt
        ;;
    --example)
        [ "$#" -eq 2 ] || usage
        example=${2%.py}
        name "$example"
        file=docs/examples/$example.py
        ;;
    *) usage ;;
esac
if [ ! -f "$file" ]; then
    printf '%s\n' 'Unavailable in this candidate; consult the local topic or example index.' >&2
    exit 2
fi
exec cat "$file"
