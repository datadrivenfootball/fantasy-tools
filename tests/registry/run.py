#!/usr/bin/env python3
"""Per-test registry runner (JEG-1755).

Stops the Makefile merge-conflict problem: new tests go here, never appended
to the Makefile directly.

ENTRY FILE FORMAT (tests/registry/*.txt):
  shard: N          (integer 1-5; exactly one per file)
  run: COMMAND      (one or more; each is a shell command to run)
  # comment lines and blank lines are ignored

USAGE (from repo root):
  python3 tests/registry/run.py --shard N   # run shard N's registered commands
  python3 tests/registry/run.py --all        # run all shards in shard then filename order

EXIT: 0 on success. On failure every selected command still runs (JEG-1791:
stopping at the first failure hid every test after it), the failed commands
are listed at the end, and the exit code is the first failure's.
Fails loudly (exit 1) on a malformed entry file, an out-of-range shard, or a
registered command already listed directly in the Makefile.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REGISTRY_DIR = Path(__file__).parent
REPO_ROOT = REGISTRY_DIR.parent.parent
MAKEFILE = REPO_ROOT / "Makefile"
VALID_SHARDS = frozenset(range(1, 6))
# Matches the registry runner lines themselves so they are not flagged as duplicates.
_RUNNER_RE = re.compile(r"^python3 tests/registry/run\.py ")


# ---------------------------------------------------------------------------
# Makefile helpers
# ---------------------------------------------------------------------------

def _recipe_lines(makefile_text: str, target: str) -> list[str]:
    """Non-comment, non-blank recipe lines for target (stops at the next non-tab line)."""
    lines = makefile_text.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if re.match(rf"{re.escape(target)}\s*:", line)),
        None,
    )
    if start is None:
        return []
    out = []
    for line in lines[start + 1:]:
        if not line.startswith("\t"):
            break
        cmd = line.strip()
        if cmd and not cmd.startswith("#"):
            out.append(cmd)
    return out


def _makefile_direct_commands(makefile_text: str) -> frozenset[str]:
    """All test-core and shard recipe commands, excluding registry runner lines."""
    targets = ["test-core"] + [f"test-core-shard-{n}" for n in range(1, 6)]
    out: set[str] = set()
    for t in targets:
        for cmd in _recipe_lines(makefile_text, t):
            if not _RUNNER_RE.match(cmd):
                out.add(cmd)
    return frozenset(out)


# ---------------------------------------------------------------------------
# Entry-file parsing
# ---------------------------------------------------------------------------

def parse_entry(path: Path) -> tuple[int, list[str]]:
    """Parse one registry .txt file.

    Returns (shard, [run_commands]).
    Raises ValueError with a descriptive message on any format error.
    """
    text = path.read_text(encoding="utf-8")
    shard: int | None = None
    runs: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("shard:"):
            val = line[len("shard:"):].strip()
            try:
                shard = int(val)
            except ValueError:
                raise ValueError(f"{path.name}: shard value is not an integer: {val!r}")
            if shard not in VALID_SHARDS:
                raise ValueError(
                    f"{path.name}: shard {shard} is not in 1-5"
                )
        elif line.startswith("run:"):
            cmd = line[len("run:"):].strip()
            if not cmd:
                raise ValueError(f"{path.name}: empty run: line")
            runs.append(cmd)
        else:
            raise ValueError(f"{path.name}: unrecognized line: {line!r}")
    if shard is None:
        raise ValueError(f"{path.name}: missing shard: line")
    if not runs:
        raise ValueError(f"{path.name}: no run: lines")
    return shard, runs


def load_entries(
    registry_dir: Path,
) -> list[tuple[str, int, list[str]]]:
    """Load and validate all .txt files in registry_dir.

    Returns a list of (filename, shard, [commands]), sorted by filename.
    Calls sys.exit on any parse error.
    """
    entries: list[tuple[str, int, list[str]]] = []
    for path in sorted(registry_dir.glob("*.txt")):
        try:
            shard, cmds = parse_entry(path)
        except ValueError as exc:
            sys.exit(f"ERROR: {exc}")
        entries.append((path.name, shard, cmds))
    return entries


def check_duplicates(
    entries: list[tuple[str, int, list[str]]],
    makefile_path: Path,
) -> None:
    """Exit non-zero if any registered command also appears directly in the Makefile."""
    if not makefile_path.exists():
        return
    existing = _makefile_direct_commands(makefile_path.read_text(encoding="utf-8"))
    for filename, _shard, cmds in entries:
        for cmd in cmds:
            if cmd in existing:
                sys.exit(
                    f"ERROR: {filename}: command is already listed directly in the Makefile:\n"
                    f"  {cmd}\n"
                    "Remove it from the Makefile before adding it to the registry, "
                    "or remove it from the registry."
                )


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_commands(
    entries: list[tuple[str, int, list[str]]],
    shard_filter: int | None,
) -> int:
    """Run every selected command, keeping going past a failure (JEG-1791).

    shard_filter=None means run all shards (--all mode), ordered by shard then filename.
    Returns 0 on full success, else the first failing command's exit code, after
    listing every failed command.
    """
    if shard_filter is None:
        ordered = sorted(entries, key=lambda e: (e[1], e[0]))
    else:
        ordered = [(f, s, cmds) for f, s, cmds in entries if s == shard_filter]

    failed: list[tuple[str, str, int]] = []
    for filename, _shard, cmds in ordered:
        for cmd in cmds:
            result = subprocess.run(cmd, shell=True)
            if result.returncode != 0:
                failed.append((filename, cmd, result.returncode))
    for filename, cmd, code in failed:
        print(f"registry: FAILED (rc={code}) {filename}: {cmd}", file=sys.stderr, flush=True)
    return failed[0][2] if failed else 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run test commands registered in tests/registry/*.txt."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--shard", type=int, metavar="N", help="Run registered commands for shard N (1-5)"
    )
    group.add_argument(
        "--all", action="store_true", help="Run all registered commands (all shards)"
    )
    args = parser.parse_args(argv)

    if args.shard is not None and args.shard not in VALID_SHARDS:
        sys.exit(f"ERROR: --shard {args.shard} is not in 1-5")

    shard_filter: int | None = args.shard if not args.all else None

    entries = load_entries(REGISTRY_DIR)
    check_duplicates(entries, MAKEFILE)
    code = run_commands(entries, shard_filter)
    sys.exit(code)


if __name__ == "__main__":
    main()
