#!/usr/bin/env python3
"""Quillmargin - a manuscript-conservation workbench for the command line.

Quillmargin keeps one local JSON state file holding three things:

* the vellum-folio condition field (one enumerated grade plus enumerated,
  deduplicated repair flags per folio),
* the ink recipe table (ingredient name -> grams per batch, with a total),
* the operator passphrase record (a random-salt PBKDF2-HMAC-SHA256 hash only).

Everything runs offline against the local filesystem.  Standard library only.

Exit codes
    0  success
    1  collation check failed (the folio order does not match)
    2  validation or usage error (nothing was stored)
    3  passphrase rejected (nothing was stored)

Design source of truth
    Archetype        : cli
    Style family     : calm-precise
    Accent (ONE)     : oklch(0.58 0.12 193) -- hex #00908e
    Type personality : mono / mono (terminal monospace, no chrome)
    Density          : compact
    Signature        : aligned columns, box-drawing separators, one accent for
                       primary status, and never a colour-only signal.
    Surface          : terminal dark.  The palette lives in THEME below and is
                       applied through style(); colour is emitted only when
                       stdout is a TTY, NO_COLOR is unset and --no-color is off.

Usage
    quillmargin --help
    quillmargin init --passphrase <phrase>
    quillmargin folio set 3 --condition good --repair-flag patched --passphrase <phrase>
    quillmargin folio show
    quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>
    quillmargin recipe show
    quillmargin collation check --expected 1-4 --actual 1,2,4,3
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any, NoReturn, Sequence

__version__ = "1.0.0"

# --------------------------------------------------------------------------
# Exit-code contract
# --------------------------------------------------------------------------
EXIT_OK = 0
EXIT_COLLATION_FAILED = 1
EXIT_VALIDATION = 2
EXIT_PASSPHRASE = 3

# --------------------------------------------------------------------------
# Fixed vocabularies and defaults
# --------------------------------------------------------------------------
CONDITION_GRADES: tuple[str, ...] = ("fine", "good", "fair", "poor")
REPAIR_FLAGS: tuple[str, ...] = ("patched", "rebacked", "resewn", "washed", "trimmed")

DEFAULT_STATE_PATH = "./quillmargin_state.json"
STATE_ENV_VAR = "QUILLMARGIN_STATE"
STATE_ROOT_ENV_VAR = "QUILLMARGIN_STATE_ROOT"
STATE_VERSION = 1

PBKDF2_ALGORITHM = "pbkdf2_hmac_sha256"
PBKDF2_ITERATIONS = 200_000
PBKDF2_DKLEN = 32
SALT_BYTES = 16

# --------------------------------------------------------------------------
# Committed design tokens (calm-precise, terminal dark, one accent)
# --------------------------------------------------------------------------
THEME: dict[str, Any] = {
    "surface": "terminal-dark",
    "accent_oklch": "oklch(0.58 0.12 193)",
    "accent_hex": "#00908e",
    "accent_rgb": (0x00, 0x90, 0x8E),
    "muted_hex": "#8a9499",
    "muted_rgb": (0x8A, 0x94, 0x99),
    "rule_hex": "#3a4348",
    "rule_rgb": (0x3A, 0x43, 0x48),
    "text": "terminal-default",
}

DEFAULT_FOREGROUND = "default"
ACCENT = "accent"
RULE = "rule"

# --------------------------------------------------------------------------
# Reusable command summaries, help epilogue and examples
# --------------------------------------------------------------------------
COMMAND_SUMMARY: tuple[tuple[str, str], ...] = (
    ("init", "create the state file; stores only a salted hash of the passphrase"),
    ("folio set", "record a folio's condition grade and repair flags"),
    ("folio show", "list recorded folios with their condition and repair flags"),
    ("recipe add", "add an ink ingredient with its grams-per-batch weight"),
    ("recipe remove", "delete an ingredient from the ink recipe table"),
    ("recipe show", "print the ink recipe table with a total row"),
    ("collation check", "verify a gathering's folio order against an expected range"),
)

PASSPHRASE_PLACEHOLDER = "<phrase>"

INIT_EXAMPLE = "quillmargin init --passphrase " + PASSPHRASE_PLACEHOLDER
FOLIO_SET_EXAMPLE = (
    "quillmargin folio set 1 --condition good --passphrase " + PASSPHRASE_PLACEHOLDER
)
RECIPE_ADD_EXAMPLE = (
    "quillmargin recipe add gum_arabic --weight 12.5 --passphrase " + PASSPHRASE_PLACEHOLDER
)
COLLATION_EXAMPLE = "quillmargin collation check --expected 1-4 --actual 1,2,3,4"

PASSPHRASE_REJECTED = "\n".join(
    [
        "error: the passphrase could not be accepted",
        "  no changes were made; the state file is untouched",
        f"  example: {FOLIO_SET_EXAMPLE}",
    ]
)


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------
class QuillError(Exception):
    """Base for every failure Quillmargin reports without a traceback."""

    exit_code: int = EXIT_VALIDATION

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(QuillError):
    """A rejected value, a missing input, or an unusable state file."""

    exit_code = EXIT_VALIDATION


class PassphraseError(QuillError):
    """The operator passphrase was missing or wrong (one non-enumerating text)."""

    exit_code = EXIT_PASSPHRASE


class UsageError(Exception):
    """Raised by the argument parser so main() can print our own usage block."""


# --------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------
_COLOUR_ENABLED = False


def colour_enabled(no_color_flag: bool) -> bool:
    if no_color_flag:
        return False
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM", "") == "dumb":
        return False
    return bool(sys.stdout.isatty())


def style(text: str, role: str) -> str:
    """Wrap text in a 24-bit escape when colour is enabled; otherwise a no-op."""
    if not _COLOUR_ENABLED or role == DEFAULT_FOREGROUND:
        return text
    rgb = THEME.get(f"{role}_rgb")
    if rgb is None:
        return text
    red, green, blue = rgb
    return f"\x1b[38;2;{red};{green};{blue}m{text}\x1b[0m"


def out(text: str = "", role: str = DEFAULT_FOREGROUND) -> None:
    """Write one result line to stdout (results only, never diagnostics)."""
    print(style(text, role))


def out_table(lines: Sequence[tuple[str, str]]) -> None:
    """Print (kind, text) render items; rule lines take the rule token."""
    for kind, text in lines:
        out(text, RULE if kind == "rule" else DEFAULT_FOREGROUND)


def emit_error(message: str) -> None:
    """Write a diagnostic block to stderr."""
    for line in message.rstrip("\n").split("\n"):
        print(line, file=sys.stderr)


def error_block(
    headline: str,
    details: Sequence[str] = (),
    example: str | None = None,
) -> str:
    """Assemble the standard multi-line validation message."""
    lines = [f"error: {headline}"]
    lines.extend(f"  {detail}" for detail in details)
    if example:
        lines.append(f"  example: {example}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Column rendering (aligned columns, box-drawing separators)
# --------------------------------------------------------------------------
def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    aligns: Sequence[str],
    rule_before: Sequence[int] = (),
) -> list[tuple[str, str]]:
    """Render an aligned table of (kind, text) items using box-drawing rules."""
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def format_row(cells: Sequence[str]) -> str:
        padded = [
            cell.rjust(widths[index]) if aligns[index] == "right" else cell.ljust(widths[index])
            for index, cell in enumerate(cells)
        ]
        return " │ ".join(padded).rstrip()

    rule = "─┼─".join("─" * width for width in widths)
    items: list[tuple[str, str]] = [("row", format_row(headers)), ("rule", rule)]
    for index, row in enumerate(rows):
        if index in rule_before:
            items.append(("rule", rule))
        items.append(("row", format_row(row)))
    return items


def format_grams(value: float) -> str:
    """Render a gram value without trailing zero noise."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return f"{text or '0'} g"


