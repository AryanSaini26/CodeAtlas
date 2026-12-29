#!/usr/bin/env bash
# Prepare separate environments. Only run with this repository's trusted specifications.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
dest=${1:?Pass a new directory for the 12 environments}
py="$(command -v python3)"
mkdir -- "$dest"
while read -r name original candidate baseline upgrade pins; do
    read -ra rest <<< "$pins"
    for stage in working broken candidate; do
        case "$stage" in
            working) pair=("$original" "$baseline");;
            broken) pair=("$original" "$upgrade");;
            candidate) pair=("$candidate" "$upgrade");;
        esac
        venv="$dest/$name-$stage"
        uv venv "$venv" --python "$py"
        uv pip install --python "$venv/bin/python" --only-binary=:all: "${pair[@]}" "${rest[@]}"
    done
done < "$here/specifications"
