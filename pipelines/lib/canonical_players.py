"""Canonical player resolution: the ONE name -> player_key path for the repo bake.

Repo-owned port of football-signal/engine/canonical_players.py (2026-09-22).
The Supabase `players` table is the canonical roster. Every bake stage that
receives a player NAME from any source resolves it here, once, to the numeric
`player_key` -- and carries that key downstream. Joins happen on player_key,
never on re-derived name strings.

Differences from the workspace original (all deliberate, all repo-contained):
  - NICKNAMES comes from pipelines/lib/nicknames.py (vendored copy).
  - IDENTITY_SNAPSHOT is data/inputs/player_identity_map.json (vendored).
  - No ~/workspace sys.path hacks; sbclient is imported via the
    supabase-football-signal skill path, same pattern as
    pipelines/import_supabase_references.py.

Rules (fail-closed):
  - Normalization is the single shared rule: lowercase, strip punctuation and
    generational suffixes, collapse whitespace, expand first-token nicknames
    via the shared NICKNAMES table.
  - Accents count here: a name that differs from a row only by an accent is
    unmatched, so it is reviewed. Only a Sleeper record, which carries an id,
    may match without them ("Trebor Peña" -> 3224 "Trebor Pena"): sleeper_key()
    under nfl_universe.refused_accent_ties() (JEG-2217).
  - The verified alias list (data/inputs/player_aliases.json, via
    lib/player_aliases.py) is applied as an override layer before lookup.
  - Active players beat inactive ones with the same normalized name.
  - An optional position filter disambiguates same-name players.
  - Anything still ambiguous -> None, never a guess. Unmatched -> None.
    Missing is null, never zero.

Usage:
    from lib.canonical_players import resolve, load_registry
    reg = load_registry()                       # once per run
    key = resolve("Kenny Gainwell", position="RB", registry=reg)  # -> 785
"""

import json
import os
import re
import sys
import unicodedata

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
from nicknames import NICKNAMES  # noqa: E402  -- vendored, drift-tested

_REPO = os.path.dirname(os.path.dirname(_LIB))
IDENTITY_SNAPSHOT = os.path.join(_REPO, "data", "inputs",
                                 "player_identity_map.json")

SKILL_BIN = os.environ.get(
    "SUPABASE_FOOTBALL_SIGNAL_BIN",
    os.path.expanduser("~/workspace/skills/supabase-football-signal/bin"),
)

_SUFFIX_RE = re.compile(r"\s+(jr|sr|ii|iii|iv|v)$")


def strip_generational_suffix(s):
    """`s` without a trailing generational suffix (" jr", " iii", ...).

    The one suffix rule, for resolvers keyed on an already-lowercased label
    (lib/legacy_identity's chart keys). Matching still goes through
    norm_player_name()."""
    return _SUFFIX_RE.sub("", s)


def has_generational_suffix(name):
    """True when a spelling ends in a generational suffix ("Walker III",
    "kenneth walker iii", "etienne jr."). Lets a resolver break a tie between
    same-form keys in favour of the spelling that names the suffix
    (build_ddf_two_tier_leg.FixtureIdentity)."""
    s = str(name).lower()
    if s.endswith("."):
        s = s[:-1]
    return bool(_SUFFIX_RE.search(s))


def norm_plain(name):
    """Normalization WITHOUT nickname expansion.

    This is the legacy ``player_norm`` label convention — what name-keyed
    consumers (kicker/DST actuals joins) already join on. Identity matching
    must use norm_player_name(); this is label-only, never for matching.
    """
    s = (name or "").lower()
    for ch in ("’", "'", ".", "-"):
        s = s.replace(ch, "")
    s = _SUFFIX_RE.sub("", s)
    return " ".join(s.split())


def norm_player_name(s):
    """The single normalization rule. Import this; do not reimplement it."""
    s = str(s).lower()
    for ch in ("\u2019", "'", ".", "-"):
        s = s.replace(ch, "")
    s = _SUFFIX_RE.sub("", s)
    s = " ".join(s.split())
    toks = s.split(" ")
    if toks and toks[0] in NICKNAMES:
        toks[0] = NICKNAMES[toks[0]]
        s = " ".join(toks)
    return s