def ingredient_count(count: int) -> str:
    return f"{count} ingredient" if count == 1 else f"{count} ingredients"


# --------------------------------------------------------------------------
# State file: read, validate, atomic write
# --------------------------------------------------------------------------
def default_state_path() -> str:
    return os.environ.get(STATE_ENV_VAR) or DEFAULT_STATE_PATH


def state_root() -> Path:
    """The fixed base directory the state file must live inside.

    Defaults to the current working directory; override with $QUILLMARGIN_STATE_ROOT.
    Every --state value is resolved against this root and must not escape it.
    """
    configured = os.environ.get(STATE_ROOT_ENV_VAR)
    try:
        root = Path(configured).expanduser() if configured else Path.cwd()
        return root.resolve()
    except OSError as exc:
        raise ValidationError(
            error_block(f"could not resolve the state root {configured!r}: {exc.strerror or exc}")
        ) from exc


def is_within_root(candidate: Path, root: Path) -> bool:
    return candidate == root or root in candidate.parents


def resolve_state_path(raw: str | None) -> Path:
    """Resolve --state inside the state root; refuse anything that escapes it."""
    root = state_root()
    requested = raw if raw else default_state_path()
    candidate = Path(requested).expanduser()
    joined = candidate if candidate.is_absolute() else root / candidate
    try:
        resolved = joined.resolve()
    except OSError as exc:
        raise ValidationError(
            error_block(f"could not resolve --state {requested!r}: {exc.strerror or exc}")
        ) from exc
    if not is_within_root(resolved, root):
        raise ValidationError(
            error_block(
                f"--state path {requested!r} resolves outside the state root {root}",
                [
                    "the state file must stay inside the state root; give --state relative to it",
                    f"set ${STATE_ROOT_ENV_VAR} to treat another directory as the root",
                ],
                "quillmargin --state ./quillmargin_state.json init --passphrase "
                + PASSPHRASE_PLACEHOLDER,
            )
        )
    if resolved.is_dir():
        raise ValidationError(
            error_block(
                f"--state path {requested!r} is a directory, not a state file",
                ["give the path of the JSON state file, such as ./quillmargin_state.json"],
                INIT_EXAMPLE,
            )
        )
    return resolved


