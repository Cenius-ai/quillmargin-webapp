#!/usr/bin/env bash
# Quillmargin end-to-end demo: every command, non-interactive.
# Runs in a throwaway directory so the state file stays inside its state root.
# Exits 0 when the tour completes; the failures inside the tour are part of the demonstration.
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-python3}"
PASSPHRASE="vellum"

STATE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quillmargin-demo.XXXXXX")"
cleanup() { cd / && rm -rf "$STATE_DIR"; }
trap cleanup EXIT

# The state root is the working directory, so the demo owns its own state file.
cd "$STATE_DIR" || exit 1
STATE="./quillmargin_state.json"

qm() { "$PYTHON" "$SCRIPT_DIR/quillmargin.py" --state "$STATE" "$@"; }

run() {
  printf '\n$ quillmargin %s\n' "$*"
  qm "$@"
  printf '[exit %s]\n' "$?"
}

printf '=== Quillmargin demo (state file: %s/%s) ===\n' "$STATE_DIR" "quillmargin_state.json"
qm --version

run --help

run init --passphrase "$PASSPHRASE"
run init --passphrase "$PASSPHRASE"

printf '\n--- ink recipe table ---\n'
run recipe show
run recipe add gum_arabic --weight 12.5 --passphrase "$PASSPHRASE"
run recipe add oak_gall --weight 8 --passphrase "$PASSPHRASE"
run recipe add copperas --weight 3.5 --passphrase "$PASSPHRASE"
run recipe add rain_water --weight 40 --passphrase "$PASSPHRASE"
run recipe add gum_arabic --weight 15 --passphrase "$PASSPHRASE"
run recipe show
run recipe remove copperas --passphrase "$PASSPHRASE"
run recipe show

printf '\n--- vellum folio condition field ---\n'
run folio show
run folio set 1 --condition fine --passphrase "$PASSPHRASE"
run folio set 2 --condition fair --repair-flag washed --passphrase "$PASSPHRASE"
run folio set 3 --condition good --repair-flag patched --repair-flag resewn \
  --passphrase "$PASSPHRASE"
run folio set 10 --condition poor --repair-flag rebacked --repair-flag trimmed \
  --passphrase "$PASSPHRASE"
run folio show
run folio show 3
run folio set 3 --clear-repairs --passphrase "$PASSPHRASE"
run folio show 3

printf '\n--- collation checklist ---\n'
run collation check --expected 1-4 --actual 1,2,3,4
run collation check --expected 1-4 --actual 1,2,4,3
run collation check --expected 1-6 --actual 1,2,3,5

printf '\n--- rejections: nothing is stored, the exit code says why ---\n'
run folio set 3 --condition mint --passphrase "$PASSPHRASE"
run folio set 3 --condition good --repair-flag glued --passphrase "$PASSPHRASE"
run folio set abc --condition good --passphrase "$PASSPHRASE"
run folio set 3 --condition good --passphrase wrong
run recipe add gum_arabic --weight -3 --passphrase "$PASSPHRASE"
run recipe add gum_arabic --weight abc --passphrase "$PASSPHRASE"
run recipe remove vitriol --passphrase "$PASSPHRASE"
run recipe add gum_arabic --weight 12.5 --passphrase "$PASSPHRASE"
run collation check
run collation check --expected x-y --actual 1,2
run collation check --expected 4-1 --actual 1,2
run collation check --expected 1-3 --actual 1,2,abc
run folios show
run --state /etc/quillmargin_state.json recipe show

printf '\n--- final state ---\n'
run folio show
run recipe show

printf '\n=== demo complete: every mutating run wrote the state file atomically ===\n'
exit 0