def strip_accents(s):
    """`s` with its accents removed ("Peña" -> "Pena"), the way the site's search does
    it (app/v2/namesearch.js, supabase/functions/mcp/names.ts)."""
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if not unicodedata.combining(c))


def accent_free_form(name):
    """norm_player_name of the spelling without its accents (JEG-2217).

    norm_player_name keeps accents on purpose. Its output is the saved key of
    the alias table, and every resolver reads two rows that share one form as
    ambiguous: with accents dropped there, the season's sealed players.json,
    which still holds 3224 "Trebor Pena" and 4704 "Trebor Peña", would match
    neither. name_rows() uses this form only after the exact one."""
    return norm_player_name(strip_accents(name))


def _load_alias_overrides():
    """Verified aliases (data/inputs/player_aliases.json, the one shared list),
    as norm_player_name(alias) -> norm_player_name(public.players full_name).

    The curated identity snapshot's alias_to_canonical used to be read here;
    every one of its entries is a mechanical variant this normalization
    already collapses, so it added nothing, while the real aliases lived in a
    second map the bake never saw (GAP-CBSROS-BAKE-IDENTITY).
    """
    import player_aliases  # noqa: PLC0415 -- imports this module
    out = {}
    for form, e in player_aliases.load().items():
        target = norm_player_name(e["full_name"])
        if form != target:
            out[form] = target
    return out


class Registry:
    """In-memory index of the canonical players table."""

    def __init__(self, rows):
        # rows: iterable of dicts with player_key, full_name, position, active
        # (+ optional id, carried as uuid for transitional consumers)
        self.by_key = {}
        self.by_norm = {}
        self.by_accent_free = {}
        self.dst_by_token = {}
        for r in rows:
            key = int(r["player_key"])
            norm = norm_player_name(r["full_name"])
            entry = {
                "player_key": key,
                "uuid": r.get("id"),
                "full_name": r["full_name"],
                "position": (r.get("position") or "").upper(),
                "active": bool(r.get("active")),
                "team_id": r.get("team_id"),
                "sleeper_id": r.get("sleeper_id"),
            }
            self.by_key[key] = entry
            self.by_norm.setdefault(norm, []).append(entry)
            self.by_accent_free.setdefault(accent_free_form(r["full_name"]), []).append(entry)
            if entry["position"] == "DST":
                # "Seattle Seahawks" -> city/nickname/full-name tokens
                toks = norm.split(" ")
                self.dst_by_token[norm] = key
                if len(toks) >= 2:
                    self.dst_by_token[toks[-1]] = key          # seahawks
                    self.dst_by_token[" ".join(toks[:-1])] = key  # seattle
        self.alias_overrides = _load_alias_overrides()

    def lookup_dst(self, raw):
        """Team-defense forms: 'Seahawks DST', 'Seahawks D/ST', 'Seattle', 'SEA'..."""
        s = norm_player_name(raw)
        s = re.sub(r"\s+(d/st|dst|defense|def)$", "", s).strip()
        # Stale/alternate team abbreviations (ESPN uses LAR/WSH; canonical is
        # LA/WAS). Normalize before token lookup.
        _DST_ABBR_FIX = {"lar": "la", "wsh": "was", "jac": "jax",
                         "stl": "la", "oak": "lv", "sd": "lac"}
        s = _DST_ABBR_FIX.get(s, s)
        return self.dst_by_token.get(s)


_REGISTRY = None


def _sbclient():
    if SKILL_BIN not in sys.path:
        sys.path.insert(0, SKILL_BIN)
    import sbclient
    return sbclient