def not_initialised_error(path: Path) -> ValidationError:
    return ValidationError(
        error_block(
            f"no state file at {path} - Quillmargin is not initialised here",
            ["create it first; the passphrase is stored only as a salted hash"],
            INIT_EXAMPLE,
        )
    )


def corrupt_state_error(path: Path, detail: str) -> ValidationError:
    return ValidationError(
        error_block(
            f"state file {path} is not usable: {detail}",
            ["no changes were made; restore the file or re-create it at another --state path"],
            INIT_EXAMPLE,
        )
    )


def validate_folio_record(path: Path, key: str, record: Any) -> None:
    if not isinstance(record, dict):
        raise corrupt_state_error(path, f"folio {key!r} is not an object")
    if record.get("condition") not in CONDITION_GRADES:
        raise corrupt_state_error(
            path,
            f"folio {key!r} has condition {record.get('condition')!r}; "
            f"expected one of {', '.join(CONDITION_GRADES)}",
        )
    flags = record.get("repair_flags")
    if not isinstance(flags, list) or any(flag not in REPAIR_FLAGS for flag in flags):
        raise corrupt_state_error(
            path,
            f"folio {key!r} has invalid repair flags; "
            f"expected a list drawn from {', '.join(REPAIR_FLAGS)}",
        )


def validate_recipe_row(path: Path, name: Any, weight: Any) -> None:
    if not isinstance(name, str) or not name.strip():
        raise corrupt_state_error(path, "the recipe holds an empty ingredient name")
    if isinstance(weight, bool) or not isinstance(weight, (int, float)):
        raise corrupt_state_error(path, f"ingredient {name!r} has a non-numeric weight")
    if not math.isfinite(float(weight)) or float(weight) <= 0:
        raise corrupt_state_error(path, f"ingredient {name!r} has a non-positive weight")


