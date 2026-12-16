"""Test suite for the Quillmargin command-line tool.

Run with either:
    python3 -m unittest discover -s tests
    python3 -m pytest tests

Every test drives the real CLI through a subprocess against its own temporary
state file, so exit codes, stream routing and atomic persistence are exercised
exactly as a user would see them.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "quillmargin.py"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quillmargin  # noqa: E402  (path set up above)

PASSPHRASE = "vellum"
EXIT_OK = 0
EXIT_COLLATION_FAILED = 1
EXIT_VALIDATION = 2
EXIT_PASSPHRASE = 3


class CliTestCase(unittest.TestCase):
    """Base class: one temp directory and one state file per test."""

    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="quillmargin-test-"))
        self.state = self.tmpdir / "state.json"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def run_cli(
        self,
        *args: str,
        state: Path | str | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(CLI), "--state", str(state or self.state), *args]
        environment = dict(os.environ)
        environment.pop("QUILLMARGIN_STATE", None)
        environment.pop("QUILLMARGIN_STATE_ROOT", None)
        if env:
            environment.update(env)
        return subprocess.run(
            command,
            cwd=str(self.tmpdir),
            capture_output=True,
            text=True,
            timeout=120,
            env=environment,
        )

    def init_state(self, passphrase: str = PASSPHRASE) -> None:
        result = self.run_cli("init", "--passphrase", passphrase)
        self.assertEqual(EXIT_OK, result.returncode, result.stderr)

    def combined(self, result: subprocess.CompletedProcess[str]) -> str:
        return result.stdout + result.stderr

    def assert_no_temp_files(self) -> None:
        leftovers = [path.name for path in self.tmpdir.iterdir() if ".tmp-" in path.name]
        self.assertEqual([], leftovers, "atomic write left a temp file behind")


class InitTests(CliTestCase):
    def test_init_creates_state_file(self) -> None:
        result = self.run_cli("init", "--passphrase", PASSPHRASE)
        self.assertEqual(EXIT_OK, result.returncode)
        self.assertTrue(self.state.exists())
        self.assertIn("state file created", result.stdout)
        self.assertIn("need --passphrase", result.stdout)
        self.assert_no_temp_files()

    def test_init_refuses_to_overwrite_existing_state(self) -> None:
        self.init_state()
        before = self.state.read_bytes()

        result = self.run_cli("init", "--passphrase", "other")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("already exists", result.stderr)
        self.assertEqual("", result.stdout)
        self.assertEqual(before, self.state.read_bytes())

    def test_plaintext_passphrase_never_reaches_disk(self) -> None:
        self.init_state()

        stored = self.state.read_text(encoding="utf-8")

        self.assertNotIn(PASSPHRASE, stored)
        payload = json.loads(stored)
        self.assertEqual(64, len(payload["passphrase_hash"]))
        self.assertEqual(32, len(payload["passphrase_salt"]))
        self.assertEqual("pbkdf2_hmac_sha256", payload["passphrase_algorithm"])

    def test_passphrase_is_never_echoed_by_init(self) -> None:
        result = self.run_cli("init", "--passphrase", "secret-operator-phrase")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertNotIn("secret-operator-phrase", self.combined(result))

    def test_init_without_passphrase_is_a_validation_error(self) -> None:
        result = self.run_cli("init")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("no passphrase", result.stderr)
        self.assertFalse(self.state.exists())

    def test_corrupt_state_file_names_the_file(self) -> None:
        self.state.write_text("not json {{{", encoding="utf-8")

        for args in (("recipe", "show"), ("folio", "show")):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(EXIT_VALIDATION, result.returncode)
                self.assertIn("state.json", result.stderr)
                self.assertIn("not valid JSON", result.stderr)
                self.assertNotIn("Traceback", self.combined(result))

    def test_mutating_command_without_state_file_exits_2(self) -> None:
        result = self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5",
                              "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("not initialised", result.stderr)
        self.assertIn("quillmargin init --passphrase", result.stderr)
        self.assertFalse(self.state.exists())


class RecipeTests(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.init_state()

    def test_empty_recipe_show_invites_a_first_ingredient(self) -> None:
        result = self.run_cli("recipe", "show")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertIn("empty", result.stdout)
        self.assertIn("recipe add", result.stdout)
        self.assertIn("--weight 12.5", result.stdout)

    def test_add_then_show_prints_row_and_total(self) -> None:
        added = self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5",
                             "--passphrase", PASSPHRASE)
        shown = self.run_cli("recipe", "show")

        self.assertEqual(EXIT_OK, added.returncode)
        self.assertEqual(EXIT_OK, shown.returncode)
        self.assertIn("gum_arabic", shown.stdout)
        self.assertIn("12.5 g", shown.stdout)
        self.assertIn("total (1 ingredient)", shown.stdout)
        self.assertEqual(1, shown.stdout.count("gum_arabic"))
        self.assertIn("12.5 g per batch", added.stdout)

    def test_readding_replaces_weight_instead_of_duplicating(self) -> None:
        self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5", "--passphrase", PASSPHRASE)

        again = self.run_cli("recipe", "add", "gum_arabic", "--weight", "20",
                             "--passphrase", PASSPHRASE)
        shown = self.run_cli("recipe", "show")

        self.assertEqual(EXIT_OK, again.returncode)
        self.assertIn("updated", again.stdout)
        self.assertEqual(1, shown.stdout.count("gum_arabic"))
        self.assertIn("20 g", shown.stdout)
        self.assertNotIn("12.5 g", shown.stdout)
        self.assertIn("total (1 ingredient)", shown.stdout)

    def test_remove_deletes_the_row_and_restores_empty_state(self) -> None:
        self.run_cli("recipe", "add", "oak_gall", "--weight", "8", "--passphrase", PASSPHRASE)

        removed = self.run_cli("recipe", "remove", "oak_gall", "--passphrase", PASSPHRASE)
        shown = self.run_cli("recipe", "show")

        self.assertEqual(EXIT_OK, removed.returncode)
        self.assertIn("removed", removed.stdout)
        self.assertNotIn("oak_gall", shown.stdout)
        self.assertIn("empty", shown.stdout)
        self.assertEqual(EXIT_OK, shown.returncode)

    def test_recipe_rows_are_sorted_by_ingredient_name(self) -> None:
        for name, weight in (("oak_gall", "8"), ("gum_arabic", "12.5"), ("copperas", "3")):
            self.run_cli("recipe", "add", name, "--weight", weight, "--passphrase", PASSPHRASE)

        shown = self.run_cli("recipe", "show")

        body = shown.stdout.splitlines()
        positions = {name: next(i for i, line in enumerate(body) if line.startswith(name))
                     for name in ("copperas", "gum_arabic", "oak_gall")}
        self.assertLess(positions["copperas"], positions["gum_arabic"])
        self.assertLess(positions["gum_arabic"], positions["oak_gall"])
        self.assertIn("23.5 g", shown.stdout)

    def test_invalid_weights_are_rejected_and_nothing_is_stored(self) -> None:
        for weight in ("-3", "abc", "0", "nan", "inf"):
            with self.subTest(weight=weight):
                before = self.state.read_bytes()
                result = self.run_cli("recipe", "add", "gum_arabic", "--weight", weight,
                                      "--passphrase", PASSPHRASE)

                self.assertEqual(EXIT_VALIDATION, result.returncode)
                self.assertIn(weight, result.stderr)
                self.assertIn("positive number of grams", result.stderr)
                self.assertEqual("", result.stdout)
                self.assertEqual(before, self.state.read_bytes())

    def test_missing_weight_is_a_validation_error(self) -> None:
        result = self.run_cli("recipe", "add", "gum_arabic", "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("--weight", result.stderr)

    def test_removing_an_unknown_ingredient_names_it(self) -> None:
        self.run_cli("recipe", "add", "oak_gall", "--weight", "8", "--passphrase", PASSPHRASE)
        before = self.state.read_bytes()

        result = self.run_cli("recipe", "remove", "vitriol", "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("vitriol", result.stderr)
        self.assertIn("not in the ink recipe", result.stderr)
        self.assertEqual(before, self.state.read_bytes())

    def test_wrong_passphrase_is_rejected_with_one_message(self) -> None:
        before = self.state.read_bytes()

        result = self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5",
                              "--passphrase", "wrong")

        self.assertEqual(EXIT_PASSPHRASE, result.returncode)
        self.assertIn("could not be accepted", result.stderr)
        self.assertEqual(1, result.stderr.count("error:"))
        self.assertEqual("", result.stdout)
        self.assertEqual(before, self.state.read_bytes())

    def test_missing_passphrase_matches_the_wrong_passphrase_message(self) -> None:
        wrong = self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5",
                             "--passphrase", "wrong")
        missing = self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5")

        self.assertEqual(EXIT_PASSPHRASE, missing.returncode)
        self.assertEqual(wrong.stderr, missing.stderr)

    def test_recipe_show_needs_no_passphrase(self) -> None:
        self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5", "--passphrase", PASSPHRASE)

        result = self.run_cli("recipe", "show")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertNoError(result)

    def assertNoError(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual("", result.stderr)


class CollationTests(CliTestCase):
    def test_matching_order_passes_with_exit_0(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-4", "--actual", "1,2,3,4")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertIn("PASS", result.stdout)
        self.assertIn("matches the expected range", result.stdout)

    def test_swapped_folios_fail_with_exit_1_and_positions(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-4", "--actual", "1,2,4,3")

        self.assertEqual(EXIT_COLLATION_FAILED, result.returncode)
        self.assertIn("FAIL", result.stdout)
        self.assertIn("position 3: expected folio 3, found folio 4", result.stdout)
        self.assertIn("position 4: expected folio 4, found folio 3", result.stdout)
        self.assertNotIn("position 1", result.stdout)
        self.assertNotIn("position 2", result.stdout)

    def test_missing_expected_invites_a_range(self) -> None:
        result = self.run_cli("collation", "check")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("no --expected", result.stderr)
        self.assertIn("1-4", result.stderr)
        self.assertEqual("", result.stdout)

    def test_empty_actual_is_a_validation_error(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-4", "--actual", " ")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("no --actual", result.stderr)

    def test_malformed_expected_names_the_value(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "x-y", "--actual", "1,2")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("x-y", result.stderr)
        self.assertIn("example:", result.stderr)

    def test_reversed_range_names_the_value(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "4-1", "--actual", "1,2")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("4-1", result.stderr)
        self.assertIn("comes before", result.stderr)

    def test_non_integer_actual_names_the_value(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-3", "--actual", "1,2,abc")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("abc", result.stderr)
        self.assertIn("example:", result.stderr)

    def test_negative_actual_entry_names_the_value(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-2", "--actual", "1,-2")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("-2", result.stderr)

    def test_short_gathering_reports_missing_folios(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-4", "--actual", "1,2")

        self.assertEqual(EXIT_COLLATION_FAILED, result.returncode)
        self.assertIn("position 3: expected folio 3, found nothing", result.stdout)
        self.assertIn("position 4: expected folio 4, found nothing", result.stdout)

    def test_extra_folio_is_reported(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-2", "--actual", "1,2,3")

        self.assertEqual(EXIT_COLLATION_FAILED, result.returncode)
        self.assertIn("expected nothing", result.stdout)
        self.assertIn("found folio 3", result.stdout)

    def test_collation_check_never_touches_the_state_file(self) -> None:
        self.init_state()
        self.run_cli("folio", "set", "1", "--condition", "good", "--passphrase", PASSPHRASE)
        self.run_cli("recipe", "add", "gum_arabic", "--weight", "12.5", "--passphrase", PASSPHRASE)
        before = self.state.read_bytes()

        result = self.run_cli("collation", "check", "--expected", "1-4", "--actual", "1,2,4,3")
        after = self.state.read_bytes()

        self.assertEqual(EXIT_COLLATION_FAILED, result.returncode)
        self.assertEqual(before, after)

    def test_collation_check_works_without_any_state_file(self) -> None:
        result = self.run_cli("collation", "check", "--expected", "1-2", "--actual", "1,2")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertFalse(self.state.exists())


class FolioTests(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.init_state()

    def test_empty_folio_field_invites_a_first_folio(self) -> None:
        result = self.run_cli("folio", "show")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertIn("No folios recorded yet", result.stdout)
        self.assertIn("folio set 1 --condition good", result.stdout)

    def test_set_records_condition_and_ordered_flags(self) -> None:
        saved = self.run_cli("folio", "set", "3", "--condition", "good",
                             "--repair-flag", "patched", "--repair-flag", "resewn",
                             "--passphrase", PASSPHRASE)
        shown = self.run_cli("folio", "show", "3")

        self.assertEqual(EXIT_OK, saved.returncode)
        self.assertEqual(EXIT_OK, shown.returncode)
        self.assertIn("folio 3 recorded", saved.stdout)
        self.assertIn("condition    : good", saved.stdout)
        self.assertIn("repair flags : patched, resewn", saved.stdout)
        self.assertIn("3 │ good", shown.stdout)
        self.assertIn("patched, resewn", shown.stdout)

    def test_repeated_flags_are_deduplicated_in_order(self) -> None:
        result = self.run_cli("folio", "set", "2", "--condition", "fair",
                              "--repair-flag", "washed", "--repair-flag", "trimmed",
                              "--repair-flag", "washed", "--passphrase", PASSPHRASE)

        self.assertIn("repair flags : washed, trimmed", result.stdout)

    def test_clear_repairs_keeps_the_condition(self) -> None:
        self.run_cli("folio", "set", "3", "--condition", "good", "--repair-flag", "patched",
                     "--repair-flag", "resewn", "--passphrase", PASSPHRASE)

        cleared = self.run_cli("folio", "set", "3", "--clear-repairs", "--passphrase", PASSPHRASE)
        shown = self.run_cli("folio", "show")

        self.assertEqual(EXIT_OK, cleared.returncode)
        self.assertIn("repair flags : none", cleared.stdout)
        self.assertIn("3 │ good", shown.stdout)
        self.assertIn("none", shown.stdout)
        self.assertNotIn("patched", shown.stdout)

    def test_condition_change_keeps_existing_flags(self) -> None:
        self.run_cli("folio", "set", "5", "--condition", "good", "--repair-flag", "patched",
                     "--passphrase", PASSPHRASE)

        result = self.run_cli("folio", "set", "5", "--condition", "poor",
                              "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertIn("condition    : poor", result.stdout)
        self.assertIn("repair flags : patched", result.stdout)

    def test_unknown_grade_lists_allowed_grades(self) -> None:
        before = self.state.read_bytes()

        result = self.run_cli("folio", "set", "3", "--condition", "mint",
                              "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("mint", result.stderr)
        self.assertIn("fine, good, fair, poor", result.stderr)
        self.assertEqual(before, self.state.read_bytes())

    def test_unknown_repair_flag_lists_allowed_flags(self) -> None:
        before = self.state.read_bytes()

        result = self.run_cli("folio", "set", "3", "--condition", "good",
                              "--repair-flag", "glued", "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("glued", result.stderr)
        self.assertIn("patched, rebacked, resewn, washed, trimmed", result.stderr)
        self.assertEqual(before, self.state.read_bytes())

    def test_invalid_folio_ids_are_rejected(self) -> None:
        for folio_id in ("abc", "0", "-2", "3.5"):
            with self.subTest(folio_id=folio_id):
                result = self.run_cli("folio", "set", folio_id, "--condition", "good",
                                      "--passphrase", PASSPHRASE)

                self.assertEqual(EXIT_VALIDATION, result.returncode)
                self.assertIn(folio_id, result.stderr)
                self.assertIn("invalid folio id", result.stderr)

    def test_new_folio_without_condition_is_rejected(self) -> None:
        result = self.run_cli("folio", "set", "7", "--passphrase", PASSPHRASE)

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("condition grade is required", result.stderr)
        self.assertIn("fine, good, fair, poor", result.stderr)

    def test_folios_are_listed_in_numeric_order(self) -> None:
        for folio_id, grade in (("10", "poor"), ("2", "fair"), ("1", "fine")):
            self.run_cli("folio", "set", folio_id, "--condition", grade,
                         "--passphrase", PASSPHRASE)

        shown = self.run_cli("folio", "show")

        body = [line.split("│")[0].strip() for line in shown.stdout.splitlines()[2:]]
        self.assertEqual(["1", "2", "10"], [cell for cell in body if cell.isdigit()])

    def test_wrong_passphrase_on_folio_set_exits_3(self) -> None:
        before = self.state.read_bytes()

        result = self.run_cli("folio", "set", "3", "--condition", "good",
                              "--passphrase", "nope")

        self.assertEqual(EXIT_PASSPHRASE, result.returncode)
        self.assertIn("could not be accepted", result.stderr)
        self.assertEqual(1, result.stderr.count("error:"))
        self.assertEqual(before, self.state.read_bytes())

    def test_unknown_folio_show_names_the_id(self) -> None:
        self.run_cli("folio", "set", "1", "--condition", "good", "--passphrase", PASSPHRASE)

        result = self.run_cli("folio", "show", "99")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("99", result.stderr)
        self.assertIn("recorded folios: 1", result.stderr)

    def test_folio_show_needs_no_passphrase(self) -> None:
        self.run_cli("folio", "set", "1", "--condition", "good", "--passphrase", PASSPHRASE)

        result = self.run_cli("folio", "show")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertEqual("", result.stderr)

    def test_failed_write_leaves_the_state_file_unchanged(self) -> None:
        self.run_cli("folio", "set", "1", "--condition", "good", "--passphrase", PASSPHRASE)
        before = self.state.read_bytes()

        self.run_cli("folio", "set", "1", "--condition", "mint", "--passphrase", PASSPHRASE)
        self.run_cli("folio", "set", "1", "--condition", "poor", "--passphrase", "wrong")

        self.assertEqual(before, self.state.read_bytes())
        self.assert_no_temp_files()


class StateRootTests(CliTestCase):
    """--state is resolved inside a fixed state root and may not escape it."""

    def outside_name(self) -> str:
        """A filename in the parent directory of the temp dir (outside the root)."""
        return f"quillmargin-escape-{os.urandom(4).hex()}.json"

    def test_relative_escape_is_rejected_and_creates_nothing(self) -> None:
        escape = self.tmpdir.parent / self.outside_name()
        result = self.run_cli("init", "--passphrase", PASSPHRASE,
                              state=f"../{escape.name}")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn(escape.name, result.stderr)
        self.assertIn("outside the state root", result.stderr)
        self.assertFalse(escape.exists())
        self.assertEqual([], list(self.tmpdir.iterdir()))

    def test_nested_escape_is_rejected(self) -> None:
        escape = self.tmpdir.parent / self.outside_name()
        result = self.run_cli("init", "--passphrase", PASSPHRASE,
                              state=f"sub/../../{escape.name}")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("outside the state root", result.stderr)
        self.assertFalse(escape.exists())

    def test_absolute_path_inside_the_root_is_accepted(self) -> None:
        result = self.run_cli("init", "--passphrase", PASSPHRASE, state=str(self.state))

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertTrue(self.state.exists())

    def test_absolute_path_outside_the_root_is_rejected(self) -> None:
        other_root = Path(tempfile.mkdtemp(prefix="quillmargin-other-"))
        self.addCleanup(shutil.rmtree, other_root, True)
        outside = other_root / "state.json"

        result = self.run_cli("init", "--passphrase", PASSPHRASE, state=str(outside))

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("outside the state root", result.stderr)
        self.assertFalse(outside.exists())

    def test_state_root_env_var_allows_another_directory(self) -> None:
        other_root = Path(tempfile.mkdtemp(prefix="quillmargin-root-"))
        self.addCleanup(shutil.rmtree, other_root, True)

        result = self.run_cli("init", "--passphrase", PASSPHRASE, state="state.json",
                             env={"QUILLMARGIN_STATE_ROOT": str(other_root)})

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertTrue((other_root / "state.json").exists())

    def test_state_path_that_is_a_directory_is_rejected(self) -> None:
        result = self.run_cli("init", "--passphrase", PASSPHRASE, state=".")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("is a directory", result.stderr)

    def test_default_state_path_lives_in_the_state_root(self) -> None:
        command = [sys.executable, str(CLI), "init", "--passphrase", PASSPHRASE]
        environment = dict(os.environ)
        environment.pop("QUILLMARGIN_STATE", None)
        environment.pop("QUILLMARGIN_STATE_ROOT", None)

        result = subprocess.run(command, cwd=str(self.tmpdir), capture_output=True, text=True,
                                timeout=120, env=environment)

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertTrue((self.tmpdir / "quillmargin_state.json").exists())


class HelpAndUsageTests(CliTestCase):
    def run_raw(self, *args: str) -> subprocess.CompletedProcess[str]:
        environment = dict(os.environ)
        environment.pop("QUILLMARGIN_STATE", None)
        environment.pop("QUILLMARGIN_STATE_ROOT", None)
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=str(self.tmpdir),
            capture_output=True,
            text=True,
            timeout=120,
            env=environment,
        )

    def test_help_lists_every_command_and_the_state_option(self) -> None:
        result = self.run_raw("--help")

        self.assertEqual(EXIT_OK, result.returncode)
        for command in ("init", "folio set", "folio show", "recipe add", "recipe remove",
                        "recipe show", "collation check"):
            self.assertIn(command, result.stdout)
        self.assertIn("--state", result.stdout)
        self.assertIn("exit codes", result.stdout)

    def test_every_group_has_its_own_help(self) -> None:
        for args in (("init", "--help"), ("folio", "--help"), ("folio", "set", "--help"),
                     ("folio", "show", "--help"), ("recipe", "--help"),
                     ("recipe", "add", "--help"), ("recipe", "remove", "--help"),
                     ("recipe", "show", "--help"), ("collation", "--help"),
                     ("collation", "check", "--help")):
            with self.subTest(args=args):
                result = self.run_raw(*args)
                self.assertEqual(EXIT_OK, result.returncode)
                self.assertIn("usage: quillmargin", result.stdout)

    def test_mistyped_command_lists_available_commands(self) -> None:
        result = self.run_raw("folios", "show")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("available commands", result.stderr)
        self.assertIn("collation check", result.stderr)
        self.assertIn("example: quillmargin", result.stderr)
        self.assertEqual("", result.stdout)

    def test_group_without_a_command_exits_2(self) -> None:
        result = self.run_raw("recipe")

        self.assertEqual(EXIT_VALIDATION, result.returncode)
        self.assertIn("needs a command", result.stderr)

    def test_bare_invocation_prints_help_and_exits_0(self) -> None:
        result = self.run_raw()

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertIn("usage: quillmargin", result.stdout)

    def test_version_is_available(self) -> None:
        result = self.run_raw("--version")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertIn("quillmargin", result.stdout)

    def test_no_ansi_escapes_when_output_is_not_a_terminal(self) -> None:
        self.init_state()
        result = self.run_raw("--state", str(self.state), "recipe", "show")

        self.assertNotIn("\x1b[", result.stdout)

    def test_no_color_flag_is_accepted_anywhere(self) -> None:
        self.init_state()
        result = self.run_raw("--state", str(self.state), "recipe", "show", "--no-color")

        self.assertEqual(EXIT_OK, result.returncode)
        self.assertNotIn("\x1b[", result.stdout)


class HelperTests(unittest.TestCase):
    """Direct unit tests for the pure helpers."""

    def test_format_grams_trims_trailing_zeroes(self) -> None:
        self.assertEqual("12.5 g", quillmargin.format_grams(12.5))
        self.assertEqual("20 g", quillmargin.format_grams(20.0))
        self.assertEqual("0.125 g", quillmargin.format_grams(0.125))

    def test_render_table_aligns_columns(self) -> None:
        items = quillmargin.render_table(
            ("Folio", "Condition"),
            [("1", "fine"), ("10", "poor")],
            ("right", "left"),
        )
        lines = [text for _, text in items]

        self.assertEqual("Folio │ Condition", lines[0])
        self.assertEqual(len(lines[0]), len(lines[1].replace("┼", "─")))
        self.assertEqual("    1 │ fine", lines[2])
        self.assertEqual("   10 │ poor", lines[3])

    def test_compare_positions_reports_only_the_mismatches(self) -> None:
        mismatches = quillmargin.compare_positions([1, 2, 3, 4], [1, 2, 4, 3])

        self.assertEqual([3, 4], [position for position, _, _ in mismatches])
        self.assertEqual((3, 3, 4), mismatches[0])
        self.assertEqual((4, 4, 3), mismatches[1])

    def test_parse_expected_range_accepts_and_rejects(self) -> None:
        self.assertEqual((1, 4), quillmargin.parse_expected_range("1-4"))
        self.assertEqual((7, 7), quillmargin.parse_expected_range(" 7 - 7 "))
        for raw in ("x-y", "4-1", "1", "", "1-2-3"):
            with self.subTest(raw=raw):
                with self.assertRaises(quillmargin.ValidationError):
                    quillmargin.parse_expected_range(raw)

    def test_parse_actual_order_rejects_non_integers(self) -> None:
        self.assertEqual([1, 2, 4, 3], quillmargin.parse_actual_order("1,2,4,3"))
        for raw in ("abc", "1,,2", "1,2,", "1,x,3", "1,0"):
            with self.subTest(raw=raw):
                with self.assertRaises(quillmargin.ValidationError):
                    quillmargin.parse_actual_order(raw)

    def test_validation_error_carries_the_exit_code(self) -> None:
        self.assertEqual(2, quillmargin.ValidationError("bad").exit_code)
        self.assertEqual(3, quillmargin.PassphraseError("bad").exit_code)

    def test_passphrase_hash_is_salted(self) -> None:
        first_salt, first_hash = quillmargin.build_passphrase_record("vellum")
        second_salt, second_hash = quillmargin.build_passphrase_record("vellum")

        self.assertNotEqual(first_salt, second_salt)
        self.assertNotEqual(first_hash, second_hash)
        self.assertEqual(
            quillmargin.derive_hash("vellum", first_salt, quillmargin.PBKDF2_ITERATIONS),
            first_hash,
        )


if __name__ == "__main__":
    unittest.main()