def load_registry(rows=None):
    """Load (and cache) the registry. Pass rows to build from in-memory data
    (tests); otherwise reads the live players table."""
    global _REGISTRY
    if rows is None:
        if _REGISTRY is not None:
            return _REGISTRY
        sbclient = _sbclient()
        rows = sbclient.get_all(
            "players", "?select=player_key,id,full_name,position,active,team_id,"
                       "sleeper_id:metadata->>sleeper_id")
        _REGISTRY = Registry(rows)
        # Team-defense abbreviations ("HOU", "LA", ...) -> DST keys, via the
        # teams table. The teams table carries stale duplicate rows
        # (STL/SD/OAK alongside LA/LAC/LV); map those to current first.
        _STALE_ABBR = {"LAR": "LA", "JAC": "JAX", "STL": "LA",
                       "OAK": "LV", "SD": "LAC"}
        try:
            teams = sbclient.get_all(
                "teams", "?select=id,abbreviation&limit=100")
        except Exception:
            teams = []
        seen_team = {}
        for t in teams:
            abbr = (t.get("abbreviation") or "").strip().upper()
            abbr = _STALE_ABBR.get(abbr, abbr)
            if t.get("id") and abbr and t["id"] not in seen_team:
                seen_team[t["id"]] = abbr
        for e in _REGISTRY.by_key.values():
            if e["position"] == "DST" and e.get("team_id"):
                abbr = seen_team.get(e["team_id"])
                if abbr:
                    _REGISTRY.dst_by_token[abbr.lower()] = e["player_key"]
        return _REGISTRY
    return Registry(rows)


# Reasons that are not an identity problem. "inactive": the name belongs only
# to inactive players and the source lists it at a position the table does not
# hold. Such a player has no value to carry (Jeremy 2026-10-12, JEG-539: never
# raise a review flag for inactive or irrelevant players, Max Hurleman), so
# savers skip the row, the identity queue never records it and the pulse does
# not count it as unresolved. An ACTIVE player at the wrong position stays a
# position_conflict: the position is ESPN's or Sleeper's, as public.players
# holds it, never the projection or ranker source's (same date, no per-source
# exception).
SILENT_REASONS = frozenset({"inactive"})


def name_rows(name, registry):
    """(rows, by_accent): every row a name reaches, at any position, active or not.
    by_accent is True when it reaches them only once accents are removed."""
    norm = norm_player_name(name)
    rows = registry.by_norm.get(registry.alias_overrides.get(norm, norm), [])
    if rows:
        return rows, False
    form = accent_free_form(name)
    rows = registry.by_accent_free.get(strip_accents(registry.alias_overrides.get(form, form)), [])
    return rows, bool(rows)


def resolve_with_reason(name, position=None, registry=None, allow_inactive=True):
    """Resolve a raw source name to a canonical player_key.

    Returns (player_key | None, reason) where reason is one of:
      ok | dst | unmatched | ambiguous | position_conflict | inactive
    (inactive is in SILENT_REASONS: no flag, no review row).
    """
    reg = registry or load_registry()
    pos = (position or "").upper() or None

    # Team defenses take the DST token path. ESPN spells them "Broncos D/ST"
    # (JEG-1350); norm_player_name keeps the "/", so "d/st" is matched as is.
    if pos == "DST" or re.search(r"\b(d/st|dst|defense|def)\b", str(name).lower()):
        key = reg.lookup_dst(name)
        return (key, "dst") if key else (None, "unmatched")

    norm = norm_player_name(name)
    norm = reg.alias_overrides.get(norm, norm)
    cands = reg.by_norm.get(norm, [])
    if not cands:
        return None, "unmatched"

    if pos:
        pc = [c for c in cands if c["position"] == pos]
        if not pc:
            if not any(c["active"] for c in cands):
                return None, "inactive"
            return None, "position_conflict"
        cands = pc

    active = [c for c in cands if c["active"]]
    pool = active or (cands if allow_inactive else [])
    if not pool:
        return None, "unmatched"
    if len(pool) == 1:
        return pool[0]["player_key"], "ok"
    # Same norm name, same position, multiple actives -> fail closed.
    return None, "ambiguous"


def resolve(name, position=None, registry=None, allow_inactive=True):
    """Resolve a raw source name to player_key, or None (fail-closed)."""
    key, _reason = resolve_with_reason(
        name, position=position, registry=registry,
        allow_inactive=allow_inactive)
    return key


SKILL_POSITIONS = ("QB", "RB", "WR", "TE")