def validate_state_shape(path: Path, state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise corrupt_state_error(path, "the top level is not a JSON object")
    for field in ("folios", "recipe"):
        if field in state and not isinstance(state[field], dict):
            raise corrupt_state_error(path, f"'{field}' is not a JSON object")
    state.setdefault("folios", {})
    state.setdefault("recipe", {})
    for key, record in state["folios"].items():
        validate_folio_record(path, str(key), record)
    for name, weight in state["recipe"].items():
        validate_recipe_row(path, name, weight)
    return state


def load_state(path: Path) -> dict[str, Any]:
    """Read and structurally validate the state file (inside the state root only)."""
    root = state_root()
    if not is_within_root(path.resolve(), root):
        raise corrupt_state_error(path, f"it resolves outside the state root {root}")
    if not path.exists():
        raise not_initialised_error(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise corrupt_state_error(path, exc.strerror or str(exc)) from exc
    try:
        state = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise corrupt_state_error(
            path, f"it is not valid JSON (line {exc.lineno}, column {exc.colno})"
        ) from exc
    return validate_state_shape(path, state)


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Write the state file atomically: a temp file beside it, then rename."""
    root = state_root()
    if not is_within_root(path.resolve(), root):
        raise ValidationError(
            error_block(f"refusing to write {path}: it is outside the state root {root}")
        )
    payload = json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValidationError(
            error_block(
                f"could not create the directory for state file {path}: {exc.strerror or exc}"
            )
        ) from exc

    temp_name = f"{Path(path.name).name}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    temp_path = path.parent / temp_name
    try:
        descriptor = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as exc:
        raise ValidationError(
            error_block(f"could not write the state file {path}: {exc.strerror or exc}")
        ) from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        Path(temp_path).unlink(missing_ok=True)
        raise ValidationError(
            error_block(f"could not write the state file {path}: {exc.strerror or exc}")
        ) from exc


# --------------------------------------------------------------------------
# Passphrase record: PBKDF2-HMAC-SHA256 over a random salt
# --------------------------------------------------------------------------
def derive_hash(phrase: str, salt_hex: str, iterations: int) -> str:
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        phrase.encode("utf-8"),
        bytes.fromhex(salt_hex),
        iterations,
        dklen=PBKDF2_DKLEN,
    )
    return digest.hex()


def build_passphrase_record(phrase: str) -> tuple[str, str]:
    salt_hex = secrets.token_hex(SALT_BYTES)
    return salt_hex, derive_hash(phrase, salt_hex, PBKDF2_ITERATIONS)


def require_passphrase(state: dict[str, Any], supplied: str | None) -> None:
    """The single gate every mutating command runs; one non-enumerating failure."""
    salt_hex = state.get("passphrase_salt")
    expected = state.get("passphrase_hash")
    if not isinstance(salt_hex, str) or not isinstance(expected, str) or not supplied:
        raise PassphraseError(PASSPHRASE_REJECTED)
    iterations = state.get("passphrase_iterations", PBKDF2_ITERATIONS)
    if not isinstance(iterations, int) or iterations <= 0:
        iterations = PBKDF2_ITERATIONS
    try:
        candidate = derive_hash(supplied, salt_hex, iterations)
    except ValueError:
        raise PassphraseError(PASSPHRASE_REJECTED) from None
    if not hmac.compare_digest(candidate, expected):
        raise PassphraseError(PASSPHRASE_REJECTED)


# --------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------
def parse_folio_id(raw: str) -> int:
    text = (raw or "").strip()
    if not re.fullmatch(r"[0-9]+", text):
        raise ValidationError(
            error_block(
                f"invalid folio id {raw!r}",
                ["a folio id must be a positive whole number, such as 1, 2 or 10"],
                FOLIO_SET_EXAMPLE,
            )
        )
    value = int(text)
    if value < 1:
        raise ValidationError(
            error_block(
                f"invalid folio id {raw!r}",
                ["folio ids start at 1; 0 and negative numbers are not folio ids"],
                FOLIO_SET_EXAMPLE,
            )
        )
    return value


def validate_condition(raw: str) -> str:
    if raw not in CONDITION_GRADES:
        raise ValidationError(
            error_block(
                f"unknown condition grade {raw!r}",
                [f"allowed grades: {', '.join(CONDITION_GRADES)}"],
                "quillmargin folio set 3 --condition good --passphrase "
                + PASSPHRASE_PLACEHOLDER,
            )
        )
    return raw


def validate_repair_flag(raw: str) -> str:
    if raw not in REPAIR_FLAGS:
        raise ValidationError(
            error_block(
                f"unknown repair flag {raw!r}",
                [f"allowed repair flags: {', '.join(REPAIR_FLAGS)}"],
                "quillmargin folio set 3 --condition good --repair-flag patched "
                "--passphrase " + PASSPHRASE_PLACEHOLDER,
            )
        )
    return raw


def validate_ingredient_name(raw: str) -> str:
    name = (raw or "").strip()
    if not name:
        raise ValidationError(
            error_block(
                "an ingredient name is required",
                ["pass the ingredient as the command argument"],
                RECIPE_ADD_EXAMPLE,
            )
        )
    return name


def parse_weight(raw: str | None) -> float:
    if raw is None or raw == "":
        raise ValidationError(
            error_block(
                "no --weight was given",
                ["a positive number of grams per batch is required"],
                RECIPE_ADD_EXAMPLE,
            )
        )
    try:
        weight = float(raw)
    except (TypeError, ValueError):
        raise ValidationError(invalid_weight_error(raw)) from None
    if not math.isfinite(weight) or weight <= 0:
        raise ValidationError(invalid_weight_error(raw))
    return weight


def invalid_weight_error(raw: str) -> str:
    return error_block(
        f"invalid weight {raw!r}",
        ["a positive number of grams per batch is required, such as 12.5"],
        RECIPE_ADD_EXAMPLE,
    )


def parse_expected_range(raw: str) -> tuple[int, int]:
    match = re.fullmatch(r"\s*([0-9]+)\s*-\s*([0-9]+)\s*", raw)
    if match is None:
        raise ValidationError(
            error_block(
                f"invalid --expected range {raw!r}",
                ["give an inclusive range of folio numbers, such as 1-4"],
                COLLATION_EXAMPLE,
            )
        )
    first, last = int(match.group(1)), int(match.group(2))
    if first > last:
        raise ValidationError(
            error_block(
                f"invalid --expected range {raw!r}: the last folio {last} comes before the first {first}",
                [f"start with the lower folio number, such as {last}-{first}"],
                COLLATION_EXAMPLE,
            )
        )
    return first, last


def parse_actual_order(raw: str) -> list[int]:
    folios: list[int] = []
    for entry in raw.split(","):
        text = entry.strip()
        if not text:
            raise ValidationError(
                error_block(
                    f"invalid --actual entry in {raw!r}: one comma-separated entry is empty",
                    ["every entry must be a whole folio number, such as 1,2,3,4"],
                    COLLATION_EXAMPLE,
                )
            )
        if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
            raise ValidationError(
                error_block(
                    f"invalid --actual entry {text!r}",
                    ["folio numbers must be whole positive numbers, such as 1,2,3,4"],
                    COLLATION_EXAMPLE,
                )
            )
        folios.append(int(text))
    return folios


# --------------------------------------------------------------------------
# Command: init
# --------------------------------------------------------------------------
def cmd_init(args: argparse.Namespace) -> int:
    state_path = resolve_state_path(args.state)
    if state_path.exists():
        raise ValidationError(
            error_block(
                f"state file already exists: {state_path}",
                [
                    "Quillmargin refuses to overwrite an initialised state file; nothing was changed",
                    "keep it, or point elsewhere with --state <path>",
                ],
                "quillmargin --state ./other_state.json init --passphrase "
                + PASSPHRASE_PLACEHOLDER,
            )
        )
    passphrase = args.passphrase
    if passphrase is None or passphrase == "":
        raise ValidationError(
            error_block(
                "no passphrase was given, so the state file cannot be protected",
                ["pass --passphrase <phrase>; it is stored only as a salted PBKDF2 hash"],
                INIT_EXAMPLE,
            )
        )
    salt_hex, hash_hex = build_passphrase_record(passphrase)
    state: dict[str, Any] = {
        "version": STATE_VERSION,
        "passphrase_algorithm": PBKDF2_ALGORITHM,
        "passphrase_iterations": PBKDF2_ITERATIONS,
        "passphrase_salt": salt_hex,
        "passphrase_hash": hash_hex,
        "folios": {},
        "recipe": {},
    }
    save_state(state_path, state)
    out(f"Quillmargin state file created: {state_path}", ACCENT)
    out("  passphrase  : stored as a salted PBKDF2-HMAC-SHA256 hash, never in plaintext")
    out("  mutating    : folio set, recipe add and recipe remove now need --passphrase")
    out("  read-only   : folio show, recipe show and collation check need no passphrase")
    out("  next        : " + RECIPE_ADD_EXAMPLE)
    return EXIT_OK


# --------------------------------------------------------------------------
# Commands: folio
# --------------------------------------------------------------------------
def sorted_folio_keys(folios: dict[str, Any]) -> list[str]:
    """Folio keys ordered by numeric folio id (1, 2, 10 - never 1, 10, 2)."""
    return sorted(folios, key=int)


def cmd_folio_set(args: argparse.Namespace) -> int:
    folio_id = parse_folio_id(args.folio_id)
    grade = validate_condition(args.condition) if args.condition is not None else None
    requested_flags = [validate_repair_flag(flag) for flag in (args.repair_flag or [])]

    state_path = resolve_state_path(args.state)
    state = load_state(state_path)
    require_passphrase(state, args.passphrase)

    folios: dict[str, Any] = state["folios"]
    key = str(folio_id)
    existing = folios.get(key)
    if existing is None and grade is None:
        raise ValidationError(
            error_block(
                f"folio {folio_id} is not recorded yet, so a condition grade is required",
                [f"allowed grades: {', '.join(CONDITION_GRADES)}"],
                f"quillmargin folio set {key} --condition good --passphrase "
                + PASSPHRASE_PLACEHOLDER,
            )
        )

    condition = grade if grade is not None else existing["condition"]
    flags = [] if (args.clear_repairs or existing is None) else list(existing["repair_flags"])
    for flag in requested_flags:
        if flag not in flags:
            flags.append(flag)

    folios[key] = {"condition": condition, "repair_flags": flags}
    save_state(state_path, state)

    out(f"folio {folio_id} {'recorded' if existing is None else 'updated'}", ACCENT)
    out(f"  condition    : {condition}")
    out(f"  repair flags : {', '.join(flags) if flags else 'none'}")
    return EXIT_OK


def cmd_folio_show(args: argparse.Namespace) -> int:
    state_path = resolve_state_path(args.state)
    state = load_state(state_path)

    folios: dict[str, Any] = state["folios"]
    if args.folio_id is not None:
        folio_id = parse_folio_id(args.folio_id)
        record = folios.get(str(folio_id))
        if record is None:
            recorded = ", ".join(sorted_folio_keys(folios)) or "none"
            raise ValidationError(
                error_block(
                    f"folio {folio_id} is not recorded in {state_path}",
                    [f"recorded folios: {recorded}"],
                    FOLIO_SET_EXAMPLE,
                )
            )
        selected = [(str(folio_id), record)]
        heading = f"Folio {folio_id}"
    else:
        if not folios:
            out("No folios recorded yet. Record the first one:")
            out(f"  {FOLIO_SET_EXAMPLE}")
            return EXIT_OK
        selected = [(key, folios[key]) for key in sorted_folio_keys(folios)]
        heading = f"Vellum folios - {len(selected)} recorded"

    rows = [
        [
            key,
            record["condition"],
            ", ".join(record["repair_flags"]) if record["repair_flags"] else "none",
        ]
        for key, record in selected
    ]
    out(heading, ACCENT)
    out_table(render_table(("Folio", "Condition", "Repair flags"), rows, ("right", "left", "left")))
    return EXIT_OK


# --------------------------------------------------------------------------
# Commands: recipe
# --------------------------------------------------------------------------
def recipe_total(recipe: dict[str, Any]) -> float:
    return sum(float(value) for value in recipe.values())


def cmd_recipe_add(args: argparse.Namespace) -> int:
    name = validate_ingredient_name(args.ingredient)
    weight = parse_weight(args.weight)

    state_path = resolve_state_path(args.state)
    state = load_state(state_path)
    require_passphrase(state, args.passphrase)

    recipe: dict[str, Any] = state["recipe"]
    replaced = name in recipe
    recipe[name] = weight
    save_state(state_path, state)

    out(
        f"ingredient {name} {'updated' if replaced else 'added'}: "
        f"{format_grams(weight)} per batch",
        ACCENT,
    )
    out(
        f"  recipe total : {format_grams(recipe_total(recipe))} per batch "
        f"({ingredient_count(len(recipe))})"
    )
    return EXIT_OK


def cmd_recipe_remove(args: argparse.Namespace) -> int:
    name = validate_ingredient_name(args.ingredient)

    state_path = resolve_state_path(args.state)
    state = load_state(state_path)
    require_passphrase(state, args.passphrase)

    recipe: dict[str, Any] = state["recipe"]
    if name not in recipe:
        available = ", ".join(sorted(recipe)) or "none"
        raise ValidationError(
            error_block(
                f"ingredient {name!r} is not in the ink recipe, so nothing was removed",
                [f"ingredients on the table: {available}"],
                RECIPE_ADD_EXAMPLE,
            )
        )
    del recipe[name]
    save_state(state_path, state)

    out(f"ingredient {name} removed from the ink recipe", ACCENT)
    out(
        f"  recipe total : {format_grams(recipe_total(recipe))} per batch "
        f"({ingredient_count(len(recipe))})"
    )
    return EXIT_OK


def cmd_recipe_show(args: argparse.Namespace) -> int:
    state_path = resolve_state_path(args.state)
    state = load_state(state_path)

    recipe: dict[str, Any] = state["recipe"]
    if not recipe:
        out("The ink recipe is empty. Add the first ingredient:")
        out(f"  {RECIPE_ADD_EXAMPLE}")
        return EXIT_OK

    ordered = sorted(recipe.items(), key=lambda item: item[0])
    rows = [[name, format_grams(float(weight))] for name, weight in ordered]
    rows.append([f"total ({ingredient_count(len(ordered))})", format_grams(recipe_total(recipe))])
    out("Ink recipe - grams per batch", ACCENT)
    out_table(
        render_table(
            ("Ingredient", "Grams per batch"),
            rows,
            ("left", "right"),
            rule_before=(len(rows) - 1,),
        )
    )
    return EXIT_OK


# --------------------------------------------------------------------------
# Command: collation check (read-only, never touches the state file)
# --------------------------------------------------------------------------
def compare_positions(
    expected: Sequence[int], actual: Sequence[int]
) -> list[tuple[int, int | None, int | None]]:
    """Return (position, expected folio, actual folio) for every mismatch."""
    mismatches: list[tuple[int, int | None, int | None]] = []
    for index in range(max(len(expected), len(actual))):
        want = expected[index] if index < len(expected) else None
        found = actual[index] if index < len(actual) else None
        if want != found:
            mismatches.append((index + 1, want, found))
    return mismatches


def describe_position(position: int, want: int | None, found: int | None) -> str:
    expected_text = (
        "expected nothing (an unexpected extra folio)" if want is None else f"expected folio {want}"
    )
    found_text = (
        "found nothing (the gathering ends here)" if found is None else f"found folio {found}"
    )
    return f"position {position}: {expected_text}, {found_text}"


def cmd_collation_check(args: argparse.Namespace) -> int:
    expected_raw = args.expected
    if expected_raw is None or not expected_raw.strip():
        raise ValidationError(
            error_block(
                "no --expected range was given, so there is nothing to collate against",
                ["give the folios you expect as an inclusive range, such as 1-4"],
                COLLATION_EXAMPLE,
            )
        )
    first, last = parse_expected_range(expected_raw)

    actual_raw = args.actual
    if actual_raw is None or not actual_raw.strip():
        raise ValidationError(
            error_block(
                "no --actual folio order was given",
                ["list the folios as they are found, in order, separated by commas"],
                COLLATION_EXAMPLE,
            )
        )
    actual = parse_actual_order(actual_raw)

    range_text = expected_raw.strip()
    expected = list(range(first, last + 1))
    mismatches = compare_positions(expected, actual)
    expected_line = f"folios {range_text} ({len(expected)} folios)"
    actual_line = f"{', '.join(str(value) for value in actual)} ({len(actual)} folios)"

    if not mismatches:
        out(f"Collation check: {style('PASS', ACCENT)}")
        out(f"  expected : {expected_line}")
        out(f"  found    : {actual_line}")
        out(f"  the folio order matches the expected range {range_text}")
        return EXIT_OK

    out(f"Collation check: {style('FAIL', ACCENT)}")
    out(f"  expected : {expected_line}")
    out(f"  found    : {actual_line}")
    for position, want, found in mismatches:
        out(f"  {describe_position(position, want, found)}")
    out(f"  {len(mismatches)} of {max(len(expected), len(actual))} positions out of order")
    out("  the gathering does not collate; nothing was changed - the checklist reports, it does not reorder")
    return EXIT_COLLATION_FAILED


# --------------------------------------------------------------------------
# Argument parser
# --------------------------------------------------------------------------
class QuillArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that routes usage failures through our own error block."""

    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def build_epilog() -> str:
    width = max(len(name) for name, _ in COMMAND_SUMMARY)
    lines = ["commands:"]
    lines.extend(f"  {name.ljust(width)}  {summary}" for name, summary in COMMAND_SUMMARY)
    lines.extend(
        [
            "",
            "examples:",
            "  quillmargin init --passphrase <phrase>",
            "  quillmargin folio set 3 --condition good --repair-flag patched --passphrase <phrase>",
            "  quillmargin folio show",
            "  quillmargin folio show 3",
            "  quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>",
            "  quillmargin recipe remove gum_arabic --passphrase <phrase>",
            "  quillmargin recipe show",
            "  quillmargin collation check --expected 1-4 --actual 1,2,4,3",
            "",
            "exit codes: 0 success | 1 collation failed | 2 validation or usage error "
            "| 3 passphrase rejected",
        ]
    )
    return "\n".join(lines)


def add_shared_options(parser: argparse.ArgumentParser, top_level: bool) -> None:
    """--state and --no-color are global; on sub-parsers they only record when passed."""
    parser.add_argument(
        "--state",
        metavar="PATH",
        default=None if top_level else argparse.SUPPRESS,
        help=(
            "path of the JSON state file "
            f"(default: ${STATE_ENV_VAR} or {DEFAULT_STATE_PATH})"
            if top_level
            else "path of the JSON state file"
        ),
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        default=False if top_level else argparse.SUPPRESS,
        help="never emit ANSI colour, even on a terminal",
    )


def sub_parser(
    container: Any,
    name: str,
    *,
    help_text: str,
    description: str,
) -> argparse.ArgumentParser:
    """Build a leaf sub-parser in the house style (shared options, epilog, help)."""
    parser = container.add_parser(
        name,
        help=help_text,
        description=description,
        epilog="exit codes: 0 success | 1 collation failed | 2 validation or usage error "
        "| 3 passphrase rejected\nsee 'quillmargin --help' for every command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_shared_options(parser, top_level=False)
    return parser


def build_parser() -> QuillArgumentParser:
    parser = QuillArgumentParser(
        prog="quillmargin",
        description=(
            "Quillmargin - vellum-folio condition field, ink recipe table and collation "
            "checklist for a manuscript-conservation workbench."
        ),
        epilog=build_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_shared_options(parser, top_level=True)
    parser.add_argument(
        "--version",
        action="version",
        version=f"quillmargin {__version__}",
    )

    groups = parser.add_subparsers(dest="group", metavar="<group>")

    init_parser = groups.add_parser(
        "init",
        help=COMMAND_SUMMARY[0][1],
        description="Create the state file and store only a salted PBKDF2 hash of the passphrase.",
        epilog="exit codes: 0 success | 2 validation or usage error",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_shared_options(init_parser, top_level=False)
    init_parser.add_argument(
        "--passphrase",
        metavar="PHRASE",
        default=None,
        help="operator passphrase for this state file (never written in plaintext)",
    )
    init_parser.set_defaults(func=cmd_init)

    folio_parser = groups.add_parser(
        "folio",
        help="vellum-folio condition field with repair flags",
        description=(
            "Record a folio's condition grade and repair flags, and read the field back "
            f"sorted by numeric folio id. Grades: {', '.join(CONDITION_GRADES)}. "
            f"Repair flags: {', '.join(REPAIR_FLAGS)}."
        ),
        epilog=build_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_shared_options(folio_parser, top_level=False)
    folio_commands = folio_parser.add_subparsers(dest="command", metavar="<command>")

    folio_set = sub_parser(
        folio_commands,
        "set",
        help_text=COMMAND_SUMMARY[1][1],
        description=(
            "Set a folio's condition grade and repair flags. --repair-flag is repeatable, "
            "is deduplicated and keeps the order given; --clear-repairs drops every flag "
            "first. Re-running on an existing folio keeps its flags unless --clear-repairs "
            "or new --repair-flag values are given. Requires the operator passphrase."
        ),
    )
    folio_set.add_argument("folio_id", metavar="<id>", help="positive whole folio number")
    folio_set.add_argument(
        "--condition",
        metavar="GRADE",
        default=None,
        help=f"condition grade: {', '.join(CONDITION_GRADES)} (required for a new folio)",
    )
    folio_set.add_argument(
        "--repair-flag",
        metavar="FLAG",
        action="append",
        default=[],
        help=f"repair flag to add: {', '.join(REPAIR_FLAGS)} (repeatable)",
    )
    folio_set.add_argument(
        "--clear-repairs",
        action="store_true",
        help="drop every repair flag from the folio before applying any --repair-flag",
    )
    folio_set.add_argument(
        "--passphrase",
        metavar="PHRASE",
        default=None,
        help="operator passphrase for this state file",
    )
    folio_set.set_defaults(func=cmd_folio_set)

    folio_show = sub_parser(
        folio_commands,
        "show",
        help_text=COMMAND_SUMMARY[2][1],
        description=(
            "Print every recorded folio with its grade and repair flags, sorted by numeric "
            "folio id, or a single folio when an id is given. Read-only: no passphrase needed."
        ),
    )
    folio_show.add_argument(
        "folio_id",
        metavar="<id>",
        nargs="?",
        default=None,
        help="show only this folio",
    )
    folio_show.set_defaults(func=cmd_folio_show)

    recipe_parser = groups.add_parser(
        "recipe",
        help="ink recipe table with per-batch ingredient weights",
        description=(
            "Maintain the ink recipe as a table of ingredient to grams per batch, with a "
            "recomputed total. Re-adding an existing ingredient replaces its weight."
        ),
        epilog=build_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_shared_options(recipe_parser, top_level=False)
    recipe_commands = recipe_parser.add_subparsers(dest="command", metavar="<command>")

    recipe_add = sub_parser(
        recipe_commands,
        "add",
        help_text=COMMAND_SUMMARY[3][1],
        description=(
            "Add an ingredient with its grams-per-batch weight, or replace the weight of an "
            "ingredient already on the table. Requires the operator passphrase."
        ),
    )
    recipe_add.add_argument("ingredient", metavar="<ingredient>", help="ingredient name")
    recipe_add.add_argument(
        "--weight",
        metavar="GRAMS",
        default=None,
        help="positive grams per batch; decimals are allowed (example: 12.5)",
    )
    recipe_add.add_argument(
        "--passphrase",
        metavar="PHRASE",
        default=None,
        help="operator passphrase for this state file",
    )
    recipe_add.set_defaults(func=cmd_recipe_add)

    recipe_remove = sub_parser(
        recipe_commands,
        "remove",
        help_text=COMMAND_SUMMARY[4][1],
        description=(
            "Delete an ingredient row from the ink recipe table. "
            "Requires the operator passphrase."
        ),
    )
    recipe_remove.add_argument("ingredient", metavar="<ingredient>", help="ingredient name")
    recipe_remove.add_argument(
        "--passphrase",
        metavar="PHRASE",
        default=None,
        help="operator passphrase for this state file",
    )
    recipe_remove.set_defaults(func=cmd_recipe_remove)

    recipe_show = sub_parser(
        recipe_commands,
        "show",
        help_text=COMMAND_SUMMARY[5][1],
        description=(
            "Print the ink recipe table sorted by ingredient name with a total row, or an "
            "empty-state invitation when the recipe is empty. "
            "Read-only: no passphrase needed."
        ),
    )
    recipe_show.set_defaults(func=cmd_recipe_show)

    collation_parser = groups.add_parser(
        "collation",
        help="collation checklist that verifies folio order",
        description=(
            "Compare the folio order found in a gathering against the expected range and "
            "report every position that breaks. Read-only: the state file is never opened."
        ),
        epilog=build_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_shared_options(collation_parser, top_level=False)
    collation_commands = collation_parser.add_subparsers(dest="command", metavar="<command>")

    collation_check = sub_parser(
        collation_commands,
        "check",
        help_text=COMMAND_SUMMARY[6][1],
        description=(
            "Verify the actual folio order against the expected inclusive range. Exits 0 when "
            "the order matches, 1 when it does not, 2 on a malformed argument. The state file "
            "is never opened."
        ),
    )
    collation_check.add_argument(
        "--expected",
        metavar="FIRST-LAST",
        default=None,
        help="inclusive expected folio range (example: 1-4)",
    )
    collation_check.add_argument(
        "--actual",
        metavar="LIST",
        default=None,
        help="folios as found, in reading order (example: 1,2,4,3)",
    )
    collation_check.set_defaults(func=cmd_collation_check)

    return parser


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def report_usage_error(message: str) -> int:
    width = max(len(name) for name, _ in COMMAND_SUMMARY)
    lines = [f"error: {message}", "", "available commands:"]
    lines.extend(f"  {name.ljust(width)}  {summary}" for name, summary in COMMAND_SUMMARY)
    lines.extend(
        [
            "",
            "example: quillmargin collation check --expected 1-4 --actual 1,2,3,4",
            "run 'quillmargin --help' for the full usage of every command",
        ]
    )
    emit_error("\n".join(lines))
    return EXIT_VALIDATION


def silence_broken_pipe() -> None:
    """Point stdout at /dev/null so interpreter shutdown does not re-raise the error."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except OSError as exc:  # pragma: no cover - only reachable on an exotic platform
        print(f"warning: could not silence a closed stdout: {exc}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; a closed stdout (`... | head`) is not an error worth a traceback."""
    try:
        code = run_cli(argv)
        sys.stdout.flush()  # surface a closed pipe here, not during interpreter shutdown
        return code
    except BrokenPipeError:
        silence_broken_pipe()
        return 141


def run_cli(argv: Sequence[str] | None = None) -> int:
    global _COLOUR_ENABLED

    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except UsageError as exc:
        return report_usage_error(str(exc))

    _COLOUR_ENABLED = colour_enabled(bool(getattr(args, "no_color", False)))

    handler = getattr(args, "func", None)
    if handler is None:
        if args.group is None:
            parser.print_help()
            return EXIT_OK
        available = {"folio": "set, show", "recipe": "add, remove, show", "collation": "check"}
        return report_usage_error(
            f"'quillmargin {args.group}' needs a command ({available.get(args.group, '')})"
        )

    try:
        return handler(args)
    except QuillError as exc:
        emit_error(exc.message)
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
