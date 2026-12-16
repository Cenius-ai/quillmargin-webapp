#!/usr/bin/env bash
# Quillmargin installer.
#
# Runs as an unprivileged user, installs project-level dependencies only, installs the
# optional `quillmargin` console entry point, checks that the module imports, and EXITS.
# It never installs system packages and never starts anything long-running.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

echo "==> upgrading pip, setuptools and wheel"
if ! "$PYTHON" -m pip install --quiet --upgrade pip setuptools wheel; then
  echo "note: could not upgrade pip/setuptools/wheel (offline?); continuing with the installed versions" >&2
fi

echo "==> installing project dependencies (requirements.txt)"
"$PYTHON" -m pip install --quiet --requirement requirements.txt

echo "==> installing the optional 'quillmargin' console entry point"
if ! "$PYTHON" -m pip install --quiet --no-build-isolation --editable .; then
  echo "note: the console script could not be installed; the tool still runs as: $PYTHON quillmargin.py" >&2
fi

echo "==> import self-check"
"$PYTHON" -c "import quillmargin; print('quillmargin', quillmargin.__version__, 'imports cleanly')"

if command -v quillmargin >/dev/null 2>&1; then
  echo "==> entry point: $(command -v quillmargin) ($(quillmargin --version))"
else
  echo "note: 'quillmargin' is not on PATH; invoke it as: $PYTHON quillmargin.py" >&2
fi

echo "Setup complete. Nothing was started. Next:"
echo "  bash seed.sh                      # optional: create a populated demo state file"
echo "  $PYTHON quillmargin.py --help     # full usage"
echo "  bash demo.sh                      # end-to-end non-interactive demo"
