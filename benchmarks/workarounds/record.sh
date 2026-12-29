#!/bin/sh
# Use already provisioned environments. No installation or dependency changes.
set -eu
: "${RUN_ID:?Use a unique ID for this comparison}"
: "${REVISION:?Set the consumer commit}"
: "${1:?Pass the policy path label}"
: "${2:?Pass working, broken or candidate}"
: "${3:?Pass the absolute path to this interpreter}"
: "${4:?Pass the absolute capture directory}"
here=$(CDPATH="" cd -- "$(dirname -- "$0")" && pwd)
cd "$here"
path=$1 stage=$2 interpreter=$3 folder=$4
set --
if [ "$stage" != broken ]; then
    set -- --test 'test_consumer.py::test_same_owner[1]' --test 'test_consumer.py::test_same_owner[2]'
fi
"$interpreter" -I ../../src/codeatlas/worker_probe.py --path "$path" --stage "$stage" \
    --revision "$REVISION" --run "$RUN_ID" --output "$folder/$path-$stage.json" "$@"