def resolve_skill(name, registry=None):
    """Resolve a chart-universe name (QB/RB/WR/TE) without a known position.

    Tries each skill position; returns the key iff exactly one position
    yields a unique hit, else None (fail-closed).
    """
    reg = registry or load_registry()
    hits = set()
    for pos in SKILL_POSITIONS:
        key = resolve(name, position=pos, registry=reg)
        if key is not None:
            hits.add(key)
    return hits.pop() if len(hits) == 1 else None


def sleeper_key(name, pos, registry):
    """The skill player's player_key for a Sleeper record's name, or None: his
    position first, then a unique skill-position name, then the one active row at
    his position that matches without accents. That last match also needs
    nfl_universe.refused_accent_ties(), which sees who else claims the row. Never
    for a feed that gives only a name."""
    key = resolve(name, position=pos, registry=registry)
    if key is None:
        key = resolve_skill(name, registry=registry)
    if key is None:
        rows, by_accent = name_rows(name, registry)
        fit = [r["player_key"] for r in rows if by_accent and r["active"] and r["position"] == pos]
        key = fit[0] if len(fit) == 1 else None
    if key is None:
        return None
    return key if registry.by_key[key]["position"] in SKILL_POSITIONS else None


def display_name(player_key, registry=None):
    reg = registry or load_registry()
    e = reg.by_key.get(int(player_key))
    return e["full_name"] if e else None


def canonical_name(player_key, registry=None):
    """The ONE display-name source: the Supabase `players` table's
    `full_name`, looked up by numeric player_key.

    Returns the canonical name, or None when the key has no row. Callers
    must fail closed on None -- a source's spelling is never substituted.
    """
    return display_name(player_key, registry=registry)


def require_canonical_name(player_key, registry=None):
    """canonical_name() that aborts the build instead of returning None.

    Use at every bake site that emits a player-facing name: a chart player
    with no canonical players-table name is a data bug, not a gap to fill
    with a source's spelling.
    """
    name = canonical_name(player_key, registry=registry)
    if not name:
        raise SystemExit(
            "FAIL-CLOSED: no canonical players-table name for "
            f"player_key {player_key} -- refusing to substitute a "
            "source spelling.")
    return name


def assert_canonical_names(pairs, registry=None, context=""):
    """Fail-closed gate: every (player_key, display_name) pair must equal
    the players-table canonical full_name for its key.

    Raises SystemExit listing every mismatch and every key with no
    canonical name. Call at the end of each bake, before writing output.
    """
    reg = registry or load_registry()
    bad, missing = [], []
    for key, name in pairs:
        want = canonical_name(key, registry=reg)
        if want is None:
            missing.append((key, name))
        elif want != name:
            bad.append((key, name, want))
    if not bad and not missing:
        return
    where = f" in {context}" if context else ""
    lines = [f"FAIL-CLOSED: {len(bad)} non-canonical display name(s), "
             f"{len(missing)} key(s) with no canonical name{where}"]
    for key, name, want in bad[:25]:
        lines.append(f"  key={key}: baked {name!r} != canonical {want!r}")
    for key, name in missing[:25]:
        lines.append(f"  key={key}: baked {name!r} has no canonical name")
    raise SystemExit("\n".join(lines))


def narrow_candidates(candidates, position=None):
    """Pick one players-table record from same-name candidates, fail closed.

    Returns (record | None, reason) with reason None | "no_match" | "ambiguous".
    One candidate -> it. Several -> the caller's position, then the single
    active one (the rule resolve_with_reason applies: an inactive duplicate
    row does not make the active player ambiguous; GAP-RAZZBALL-REFRESH-
    FOLLOWUPS, Audric Estime 4642 active / 1475 "Estimé" inactive). The
    active step only runs when every candidate states `active` explicitly;
    two active namesakes in one position stay ambiguous.
    """
    if not candidates:
        return None, "no_match"
    if len(candidates) == 1:
        return candidates[0], None
    wanted = (position or "").strip().upper()
    pool = list(candidates)
    if wanted:
        pool = [c for c in pool if str(c.get("position") or "").upper() == wanted]
        if len(pool) == 1:
            return pool[0], None
    if len(pool) > 1 and all(isinstance(c.get("active"), bool) for c in pool):
        active = [c for c in pool if c["active"]]
        if len(active) == 1:
            return active[0], None
    return None, "ambiguous"
