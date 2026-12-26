"""Approved findings of public.monitoring_security_posture() (JEG-2234).

config/security_approvals.json names findings that were approved on purpose. review() splits a posture answer into
those and everything else. It fails closed: a list with any fault approves nothing, and whatever cannot be matched to
an approval by exact category and exact name stays a finding.

An approval covers the view as its file creates it. When that file changes, or another file under supabase/ names the
view, load() raises until someone reviews the view again. A change made in the database without a file in the repo is
not seen: the posture answer carries names only.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIST = "config/security_approvals.json"
APPROVABLE = "public_definer_views"
FIELDS = {"kind", "object", "approved_on", "approved_by", "reason", "defined_in", "definition_sha256"}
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


def _check(entry):
    if not isinstance(entry, dict) or set(entry) != FIELDS or not all(isinstance(v, str) and v.strip() for v in entry.values()):
        raise ValueError(f"an entry needs exactly these fields, all filled in: {', '.join(sorted(FIELDS))}")
    name, rel = entry["object"], entry["defined_in"]
    if entry["kind"] != APPROVABLE:
        raise ValueError(f"{name}: {entry['kind']!r} cannot be approved, only {APPROVABLE}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["approved_on"]):
        raise ValueError(f"{name}: approved_on is not a date")
    if not re.fullmatch(r"supabase/migrations/[A-Za-z0-9_-]+\.sql", rel):
        raise ValueError(f"{name}: defined_in is not a migration")
    data = (ROOT / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["definition_sha256"]:
        raise ValueError(f"{name}: {rel} changed since it was approved")
    if not re.search(rf"\bcreate (or replace )?view {re.escape(name)}\s", data.decode("utf-8"), re.I):
        raise ValueError(f"{name}: {rel} does not create it")
    bare = re.compile(rf"\b{name.split('.')[1]}\b", re.I)
    for path in sorted((ROOT / "supabase").rglob("*.sql")):
        if path != ROOT / rel and bare.search(path.read_text(encoding="utf-8")):
            raise ValueError(f"{name}: {path.name} also names it")
    return entry["kind"], name


def review(posture):
    """Split a posture answer into open and approved findings. Never raises."""
    try:
        approved, problem = load(), None
    except Exception as exc:  # noqa: BLE001 - a list that cannot be used approves nothing
        approved, problem = set(), f"{type(exc).__name__}: {str(exc)[:200]}"
    details = posture.get("details")
    details = details if isinstance(details, dict) else {}
    still_open, left_out = {}, {}
    for kind in [k for k in dict.fromkeys([*posture, *details]) if k not in NOT_FINDINGS]:
        count, names = posture.get(kind), details.get(kind)
        if not count and not names:
            continue
        if type(count) is not int or not isinstance(names, list):   # nothing to match an approval with
            still_open[kind] = (count or len(names), names or [])
            continue
        hits = [n for n in names if isinstance(n, str) and (kind, n) in approved]
        rest = [n for n in names if n not in hits]
        n_open = max(count - len(set(hits)), len(rest))   # the function names at most 25, but counts all
        if n_open:
            still_open[kind] = (n_open, rest)
        if hits:
            left_out[kind] = hits
    return Review(still_open, left_out, problem)
