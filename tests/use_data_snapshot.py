#!/usr/bin/env python3
"""Pinned data snapshot for the PR gate (JEG-1914, JEG-1923).

The runner commits live data to main many times a day. When a source holds or
the week rolls over, code tests that read that data fail on main and on every
PR with no code change (JEG-1882). The PR gate therefore runs on a checked-in
copy of the data:

  tests/data-snapshot/fixtures/current/  stands in for  data/fixtures/current/
  tests/data-snapshot/history/           stands in for  data/history/
  tests/data-snapshot/inputs/            stands in for  data/inputs/
  tests/data-snapshot/ddf-two-tier/      the newest projection legs in data/ddf-two-tier/
  tests/data-snapshot/SNAPSHOT.json      which main commit it was copied from

The fixtures' ESPN, CBS Sports and Razzball sections are built from each source's newest
leg, so the legs are pinned with them (JEG-1882). Only the newest are copied: older legs
are left in place, and --apply removes the live legs dated after the pinned ones.

--apply  (a PR-gate step in preview.yml, v2-render-test.yml and
         jeg1140-settings-render.yml, before `make sync`) mirrors the snapshot
         over the live data in the gate's throwaway checkout. Files the PR
         itself changes under those folders keep the PR's version, so a data
         PR is still tested on its own data. Everything after it (`make sync`,
         validate-base, data-gate, test-core, render tests) builds and reads the
         snapshot, with the PR's code. Refuses outside CI unless --force, so a
         local checkout's live data is not overwritten by accident. Writes
         data/.pr-gate-snapshot; ci/local/deploy-cloudflare.sh refuses to deploy
         a checkout that has it.

--refresh [--from REF]  copies data/fixtures/current, data/history, data/inputs and the newest legs
         at REF (default origin/main) into the snapshot. Refresh on purpose, in its own
         PR, never from the runner's data commits.

pages.yml's validate-shard job applies it too (JEG-1882): those code tests publish
nothing. Production builds (pages.yml's build job, the rebuild chain, data jobs)
never run --apply and keep reading live data.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = Path("tests") / "data-snapshot"
META = SNAPSHOT_DIR / "SNAPSHOT.json"
MARKER = Path("data") / ".pr-gate-snapshot"
# (folder inside the snapshot, live folder it stands in for)
PAIRS = (
    (SNAPSHOT_DIR / "fixtures" / "current", Path("data") / "fixtures" / "current"),
    (SNAPSHOT_DIR / "history", Path("data") / "history"),
    (SNAPSHOT_DIR / "inputs", Path("data") / "inputs"),
)
SNAP_LEGS = SNAPSHOT_DIR / "ddf-two-tier"
LIVE_LEGS = Path("data") / "ddf-two-tier"
LEG_NAME = re.compile(r"ddf-(\d{8})-([a-z]+)-")   # ddf-20261206-espn-half_ppr-12t-0p15/ddf_leg.json


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout


def _files(folder: Path) -> set[str]:
    if not folder.is_dir():
        return set()
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def newest_leg_dates(names) -> dict[str, str]:
    """{source: YYYYMMDD} of each source's newest leg among paths relative to the leg folder."""
    newest: dict[str, str] = {}
    for date, source in (m.groups() for m in map(LEG_NAME.match, names) if m):
        newest[source] = max(date, newest.get(source, ""))
    return newest


def is_newest_leg(name: str, newest: dict[str, str]) -> bool:
    match = LEG_NAME.match(name)
    return bool(match) and newest[match[2]] == match[1]


def postdates_snapshot(name: str, newest: dict[str, str]) -> bool:
    """A live leg the pinned data cannot have been built from: dated after its source's pinned legs."""
    match = LEG_NAME.match(name)
    return bool(match) and match[1] > newest.get(match[2], max(newest.values()))


def pr_changed_paths(root: Path, base_ref: str = "origin/main") -> set[str]:
    """Paths the checked-out commit changes since its merge base with base_ref."""
    try:
        base = _git(root, "merge-base", base_ref, "HEAD").strip()
        return set(_git(root, "diff", "--name-only", base, "HEAD").split())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return set()


def apply(root: Path, keep: set[str]) -> dict:
    """Mirror each snapshot folder over its live folder, except paths in keep. Legs older than the pinned ones stay."""
    kept, replaced, removed = [], 0, 0
    for snap_rel, live_rel in (*PAIRS, (SNAP_LEGS, LIVE_LEGS)):
        snap, live = root / snap_rel, root / live_rel
        if not snap.is_dir():
            raise SystemExit(f"use_data_snapshot: {snap_rel} is missing; run --refresh")
        snap_files = _files(snap)
        live_only = _files(live) - snap_files
        if live_rel == LIVE_LEGS:
            newest = newest_leg_dates(snap_files)
            live_only = {rel for rel in live_only if postdates_snapshot(rel, newest)}
        for rel in sorted(live_only):
            path = (live_rel / rel).as_posix()
            if path in keep:
                kept.append(path)
                continue
            (live / rel).unlink()
            removed += 1
        for rel in sorted(snap_files):
            path = (live_rel / rel).as_posix()
            if path in keep:
                kept.append(path)
                continue
            target = live / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snap / rel, target)
            replaced += 1
    meta_path = root / META
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    report = {"snapshot": meta, "replaced": replaced, "removed": removed, "kept_from_pr": kept}
    (root / MARKER).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def refresh(root: Path, ref: str) -> dict:
    """Replace the snapshot with data/fixtures/current, data/history, data/inputs and the newest legs at ref."""
    commit = _git(root, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    for snap_rel, live_rel in (*PAIRS, (SNAP_LEGS, LIVE_LEGS)):
        snap = root / snap_rel
        if snap.exists():
            shutil.rmtree(snap)
        names = [n for n in _git(root, "ls-tree", "-r", "--name-only", commit, live_rel.as_posix()).split("\n") if n]
        if live_rel == LIVE_LEGS:
            rel = {n: Path(n).relative_to(live_rel).as_posix() for n in names}
            newest = newest_leg_dates(rel.values())
            names = [n for n in names if is_newest_leg(rel[n], newest)]
        for name in names:
            blob = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{name}"],
                                  check=True, capture_output=True).stdout
            target = snap / Path(name).relative_to(live_rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
    meta = {
        "source_commit": commit,
        "source_committed_at": _git(root, "show", "-s", "--format=%cI", commit).strip(),
        "refreshed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    (root / META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="PR gate: put the snapshot in place")
    mode.add_argument("--refresh", action="store_true", help="copy live data at --from into the snapshot")
    parser.add_argument("--from", dest="ref", default="origin/main")
    parser.add_argument("--force", action="store_true", help="--apply outside CI")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.refresh:
        meta = refresh(root, args.ref)
        print(f"use_data_snapshot: snapshot refreshed from {meta['source_commit'][:9]} "
              f"({meta['source_committed_at']}); commit tests/data-snapshot/ in its own PR")
        return 0
    if os.environ.get("CI") != "true" and not args.force:
        print("use_data_snapshot: --apply overwrites data/fixtures/current, data/history, data/inputs and the "
              "newest data/ddf-two-tier legs; "
              "it runs in the PR gate (CI=true). Pass --force to run it here.", file=sys.stderr)
        return 2
    report = apply(root, pr_changed_paths(root))
    src = report["snapshot"].get("source_commit", "unknown")[:9]
    print(f"use_data_snapshot: data snapshot from {src} in place "
          f"({report['replaced']} files, {report['removed']} live-only removed, "
          f"{len(report['kept_from_pr'])} kept from this PR: {report['kept_from_pr'][:10]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
