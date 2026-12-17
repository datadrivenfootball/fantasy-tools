"""GitHub Actions filter matching for the local runner (JEG-1754).

GitHub's branch and path filters use glob patterns: `*` matches any run of
characters except `/`, `**` matches any run including `/`, `?` one character
except `/`, and a leading `!` negates (later patterns win). See "Filter pattern
cheat sheet" in the GitHub Actions docs.
"""
import re
from functools import lru_cache


@lru_cache(maxsize=None)
def _regex(pattern):
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        if c == "*":
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(c))
        i += 1
    return re.compile("".join(out) + r"\Z")


def matches(pattern, value):
    return bool(_regex(pattern).match(value))


def filter_allows(patterns, value):
    """Apply an ordered include list that may contain `!negations`."""
    allowed = False
    for pattern in patterns:
        if pattern.startswith("!"):
            if matches(pattern[1:], value):
                allowed = False
        elif matches(pattern, value):
            allowed = True
    return allowed


def branch_selected(trigger, branch):
    """trigger: the `push:`/`pull_request:` mapping (or None). branch: short name."""
    trigger = trigger or {}
    if "branches" in trigger:
        return filter_allows([str(p) for p in trigger["branches"]], branch)
    if "branches-ignore" in trigger:
        return not any(matches(str(p), branch) for p in trigger["branches-ignore"])
    if "tags" in trigger and "branches" not in trigger:
        return False  # tag-only push trigger
    return True


def paths_selected(trigger, changed):
    """True when the trigger's path filters let this change set through."""
    trigger = trigger or {}
    changed = list(changed)
    if "paths" in trigger:
        patterns = [str(p) for p in trigger["paths"]]
        return any(filter_allows(patterns, path) for path in changed)
    if "paths-ignore" in trigger:
        patterns = [str(p) for p in trigger["paths-ignore"]]
        return any(not any(matches(p, path) for p in patterns) for path in changed)
    return True


def workflow_triggers(doc):
    """The `on:` block as a dict (PyYAML reads the bare key `on` as True)."""
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {key: None for key in on}
    return on or {}
