# Using Quillmargin

Every example below uses the demo passphrase `vellum`, the state file
`./quillmargin_state.json`, and assumes you have run:

```bash
python3 quillmargin.py init --passphrase vellum
```

(If you installed the console script with `bash install.sh`, `quillmargin ...` is equivalent
to `python3 quillmargin.py ...`.)

---

## 1. The passphrase gate

`init` creates the state file and stores **only** a random-salt PBKDF2-HMAC-SHA256 hash of
your passphrase:

```bash
$ python3 quillmargin.py init --passphrase vellum
Quillmargin state file created: quillmargin_state.json
  passphrase  : stored as a salted PBKDF2-HMAC-SHA256 hash, never in plaintext
  mutating    : folio set, recipe add and recipe remove now need --passphrase
  read-only   : folio show, recipe show and collation check need no passphrase
  next        : quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>
```

`init` refuses to overwrite a state file that already exists:

```bash
$ python3 quillmargin.py init --passphrase vellum
error: state file already exists: quillmargin_state.json
  Quillmargin refuses to overwrite an initialised state file; nothing was changed
  keep it, or point elsewhere with --state <path>
  example: quillmargin --state ./other_state.json init --passphrase <phrase>
$ echo $?
2
```

Every command that changes the state (`folio set`, `recipe add`, `recipe remove`) checks the
passphrase. A wrong or missing passphrase produces **one** non-enumerating message and
stores nothing:

```bash
$ python3 quillmargin.py recipe add gum_arabic --weight 12.5 --passphrase wrong
error: the passphrase could not be accepted
  no changes were made; the state file is untouched
  example: quillmargin folio set 1 --condition good --passphrase <phrase>
$ echo $?
3
```

Read-only commands (`folio show`, `recipe show`, `collation check`) need no passphrase.

---

## 2. The ink recipe table

Weights are grams per batch. Decimals are allowed; re-adding an existing ingredient
**replaces** its weight instead of duplicating the row.

```bash
$ python3 quillmargin.py recipe show
The ink recipe is empty. Add the first ingredient:
  quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>

$ python3 quillmargin.py recipe add gum_arabic --weight 12.5 --passphrase vellum
ingredient gum_arabic added: 12.5 g per batch
  recipe total : 12.5 g per batch (1 ingredient)

$ python3 quillmargin.py recipe add oak_gall --weight 8 --passphrase vellum
ingredient oak_gall added: 8 g per batch
  recipe total : 20.5 g per batch (2 ingredients)

$ python3 quillmargin.py recipe show
Ink recipe - grams per batch
Ingredient            │ Grams per batch
──────────────────────┼────────────────
gum_arabic            │          12.5 g
oak_gall              │             8 g
──────────────────────┼────────────────
total (2 ingredients) │          20.5 g
```

Rows are sorted by ingredient name and the total is recomputed from the rows on every print —
there is no stored total that can drift. Re-adding an ingredient:

```bash
$ python3 quillmargin.py recipe add gum_arabic --weight 20 --passphrase vellum
ingredient gum_arabic updated: 20 g per batch
  recipe total : 28 g per batch (2 ingredients)
```

Removing a row:

```bash
$ python3 quillmargin.py recipe remove oak_gall --passphrase vellum
ingredient oak_gall removed from the ink recipe
```

**Failure modes** (all exit 2, nothing stored):

```bash
$ python3 quillmargin.py recipe add gum_arabic --weight -3 --passphrase vellum
error: invalid weight '-3'
  a positive number of grams per batch is required, such as 12.5
  example: quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>

$ python3 quillmargin.py recipe remove vitriol --passphrase vellum
error: ingredient 'vitriol' is not in the ink recipe, so nothing was removed
  ingredients on the table: gum_arabic
  example: quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>
```

---

## 3. The collation checklist

Compare the folio order you actually found against the expected inclusive range. The check
is pure computation: it never opens the state file.

A gathering that collates:

```bash
$ python3 quillmargin.py collation check --expected 1-4 --actual 1,2,3,4
Collation check: PASS
  expected : folios 1-4 (4 folios)
  found    : 1, 2, 3, 4 (4 folios)
  the folio order matches the expected range 1-4
$ echo $?
0
```

Two folios swapped — every out-of-order position is listed with what was expected and what
was found, and the exit code is **1**:

```bash
$ python3 quillmargin.py collation check --expected 1-4 --actual 1,2,4,3
Collation check: FAIL
  expected : folios 1-4 (4 folios)
  found    : 1, 2, 4, 3 (4 folios)
  position 3: expected folio 3, found folio 4
  position 4: expected folio 4, found folio 3
  2 of 4 positions out of order
  the gathering does not collate; nothing was changed - the checklist reports, it does not reorder
$ echo $?
1
```

A gathering that is short or long also fails, naming the missing or unexpected folios:

```bash
$ python3 quillmargin.py collation check --expected 1-4 --actual 1,2
  position 3: expected folio 3, found nothing (the gathering ends here)
  position 4: expected folio 4, found nothing (the gathering ends here)

$ python3 quillmargin.py collation check --expected 1-2 --actual 1,2,3
  position 3: expected nothing (an unexpected extra folio), found folio 3
```

**Failure modes** (all exit 2):

```bash
$ python3 quillmargin.py collation check
error: no --expected range was given, so there is nothing to collate against
  give the folios you expect as an inclusive range, such as 1-4
  example: quillmargin collation check --expected 1-4 --actual 1,2,3,4

$ python3 quillmargin.py collation check --expected x-y --actual 1,2
error: invalid --expected range 'x-y'
  give an inclusive range of folio numbers, such as 1-4
  example: quillmargin collation check --expected 1-4 --actual 1,2,3,4

$ python3 quillmargin.py collation check --expected 4-1 --actual 1,2
error: invalid --expected range '4-1': the last folio 1 comes before the first 4
  start with the lower folio number, such as 1-4

$ python3 quillmargin.py collation check --expected 1-3 --actual 1,2,abc
error: invalid --actual entry 'abc'
  folio numbers must be whole positive numbers, such as 1,2,3,4
```

