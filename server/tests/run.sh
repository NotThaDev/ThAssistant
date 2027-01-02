#!/bin/sh
# Runs all the tests, in two processes at the same time. Options such as --deselect go to both.
# To choose files or tests, call pytest directly.
# The speech tests load the models and stay out of the parallel workers, which died when they ran them.
cd "$(dirname "$0")/.." || exit 1
log=$(mktemp)

pytest -q -p no:cacheprovider tests/test_speech.py "$@" > "$log" 2>&1 &
speech=$!
pytest -q -p no:cacheprovider -n 4 --ignore tests/test_speech.py "$@"
status=$?
wait "$speech" || status=$?
cat "$log"
exit "$status"
