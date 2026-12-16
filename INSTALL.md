# Installing Quillmargin

Quillmargin is a single Python file with **no third-party dependencies**. Installation is
optional: `python3 quillmargin.py ...` works from a fresh checkout immediately. The steps
below are the full path.

## Prerequisites

| Requirement | Notes |
| --- | --- |
| Python 3.9 or newer | `python3 --version`. Everything else ships with Python. |
| `pip` (optional) | Only used to put the `quillmargin` command on your `PATH`. |
| No system packages | No compiler, no SQLite dev headers, no service, no network at runtime. |

## 1. Install project-level dependencies

```bash
bash install.sh
```

What it does, in order, then exits (it never starts anything long-running):

1. `python3 -m pip install --upgrade pip setuptools wheel` (warns and continues if offline)
2. `python3 -m pip install -r requirements.txt` — a no-op: the tool is standard-library only
3. `python3 -m pip install --no-build-isolation -e .` — installs the optional `quillmargin` console script
4. `python3 -c "import quillmargin"` — import self-check, fails loudly if anything is missing

`install.sh` runs as an unprivileged user, installs only project-level dependencies, is safe
to re-run, and exits 0 on success.

## 2. Verify the install

```bash
python3 quillmargin.py --version       # quillmargin 1.0.0
python3 quillmargin.py --help          # commands, examples, exit codes
quillmargin --version                  # only if the console script landed on PATH
```

## 3. Seed a demo state file (optional but recommended)

```bash
bash seed.sh
```

Creates `./quillmargin_state.json` with twelve vellum folios across all four condition grades
and a five-ingredient iron-gall ink recipe, then prints `folio show` and `recipe show` so you
can see real rows immediately. It is idempotent: if the state file already exists it changes
nothing and prints the current contents.

Passphrase used by the seed: **`vellum`** (stored only as a salted PBKDF2 hash).

To seed somewhere else, point the state file elsewhere first:

```bash
QUILLMARGIN_STATE=/tmp/quillmargin_state.json bash seed.sh
```

`seed.sh` declares the directory of that file as the state root, so the seeded file stays
inside an allowed root. When calling the tool directly, pass `--state` relative to the state
root (the working directory by default) or set `QUILLMARGIN_STATE_ROOT`.

## 4. Run

There is no server to start — Quillmargin is a command-line tool:

```bash
python3 quillmargin.py folio show          # numeric folio order, grades and repair flags
python3 quillmargin.py recipe show         # ingredient table with a total row
python3 quillmargin.py collation check --expected 1-4 --actual 1,2,4,3
```

Or run the whole tour, including the deliberate rejections, unattended:

```bash
bash demo.sh
```

Without an existing state file every command tells you to run
`quillmargin init --passphrase <phrase>` first and exits 2.

## 5. Run the tests

```bash
python3 -m unittest discover -s tests
```

The suite drives the real CLI in subprocesses, uses a temporary `--state` path per test, and
cleans it up. It requires no network and no interactive input.

## Configuration

Nothing is required. The only environment variables Quillmargin reads are optional:

| Variable | Default | Meaning |
| --- | --- | --- |
| `QUILLMARGIN_STATE` | `./quillmargin_state.json` | Default state file path (same as `--state`) |
| `QUILLMARGIN_STATE_ROOT` | the working directory | The fixed base directory the state file must live inside; a `--state` value that resolves outside it is rejected |
| `NO_COLOR` | unset | When set, no ANSI colour is emitted |
| `QUILLMARGIN_PASSPHRASE` | `vellum` | Passphrase `seed.sh` uses when it initialises a demo state file; the tool itself never reads it |

`.env.example` lists both with safe, empty-or-default values.

## Uninstall

```bash
python3 -m pip uninstall quillmargin      # removes the console script
```

Delete `quillmargin_state.json` (and the `quillmargin.py` file) if you no longer want the
records. Nothing else is written outside the state file.
