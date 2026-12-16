#!/usr/bin/env bash
# Quillmargin seed: create a populated demo state file so every view renders real rows
# on the first run. Idempotent: an existing state file is left untouched.
#
# Usage: bash seed.sh
#   default state file : ./quillmargin_state.json  (override with $QUILLMARGIN_STATE)
#   the state root     : the directory holding that file (see $QUILLMARGIN_STATE_ROOT)
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
PASSPHRASE="${QUILLMARGIN_PASSPHRASE:-vellum}"

STATE_INPUT="${QUILLMARGIN_STATE:-./quillmargin_state.json}"
mkdir -p "$(dirname "$STATE_INPUT")"
STATE_DIR="$(cd "$(dirname "$STATE_INPUT")" && pwd)"
STATE_FILE="$(basename "$STATE_INPUT")"
export QUILLMARGIN_STATE_ROOT="$STATE_DIR"

qm() { "$PYTHON" quillmargin.py --state "$STATE_FILE" "$@"; }

if [ -f "$STATE_DIR/$STATE_FILE" ]; then
  echo "State file $STATE_DIR/$STATE_FILE already exists - nothing to seed (delete it to start over)."
  qm folio show
  qm recipe show
  exit 0
fi

echo "==> initialising $STATE_DIR/$STATE_FILE"
qm init --passphrase "$PASSPHRASE" >/dev/null

echo "==> recording twelve vellum folios of a gathering"
qm folio set 1  --condition fine --passphrase "$PASSPHRASE" >/dev/null
qm folio set 2  --condition good --repair-flag trimmed --passphrase "$PASSPHRASE" >/dev/null
qm folio set 3  --condition good --repair-flag patched --repair-flag resewn \
  --passphrase "$PASSPHRASE" >/dev/null
qm folio set 4  --condition fair --repair-flag washed --repair-flag patched \
  --passphrase "$PASSPHRASE" >/dev/null
qm folio set 5  --condition poor --repair-flag rebacked --repair-flag trimmed \
  --passphrase "$PASSPHRASE" >/dev/null
qm folio set 6  --condition fine --passphrase "$PASSPHRASE" >/dev/null
qm folio set 7  --condition fair --repair-flag washed --passphrase "$PASSPHRASE" >/dev/null
qm folio set 8  --condition good --repair-flag patched --passphrase "$PASSPHRASE" >/dev/null
qm folio set 9  --condition poor --repair-flag resewn --repair-flag rebacked \
  --passphrase "$PASSPHRASE" >/dev/null
qm folio set 10 --condition good --repair-flag trimmed --passphrase "$PASSPHRASE" >/dev/null
qm folio set 11 --condition fair --passphrase "$PASSPHRASE" >/dev/null
qm folio set 12 --condition fine --repair-flag washed --repair-flag trimmed \
  --passphrase "$PASSPHRASE" >/dev/null

echo "==> laying out the iron-gall ink recipe (grams per batch)"
qm recipe add gum_arabic      --weight 12.5 --passphrase "$PASSPHRASE" >/dev/null
qm recipe add oak_gall        --weight 8    --passphrase "$PASSPHRASE" >/dev/null
qm recipe add copperas        --weight 3.5  --passphrase "$PASSPHRASE" >/dev/null
qm recipe add rain_water      --weight 40   --passphrase "$PASSPHRASE" >/dev/null
qm recipe add gum_tragacanth  --weight 1.25 --passphrase "$PASSPHRASE" >/dev/null

echo "==> seeded $STATE_DIR/$STATE_FILE (passphrase: $PASSPHRASE)"
qm folio show
echo
qm recipe show
