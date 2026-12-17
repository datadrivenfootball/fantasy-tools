"""JEG-1170: the test-core shards must together run exactly test-core.

preview.yml runs `make validate` as `make validate-base` in one job plus test-core-shard-N in
parallel matrix jobs (the single job took ~26 minutes). pages.yml uses the same split.
A test-core line in two shards runs twice; a line in none is silently dropped from the PR gate.
Both fail here, as does validate drifting from validate-base + test-core, or the preview matrix
not listing exactly the shards the Makefile defines.

JEG-1755: test-core ends with `python3 tests/registry/run.py --all` and each shard ends with
`python3 tests/registry/run.py --shard N`.  These are intentionally asymmetric (--all vs
--shard N), so they are excluded from the symmetric shard-union check and validated separately
by registry_problems().
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREVIEW = ".github/workflows/preview.yml"
PAGES = ".github/workflows/pages.yml"

# Matches the registry runner lines added by JEG-1755 so they can be treated
# separately from the symmetric shard-union check.
_REGISTRY_RUNNER_RE = re.compile(r"^python3 tests/registry/run\.py ")


def recipe_lines(makefile_text, target):
    """A target's recipe commands, in order (comments and blank lines dropped, duplicates kept)."""
    lines = makefile_text.splitlines()
    start = next(i for i, line in enumerate(lines) if re.match(rf"{re.escape(target)}\s*:", line))
    out = []
    for line in lines[start + 1:]:
        if not line.startswith("\t"):
            break
        cmd = line.strip()
        if cmd and not cmd.startswith("#"):
            out.append(cmd)
    return out


def prerequisites(makefile_text, target):
    m = re.search(rf"^{re.escape(target)}:([^\n]*)$", makefile_text, re.M)
    return m.group(1).split() if m else None


def shard_targets(makefile_text):
    nums = sorted(int(n) for n in re.findall(r"^test-core-shard-(\d+):", makefile_text, re.M))
    return [f"test-core-shard-{n}" for n in nums]


def shard_problems(makefile_text):
    """Check that the union of all shard commands equals test-core (registry lines excluded)."""
    full = [cmd for cmd in recipe_lines(makefile_text, "test-core")
            if not _REGISTRY_RUNNER_RE.match(cmd)]
    found, seen = [], {}
    for target in shard_targets(makefile_text):
        for cmd in recipe_lines(makefile_text, target):
            if _REGISTRY_RUNNER_RE.match(cmd):
                continue
            if cmd in seen:
                found.append(f"{cmd}: in {seen[cmd]} and {target}" if seen[cmd] != target else f"{cmd}: twice in {target}")
            seen.setdefault(cmd, target)
    for cmd in full:
        if cmd not in seen:
            found.append(f"{cmd}: in test-core but in no shard")
    for cmd in seen:
        if cmd not in full:
            found.append(f"{cmd}: in a shard but not in test-core")
    if len(full) != len(set(full)):
        found.append("test-core runs a line twice")
    return found


def registry_problems(makefile_text):
    """Check that registry runner lines are present and correct (JEG-1755).

    test-core must end with exactly one `python3 tests/registry/run.py --all`.
    Each test-core-shard-N must end with exactly one `python3 tests/registry/run.py --shard N`.
    """
    found = []
    core_registry = [cmd for cmd in recipe_lines(makefile_text, "test-core")
                     if _REGISTRY_RUNNER_RE.match(cmd)]
    if core_registry != ["python3 tests/registry/run.py --all"]:
        found.append(
            f"test-core must have exactly one registry line "
            f"'python3 tests/registry/run.py --all'; got {core_registry}"
        )
    for target in shard_targets(makefile_text):
        n = target.rsplit("-", 1)[1]
        expected = f"python3 tests/registry/run.py --shard {n}"
        shard_registry = [cmd for cmd in recipe_lines(makefile_text, target)
                          if _REGISTRY_RUNNER_RE.match(cmd)]
        if shard_registry != [expected]:
            found.append(
                f"{target} must have exactly one registry line '{expected}'; "
                f"got {shard_registry}"
            )
    return found


def validate_problems(makefile_text):
    validate, base = prerequisites(makefile_text, "validate"), prerequisites(makefile_text, "validate-base")
    if validate is None or base is None:
        return ["validate and validate-base must both exist"]
    if "test-core" not in validate:
        return ["validate must run test-core"]
    if [p for p in validate if p != "test-core"] != base:
        return [f"validate minus test-core {[p for p in validate if p != 'test-core']} != validate-base {base}"]
    if recipe_lines(makefile_text, "validate") or recipe_lines(makefile_text, "validate-base"):
        return ["validate and validate-base must have no recipe of their own"]
    return []