---

## 4. The vellum-folio condition field

Grades: `fine`, `good`, `fair`, `poor`. Repair flags: `patched`, `rebacked`, `resewn`,
`washed`, `trimmed`.

```bash
$ python3 quillmargin.py folio show
No folios recorded yet. Record the first one:
  quillmargin folio set 1 --condition good --passphrase <phrase>

$ python3 quillmargin.py folio set 3 --condition good \
    --repair-flag patched --repair-flag resewn --passphrase vellum
folio 3 recorded
  condition    : good
  repair flags : patched, resewn
```

Flags keep the order you gave them and are deduplicated:

```bash
$ python3 quillmargin.py folio set 10 --condition poor \
    --repair-flag washed --repair-flag trimmed --repair-flag washed --passphrase vellum
folio 10 recorded
  condition    : poor
  repair flags : washed, trimmed
```

`folio show` lists every folio in numeric folio-id order (`1`, `2`, `10` — never `1`, `10`, `2`):

```bash
$ python3 quillmargin.py folio show
Vellum folios - 3 recorded
Folio │ Condition │ Repair flags
──────┼───────────┼────────────────
    1 │ fine      │ none
    3 │ good      │ patched, resewn
   10 │ poor      │ washed, trimmed
```

One folio on its own:

```bash
$ python3 quillmargin.py folio show 3
Folio 3
Folio │ Condition │ Repair flags
──────┼───────────┼────────────────
    3 │ good      │ patched, resewn
```

Changing only the grade keeps the folio's flags. `--clear-repairs` drops every flag and keeps
the grade (any `--repair-flag` in the same run is applied afterwards):

```bash
$ python3 quillmargin.py folio set 3 --clear-repairs --passphrase vellum
folio 3 updated
  condition    : good
  repair flags : none

$ python3 quillmargin.py folio set 3 --condition fair --passphrase vellum
folio 3 updated
  condition    : fair
  repair flags : none
```

A folio that has never been recorded needs a grade:

```bash
$ python3 quillmargin.py folio set 7 --passphrase vellum
error: folio 7 is not recorded yet, so a condition grade is required
  allowed grades: fine, good, fair, poor
  example: quillmargin folio set 7 --condition good --passphrase <phrase>
```

**Failure modes** (all exit 2, nothing stored):

```bash
$ python3 quillmargin.py folio set 3 --condition mint --passphrase vellum
error: unknown condition grade 'mint'
  allowed grades: fine, good, fair, poor

$ python3 quillmargin.py folio set 3 --condition good --repair-flag glued --passphrase vellum
error: unknown repair flag 'glued'
  allowed repair flags: patched, rebacked, resewn, washed, trimmed

$ python3 quillmargin.py folio set abc --condition good --passphrase vellum
error: invalid folio id 'abc'
  a folio id must be a positive whole number, such as 1, 2 or 10
```

---

## 5. The state file

One JSON file, written atomically (temp file in the same directory, then `os.replace`), file
mode `0600`:

```json
{
  "folios": {
    "3": { "condition": "good", "repair_flags": ["patched", "resewn"] }
  },
  "passphrase_algorithm": "pbkdf2_hmac_sha256",
  "passphrase_hash": "…64 hex characters…",
  "passphrase_iterations": 200000,
  "passphrase_salt": "…32 hex characters…",
  "recipe": { "gum_arabic": 12.5, "oak_gall": 8.0 },
  "version": 1
}
```

- The plaintext passphrase never appears in the file or in any command output.
- A failed run (validation error, rejected passphrase) leaves the file byte-for-byte unchanged.
- A file that is not valid JSON, or whose records do not match the schema, is reported by
  name and the command exits 2 — no traceback:

```bash
$ printf 'not json {{{' > broken.json
$ python3 quillmargin.py --state broken.json recipe show
error: state file broken.json is not usable: it is not valid JSON (line 1, column 1)
  no changes were made; restore the file or re-create it at another --state path
  example: quillmargin init --passphrase <phrase>
$ echo $?
2
```

`collation check` never opens the state file, so it keeps working (and never modifies
anything) regardless of the state file's condition.

---

## 6. Usage errors

A mistyped command lists what does exist and shows an example:

```bash
$ python3 quillmargin.py folios show
error: argument <group>: invalid choice: 'folios' (choose from 'init', 'folio', 'recipe', 'collation')

available commands:
  init             create the state file; stores only a salted hash of the passphrase
  folio set        record a folio's condition grade and repair flags
  folio show       list recorded folios with their condition and repair flags
  recipe add       add an ink ingredient with its grams-per-batch weight
  recipe remove    delete an ingredient from the ink recipe table
  recipe show      print the ink recipe table with a total row
  collation check  verify a gathering's folio order against an expected range

example: quillmargin collation check --expected 1-4 --actual 1,2,3,4
run 'quillmargin --help' for the full usage of every command
$ echo $?
2
```

A `--state` path that resolves outside the state root is refused, so the state file can never
be redirected at an arbitrary location:

```bash
$ python3 quillmargin.py --state ../shared/state.json recipe show
error: --state path '../shared/state.json' resolves outside the state root /home/you/work
  the state file must stay inside the state root; give --state relative to it
  set $QUILLMARGIN_STATE_ROOT to treat another directory as the root
$ echo $?
2
```

`quillmargin` with no arguments prints the full help and exits 0. Every command and group has
its own `--help`. Use `--state <path>` (before or after the command) to work against another
state file.
