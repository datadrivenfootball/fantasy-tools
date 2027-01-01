"""Approved findings of public.monitoring_security_posture() (JEG-2234).

config/security_approvals.json names findings that were approved on purpose. review() splits a posture answer into
those and everything else. It fails closed: a list with any fault approves nothing, and whatever cannot be matched to
an approval by exact category and exact name stays a finding.

An approval covers the view or table as the repo's SQL has it: the entry lists every file that names it, with its hash.
When one of them changes, or another file names it, load() raises until someone reviews it again and updates the entry.
A change made in the database without a file in the repo is not seen: the posture answer carries names only. For a table
that means a policy loosened in the database, or a further privilege for the same role such as TRUNCATE (which skips
row security), reads the same. Row security turned off is its own finding (tables_without_rls), never approved.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIST = "config/security_approvals.json"
SQL_DIRS = ("supabase", "sql", "pipelines/sql")   # where the repo keeps SQL that gets applied
# What can be approved, and how the function names it. A write grant only for a signed-in person, never for anon.
APPROVABLE = {"public_definer_views": ("view", r"(\w+\.\w+)"),
              "anon_or_auth_write_grants": ("table", r"(\w+\.\w+) \(authenticated\)")}
FIELDS = {"kind", "object", "approved_on", "approved_by", "reason", "defined_in", "files"}
# Every other key in a posture answer is a category of findings, known to this code or not.
NOT_FINDINGS = {"schema", "checked_at", "ok", "details", "api_definer_views_accepted", "approved", "only_approved"}


@dataclass(frozen=True)
class Review:
    open: dict       # category -> (count, names); a finding nobody approved
    approved: dict   # category -> names left out
    problem: str | None   # why the list was not used

    @property
    def only_approved(self):
        return bool(self.approved) and not self.open


def load():
    """{(category, name)} of the approved findings. Raises when any part of the list cannot be trusted."""
    doc = json.loads((ROOT / LIST).read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != 1 or not isinstance(doc.get("approved"), list):
        raise ValueError("not a schema 1 list")
    return {_check(entry) for entry in doc["approved"]}


def _naming(name):
    """{path: sha256} of every SQL file in the repo that names this view or table."""
    bare, out = re.compile(rf"\b{re.escape(name.split('.')[-1])}\b", re.I), {}
    for path in (p for d in SQL_DIRS for p in (ROOT / d).rglob("*") if p.suffix.lower() == ".sql"):
        data = path.read_bytes()
        if bare.search(data.decode("utf-8")):
            out[path.relative_to(ROOT).as_posix()] = hashlib.sha256(data).hexdigest()
    return out


def _check(entry):
    if not isinstance(entry, dict) or set(entry) != FIELDS or not isinstance(entry["files"], dict) or not all(
            isinstance(v, str) and v.strip() for k, v in entry.items() if k != "files"):
        raise ValueError(f"an entry needs exactly these fields, all filled in: {', '.join(sorted(FIELDS))}")
    name, listed = entry["object"], entry["files"]
    if entry["kind"] not in APPROVABLE:
        raise ValueError(f"{name}: {entry['kind']!r} cannot be approved, only {', '.join(APPROVABLE)}")
    what_it_is, form = APPROVABLE[entry["kind"]]
    named = re.fullmatch(form, name)
    if not named:
        raise ValueError(f"{name}: not a name that can be approved as {entry['kind']}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["approved_on"]):
        raise ValueError(f"{name}: approved_on is not a date")
    found = _naming(named[1])
    for rel in sorted(found.keys() | listed.keys()):
        if found.get(rel) != listed.get(rel):
            what = ("is not in the approval" if rel not in listed else "changed since the approval" if rel in found
                    else "is gone or no longer names it")
            raise ValueError(f"{name}: {rel} {what}. Review the {what_it_is} again, then update its entry in {LIST}")
    if entry["defined_in"] not in listed:
        raise ValueError(f"{name}: defined_in is not one of its files")
    return entry["kind"], name


def review(posture):
    """Split a posture answer into open and approved findings. Never raises."""
    try:
        approved, problem = load(), None
    except Exception as exc:  # noqa: BLE001 - a list that cannot be used approves nothing
        approved, problem = set(), f"{type(exc).__name__}: {str(exc)[:400]}"
    details = posture.get("details")
    details = details if isinstance(details, dict) else {}
    still_open, left_out = {}, {}
    for kind in [k for k in dict.fromkeys([*posture, *details]) if k not in NOT_FINDINGS]:
        count, names = posture.get(kind), details.get(kind)
        if not count and not names:
            continue
        if type(count) is not int or not isinstance(names, list):   # nothing to match an approval with
            still_open[kind] = (count or (len(names) if isinstance(names, list) else 1), names or [])
            continue
        hits = [n for n in names if isinstance(n, str) and (kind, n) in approved]
        rest = [n for n in names if n not in hits]
        n_open = max(count - len(set(hits)), len(rest))   # the function names at most 25, but counts all
        if n_open:
            still_open[kind] = (n_open, rest)
        if hits:
            left_out[kind] = hits
    return Review(still_open, left_out, problem)