def matrix_problems(makefile_text, preview_text, workflow="preview.yml"):
    m = re.search(r"^\s+shard:\s*\[([^\]]*)\]", preview_text, re.M)
    if not m:
        return [f"{workflow} has no shard matrix"]
    listed = sorted(int(n) for n in re.findall(r"\d+", m.group(1)))
    defined = sorted(int(t.rsplit("-", 1)[1]) for t in shard_targets(makefile_text))
    if listed != defined:
        return [f"{workflow} matrix shards {listed} != Makefile shards {defined}"]
    if "make test-core-shard-${{ matrix.shard }}" not in preview_text:
        return [workflow + " must run make test-core-shard-${{ matrix.shard }}"]
    return []


class ValidateShardsTest(unittest.TestCase):
    def setUp(self):
        self.makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.preview = (ROOT / PREVIEW).read_text(encoding="utf-8")
        self.pages = (ROOT / PAGES).read_text(encoding="utf-8")

    def test_shards_union_equals_test_core_without_overlap(self):
        self.assertEqual([], shard_problems(self.makefile))

    def test_validate_is_validate_base_plus_test_core(self):
        self.assertEqual([], validate_problems(self.makefile))

    def test_preview_matrix_lists_exactly_the_shards(self):
        self.assertEqual([], matrix_problems(self.makefile, self.preview))

    def test_pages_matrix_lists_exactly_the_shards(self):
        self.assertEqual([], matrix_problems(self.makefile, self.pages, "pages.yml"))

    def test_pages_matrix_missing_extra_duplicate_and_wrong_target_are_caught(self):
        for old, new in (("shard: [1, 2, 3, 4, 5]", "shard: [1, 2, 3, 4]"),
                         ("shard: [1, 2, 3, 4, 5]", "shard: [1, 2, 3, 4, 5, 99]"),
                         ("shard: [1, 2, 3, 4, 5]", "shard: [1, 2, 3, 4, 5, 5]"),
                         ("make test-core-shard-${{ matrix.shard }}", "make test-core-shard-1")):
            with self.subTest(new=new):
                broken = self.pages.replace(old, new, 1)
                self.assertNotEqual(self.pages, broken)
                self.assertTrue(matrix_problems(self.makefile, broken, "pages.yml"))

    def test_there_are_several_non_empty_shards(self):
        shards = shard_targets(self.makefile)
        self.assertGreaterEqual(len(shards), 3)
        for t in shards:
            self.assertGreater(len(recipe_lines(self.makefile, t)), 5, t)

    def test_a_line_dropped_from_every_shard_is_caught(self):
        victim = recipe_lines(self.makefile, "test-core-shard-2")[0]
        head, sep, tail = self.makefile.partition("test-core-shard-2:\n")
        broken = head + sep + tail.replace(f"\t{victim}\n", "", 1)
        self.assertNotEqual(self.makefile, broken)
        self.assertEqual([f"{victim}: in test-core but in no shard"], shard_problems(broken))

    def test_a_line_in_two_shards_is_caught(self):
        victim = recipe_lines(self.makefile, "test-core-shard-1")[0]
        broken = self.makefile.replace("test-core-shard-2:\n", f"test-core-shard-2:\n\t{victim}\n", 1)
        self.assertEqual([f"{victim}: in test-core-shard-1 and test-core-shard-2"], shard_problems(broken))

    def test_a_line_only_in_a_shard_is_caught(self):
        extra = "python3 -m unittest tests.test_brand_new_core"
        broken = self.makefile.replace("test-core-shard-3:\n", f"test-core-shard-3:\n\t{extra}\n", 1)
        self.assertEqual([f"{extra}: in a shard but not in test-core"], shard_problems(broken))

    def test_a_line_added_to_test_core_only_is_caught(self):
        extra = "python3 -m unittest tests.test_brand_new_core"
        broken = self.makefile.replace("test-core:\n", f"test-core:\n\t{extra}\n", 1)
        self.assertEqual([f"{extra}: in test-core but in no shard"], shard_problems(broken))

    def test_a_dropped_shard_target_is_caught(self):
        last = shard_targets(self.makefile)[-1]
        broken = self.makefile.replace(f"{last}:\n", "not-a-shard:\n", 1)
        self.assertTrue(any("in no shard" in p for p in shard_problems(broken)))
        self.assertTrue(matrix_problems(broken, self.preview))

    def test_validate_drift_from_validate_base_is_caught(self):
        broken = self.makefile.replace(
            "validate: reference sync guard-harness test-core value-check-compare test-integration\n",
            "validate: reference sync guard-harness test-core value-check-compare test-integration lint\n", 1)
        self.assertNotEqual(self.makefile, broken)
        self.assertTrue(validate_problems(broken))
        broken = self.makefile.replace("validate-base: reference sync guard-harness",
                                       "validate-base: reference sync", 1)
        self.assertNotEqual(self.makefile, broken)
        self.assertTrue(validate_problems(broken))

    def test_validate_without_test_core_is_caught(self):
        broken = self.makefile.replace("guard-harness test-core value-check-compare", "guard-harness value-check-compare", 1)
        self.assertNotEqual(self.makefile, broken)
        self.assertEqual(["validate must run test-core"], validate_problems(broken))

    def test_matrix_missing_a_shard_is_caught(self):
        broken = re.sub(r"(shard:\s*\[[^\]]*?),\s*\d+\]", r"\1]", self.preview, count=1)
        self.assertNotEqual(self.preview, broken)
        self.assertTrue(matrix_problems(self.makefile, broken))

    def test_matrix_with_an_extra_shard_is_caught(self):
        broken = re.sub(r"(shard:\s*\[[^\]]*)\]", r"\1, 99]", self.preview, count=1)
        self.assertNotEqual(self.preview, broken)
        self.assertTrue(matrix_problems(self.makefile, broken))

    def test_matrix_not_running_the_shard_target_is_caught(self):
        broken = self.preview.replace("make test-core-shard-${{ matrix.shard }}", "make test-core")
        self.assertNotEqual(self.preview, broken)
        self.assertTrue(matrix_problems(self.makefile, broken))

    def test_registry_lines_pass_the_guard(self):
        # The live Makefile already has the registry lines; this just confirms
        # the symmetric check is clean (not confused by them).
        self.assertEqual([], shard_problems(self.makefile))

    def test_registry_lines_are_valid(self):
        self.assertEqual([], registry_problems(self.makefile))


class RegistryGuardTest(unittest.TestCase):
    """Unit tests for registry_problems() (JEG-1755)."""

    BASE = (
        "test-core:\n"
        "\tpython3 -m unittest tests.test_a\n"
        "\tpython3 -m unittest tests.test_b\n"
        "\tpython3 tests/registry/run.py --all\n"
        "\n"
        "test-core-shard-1:\n"
        "\tpython3 -m unittest tests.test_a\n"
        "\tpython3 tests/registry/run.py --shard 1\n"
        "\n"
        "test-core-shard-2:\n"
        "\tpython3 -m unittest tests.test_b\n"
        "\tpython3 tests/registry/run.py --shard 2\n"
    )

    def test_correct_registry_lines_pass(self):
        self.assertEqual([], registry_problems(self.BASE))

    def test_missing_all_line_in_test_core_is_caught(self):
        broken = self.BASE.replace("\tpython3 tests/registry/run.py --all\n", "")
        problems = registry_problems(broken)
        self.assertTrue(problems)
        self.assertIn("test-core", problems[0])

    def test_wrong_all_line_replaced_with_shard_line_is_caught(self):
        broken = self.BASE.replace(
            "\tpython3 tests/registry/run.py --all\n",
            "\tpython3 tests/registry/run.py --shard 1\n",
        )
        problems = registry_problems(broken)
        self.assertTrue(problems)
        self.assertIn("test-core", problems[0])

    def test_missing_shard_line_in_a_shard_is_caught(self):
        broken = self.BASE.replace("\tpython3 tests/registry/run.py --shard 1\n", "")
        problems = registry_problems(broken)
        self.assertTrue(problems)
        self.assertTrue(any("test-core-shard-1" in p for p in problems))

    def test_wrong_shard_number_is_caught(self):
        broken = self.BASE.replace(
            "\tpython3 tests/registry/run.py --shard 1\n",
            "\tpython3 tests/registry/run.py --shard 2\n",
        )
        problems = registry_problems(broken)
        self.assertTrue(problems)
        self.assertTrue(any("test-core-shard-1" in p for p in problems))

    def test_duplicate_registry_line_in_shard_is_caught(self):
        broken = self.BASE.replace(
            "\tpython3 tests/registry/run.py --shard 1\n",
            "\tpython3 tests/registry/run.py --shard 1\n"
            "\tpython3 tests/registry/run.py --shard 1\n",
        )
        problems = registry_problems(broken)
        self.assertTrue(problems)
        self.assertTrue(any("test-core-shard-1" in p for p in problems))

    def test_registry_lines_excluded_from_shard_union_check(self):
        # shard_problems should not flag the asymmetric registry lines.
        self.assertEqual([], shard_problems(self.BASE))

    def test_non_registry_line_still_caught_by_shard_problems(self):
        extra = "python3 -m unittest tests.test_only_in_core"
        broken = self.BASE.replace("test-core:\n", f"test-core:\n\t{extra}\n", 1)
        problems = shard_problems(broken)
        self.assertEqual([f"{extra}: in test-core but in no shard"], problems)


if __name__ == "__main__":
    unittest.main()
