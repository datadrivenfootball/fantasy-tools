"""JEG-1906: the public values endpoint (get-values-public) and AI tool (mcp-public) name no input.

Spec: docs/public-build-spec.md section 6 (what the public endpoint strips) and section 7 item 5 (the endpoint scan);
how it is built: docs/public-endpoint.md.

- The recorded replies in tests/fixtures/public_endpoint/ (one per request and per public tool, players trimmed to 40)
  pass pipelines/public_privacy.py (banned source and publisher names, source-type phrases and counts, platform names
  next to values, 3+ decimal numbers, private hosts, chart words) and an explicit field allowlist: any key that is
  not on the lists below fails, at any depth.
- With a built dist/ (the gate's), the same requests are answered again, untrimmed, by the functions as they are now
  (tests/node/public_endpoint_check.mjs, which also checks the public answer equals the public grid's table at three
  cells), and the fresh replies must pass both checks.
- On request (PRIVATE_ENDPOINT_BASE=<git ref>), the private get-values and mcp answers are unchanged against that
  commit (tests/node/private_endpoint_unchanged_check.mjs).
- The op=cell replies (cell_*.json, JEG-2161) pass the public data files' own schema (public_data_schema.table_findings)
  instead of the field allowlist; the fresh ones also pass its fingerprint checks (no column is one source's column).
- Seeded bad variants: an extra key, a source name and a private host each fail.

Refresh the fixtures: node --experimental-strip-types --no-warnings tests/node/public_endpoint_check.mjs dist \
    --out tests/fixtures/public_endpoint --trim 40
Run: python3 -m unittest tests.test_public_endpoint_privacy (DDF_DIST=<dir> to point at another built dist).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import public_data_schema  # noqa: E402
import public_privacy  # noqa: E402
from build_public_data import source_columns  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "public_endpoint"
DIST = Path(os.environ.get("DDF_DIST") or ROOT / "dist")
NODE = ["node", "--experimental-strip-types", "--no-warnings"]

# ---------------------------------------------------------------------------
# The field allowlist. A dict lists the only keys an object may carry (each may be absent); ("list", s) is a list of
# s; ("map", s) is an object keyed by player keys; ("or", a, b, ...) passes when any passes; S is a scalar.
# ---------------------------------------------------------------------------
S = "scalar"

INJURY = {"status": S, "label": S, "level": S, "body": S}
OVERRIDE = ("or", S, {"type": S, "delta": S})
SETTING = {"scoring": S, "teams": S, "superflex": S}
PLAYER = {
    "player_key": S, "name": S, "pos": S, "value": S, "tier": S, "override": OVERRIDE, "pipeline_value": S,
    "injury": INJURY, "agreement": S, "market_consensus": S, "prior": S,
}
BENCH_SHARE = {"QB": S, "RB": S, "WR": S, "TE": S, "overall": S}

VALUES_ANSWER = {
    "attribution": S, "as_of": S, "setting": SETTING, "league_custom": ("list", S), "week": S, "default_week": S,
    "weeks": ("list", S), "ddf_basis": S, "ddf_basis_note": S,
    "value_context": {"overrides": ("map", OVERRIDE), "overrides_applied": S, "overrides_not_priced": ("list", S)},
    "players": ("list", PLAYER), "bench_share": BENCH_SHARE, "prior_week": S, "series": {"ddf_value": ("map", S)},
}
VALUES_ERROR = {"error": S, "code": S, "weeks": ("list", S), "default_week": S, "retry_after_seconds": S}

TARGET = {**PLAYER, "diff": S, "team": S, "gain": S, "range_pct_needed": S}
ENTRY = {"key": S, "name": S}
STATE = ("or", S, {
    "v": S,
    "league": {
        "scoring": S, "teams": S,
        "roster": {k: S for k in ("QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "BENCH", "K", "DEF")},
        "shares": {k: S for k in ("QB", "RB", "WR", "TE")}, "bso": S, "inj": S, "conf": S,
        "weeks": {"regend": S, "playoffs": ("list", S), "optimize": S},
    },
    "work": {
        "view": S, "give": ("list", ENTRY), "get": ("list", ENTRY), "mine": ("list", ENTRY), "theirs": ("list", ENTRY),
        "target": ENTRY, "teams": ("list", {"name": S, "players": ("list", ENTRY)}), "my_team": S,
    },
})
LISTED = ("list", {"input": S, "player": ("or", S, PLAYER), "note": S})
SIDE = {"total": S, "players": ("list", PLAYER), "not_found": ("list", S)}
STRUCTURED = {
    "summary": S, "as_of": S, "setting": SETTING, "week": S, "default_week": S, "weeks": ("list", S),
    "site_url": S, "state": STATE, "notes": ("list", S),
    # get_values, get_player_value, trade_targets
    "players": ("list", PLAYER),
    "results": ("list", {"input": S, "player": ("or", S, PLAYER), "match": S, "suggestions": ("list", S), "note": S}),
    "player": PLAYER, "targets": ("list", TARGET), "nearest": TARGET, "my_team": S, "weakest": S,
    "slots": ("list", {"pos": S, "weakest": S, "weakest_value": S, "typical": S, "gap": S}),
    # compare_trade
    "side_a": SIDE, "side_b": SIDE, "difference": S, "net_for_you": S, "verdict": S, "method": S, "not_found": ("list", S),
    "lineup": {"delta": S, "not_on_roster": ("list", S),
               "changes": ("list", {"pos": S, "out": S, "out_value": S, "in": S, "in_value": S})},
    "ambiguous": ("list", {"input": S, "suggestions": ("list", S)}),
    # read_state, make_state
    "lists": {k: LISTED for k in ("give", "get", "mine", "theirs", "target")},
    "unmatched": ("list", S), "teams": ("list", {"name": S, "players": S}),
    # explain
    "topic": S, "text": S,
}
CALL_RESULT = {"content": ("list", {"type": S, "text": S}), "structuredContent": STRUCTURED, "isError": S}
INIT_RESULT = {"protocolVersion": S, "capabilities": {"tools": {"listChanged": S}},
               "serverInfo": {"name": S, "version": S, "build": S}, "instructions": S}
LIST_RESULT = {"tools": ("list", {"name": S, "description": S, "inputSchema": "json-schema",
                                  "annotations": {"readOnlyHint": S, "openWorldHint": S}})}
RPC_REPLY = {"jsonrpc": S, "id": S, "result": ("or", CALL_RESULT, INIT_RESULT, LIST_RESULT),
             "error": {"code": S, "message": S}}

PUBLIC_TOOLS = ["get_values", "get_player_value", "trade_targets", "compare_trade", "read_state", "make_state", "explain"]
# The only argument names the public tools take.
PUBLIC_ARGUMENTS = {
    "scoring", "teams", "superflex", "slots", "state", "week", "position", "limit", "names", "league_paste",
    "league_teams", "my_team", "player_name", "range_pct", "give", "get", "side_a", "side_b", "mine", "theirs",
    "target", "view", "topic",
}
SCHEMA_KEYWORDS = {"type", "properties", "required", "description", "enum", "default", "minimum", "maximum",
                   "minLength", "minItems", "maxItems", "items"}


def _schema_errors(node, path: str) -> list[str]:
    """JSON Schema keywords only, and under each "properties" only the public argument names (or a nested item's)."""
    if not isinstance(node, dict):
        return [] if not isinstance(node, list) else [e for i, v in enumerate(node) for e in _schema_errors(v, f"{path}[{i}]")]
    errors = [f"{path}: schema keyword {k!r} not allowed" for k in node if k not in SCHEMA_KEYWORDS]
    for k, v in node.items():
        if k == "properties":
            for name, sub in v.items():
                if path.count("properties") == 0 and name not in PUBLIC_ARGUMENTS:
                    errors.append(f"{path}.properties: argument {name!r} not allowed")
                elif path.count("properties") > 0 and name not in {"name", "players"}:
                    errors.append(f"{path}.properties: item field {name!r} not allowed")
                errors += _schema_errors(sub, f"{path}.properties.{name}")
        elif k == "items":
            errors += _schema_errors(v, f"{path}.items")
    return errors


def allowlist_errors(value, schema, path: str = "$") -> list[str]:
    """Every key in `value` that `schema` does not allow (empty list = clean)."""
    if schema == S:
        return [] if value is None or isinstance(value, (str, int, float, bool)) else [f"{path}: expected a scalar"]
    if schema == "json-schema":
        return _schema_errors(value, path)
    if isinstance(schema, tuple) and schema[0] == "or":
        tried = [allowlist_errors(value, alt, path) for alt in schema[1:]]
        return [] if any(not t for t in tried) else min(tried, key=len)
    if isinstance(schema, tuple) and schema[0] == "list":
        if not isinstance(value, list):
            return [f"{path}: expected a list"]
        return [e for i, v in enumerate(value) for e in allowlist_errors(v, schema[1], f"{path}[{i}]")]
    if isinstance(schema, tuple) and schema[0] == "map":
        if not isinstance(value, dict):
            return [f"{path}: expected an object keyed by player"]
        bad = [f"{path}: key {k!r} is not a player key" for k in value if not str(k).isdigit()]
        return bad + [e for k, v in value.items() for e in allowlist_errors(v, schema[1], f"{path}.{k}")]
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            return [f"{path}: expected an object"]
        out = []
        for k, v in value.items():
            if k not in schema:
                out.append(f"{path}: key {k!r} is not on the public allowlist")
            else:
                out += allowlist_errors(v, schema[k], f"{path}.{k}")
        return out
    raise AssertionError(f"bad schema at {path}: {schema!r}")


def reply_errors(name: str, body) -> list[str]:
    """Allowlist errors for one recorded reply, by its file name (values_* or mcp_*)."""
    if name.startswith("values_"):
        schema = VALUES_ERROR if isinstance(body, dict) and "error" in body else VALUES_ANSWER
        return [f"{name}: {e}" for e in allowlist_errors(body, schema)]
    if name.startswith("mcp_"):
        errors = [f"{name}: {e}" for e in allowlist_errors(body, RPC_REPLY)]
        tools = (body.get("result") or {}).get("tools")
        if tools is not None and [t.get("name") for t in tools] != PUBLIC_TOOLS:
            errors.append(f"{name}: tools/list is {[t.get('name') for t in tools]}, not the public tools")
        return errors
    if name.startswith("cell_"):
        if isinstance(body, dict) and "error" in body:
            return [f"{name}: {e}" for e in allowlist_errors(body, VALUES_ERROR)]
        return (public_data_schema.table_findings(name, body, cell_id=public_data_schema.SERVED_CELL_ID)
                + public_data_schema.text_findings(name, json.dumps(body)))
    return [f"{name}: not a recorded reply (values_*, cell_* or mcp_*)"]


def scan_copy(name: str, body):
    """A cell table's ddf and prior ship at full precision, as in data/ (Q8 A; table_findings checks the precision of
    every column). The denylist's 3-decimal rule is for text, so it reads them at 1 dp."""
    if not name.startswith("cell_") or not isinstance(body, dict) or not isinstance(body.get("rows"), list):
        return body
    full = [i for i, f in enumerate(public_data_schema.ROW_FIELDS) if f in public_data_schema.FULL_PRECISION]
    return {**body, "rows": [[round(v, 1) if i in full and isinstance(v, float) else v for i, v in enumerate(r)]
                             for r in body["rows"]]}


def dir_errors(root: Path) -> list[str]:
    """Denylist findings (public_privacy.check_dir) plus allowlist errors for every reply in `root`."""
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted(root.glob("*.json")):
            body = json.loads(path.read_text(encoding="utf-8"))
            Path(tmp, path.name).write_text(json.dumps(scan_copy(path.stem, body)) if path.stem.startswith("cell_")
                                            else path.read_text(encoding="utf-8"), encoding="utf-8")
        findings = list(public_privacy.check_dir(Path(tmp)))
    for path in sorted(root.glob("*.json")):
        findings += reply_errors(path.stem, json.loads(path.read_text(encoding="utf-8")))
    return findings


def dist_ready() -> bool:
    page = DIST / "index.html"
    return (shutil.which("node") is not None and (DIST / "assets/value-model.js").exists()
            and (DIST / "v2/ddf-state.js").exists() and page.exists() and 'id="players-data"' in page.read_text(encoding="utf-8"))


# The requests the fixtures answer (tests/node/public_endpoint_check.mjs records exactly these).
EXPECTED_FIXTURES = {
    "values_default", "values_half_ppr_10_superflex", "values_custom_league", "values_series_prior", "values_overrides",
    "values_week_asked", "values_err_basis", "values_err_split", "values_err_include_charts", "values_err_include_audit",
    "values_err_week_unavailable", "values_err_week_invalid", "values_err_scoring", "values_err_teams",
    "values_err_ov_unreadable", "values_err_internal", "values_err_league_split",
    "values_err_league_split_charts", "values_err_league_basis", "values_err_league_split_query",
    "cell_three_qb", "cell_other_rb_te", "cell_smallest", "cell_largest",
    *(f"cell_err_{e}" for e in ("week_differs", "basis_differs", "teams", "no_flex", "six_qb", "scoring", "fraction", "negative",
                                "superflex", "missing", "twice", "unknown", "long", "not_ready", "not_priced")),
    "mcp_initialize", "mcp_tools_list", "mcp_make_state", "mcp_get_values", "mcp_get_values_wr_week",
    "mcp_get_values_week_unavailable", "mcp_get_player_value", "mcp_trade_targets", "mcp_trade_targets_league",
    "mcp_compare_trade", "mcp_compare_trade_lineup", "mcp_compare_trade_by_source", "mcp_read_state",
    "mcp_find_trades_not_public", "mcp_audit_values_not_public", "mcp_risers_fallers_not_public",
    "mcp_explain_private_topic",
    *(f"mcp_explain_{t}" for t in ("methodology", "value_scale", "scoring_formats", "superflex", "tiers", "agreement",
                                   "market_consensus", "how_to_trade")),
}


class PublicEndpointFixtures(unittest.TestCase):
    def test_fixture_set_is_complete(self):
        self.assertEqual({p.stem for p in FIXTURES.glob("*.json")}, EXPECTED_FIXTURES)

    def test_committed_replies_pass_denylist_and_allowlist(self):
        self.assertEqual(dir_errors(FIXTURES), [])

    def test_public_text_says_data_driven_football_values(self):
        init = json.loads((FIXTURES / "mcp_initialize.json").read_text(encoding="utf-8"))
        tools = json.loads((FIXTURES / "mcp_tools_list.json").read_text(encoding="utf-8"))["result"]["tools"]
        values = json.loads((FIXTURES / "values_default.json").read_text(encoding="utf-8"))
        self.assertIn("Data Driven Football values", init["result"]["instructions"])
        for name in ("get_values", "get_player_value", "compare_trade", "explain"):
            self.assertIn("Data Driven Football values", next(t for t in tools if t["name"] == name)["description"])
        self.assertTrue(values["attribution"].startswith("Data Driven Football values"))

    def test_seeded_bad_variants_fail(self):
        values = json.loads((FIXTURES / "values_default.json").read_text(encoding="utf-8"))
        call = json.loads((FIXTURES / "mcp_get_values.json").read_text(encoding="utf-8"))
        cell = json.loads((FIXTURES / "cell_three_qb.json").read_text(encoding="utf-8"))
        cases = {
            "extra cell key": ("cell_x", {**cell, "sources": []}, "schema"),
            "cell column at full precision": ("cell_x", {**cell, "rows": [[*cell["rows"][0][:5], 12.345, *cell["rows"][0][6:]]]}, "schema"),
            "source name in a cell": ("cell_x", {**cell, "build": "tv-razzball"}, "denylist"),
            "extra top-level key": ("values_x", {**values, "sources_included": []}, "allowlist"),
            "extra player key": ("values_x", {**values, "players": [{**values["players"][0], "chart_values": {}}]}, "allowlist"),
            "extra structured key": ("mcp_x", {**call, "result": {**call["result"], "structuredContent": {
                **call["result"]["structuredContent"], "missing_sources": []}}}, "allowlist"),
            "private tool listed": ("mcp_x", {"jsonrpc": "2.0", "id": 1, "result": {"tools": [
                {"name": "audit_values", "description": "x", "inputSchema": {"type": "object"}}]}}, "allowlist"),
            "source name in text": ("values_x", {**values, "attribution": "values from FantasyPros"}, "denylist"),
            "private host": ("values_x", {**values, "attribution": "https://ddf.galleryparkholdings.com/"}, "denylist"),
            "platform next to a value": ("mcp_x", {**call, "result": {**call["result"], "content": [
                {"type": "text", "text": "ESPN projections 12.4"}]}}, "denylist"),
        }
        for label, (name, body, kind) in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                Path(tmp, f"{name}.json").write_text(json.dumps(body), encoding="utf-8")
                errors = dir_errors(Path(tmp))
                self.assertTrue(errors, f"{label}: the {kind} check passed it")


@unittest.skipUnless(dist_ready(), "needs node and a built dist/ (make sync), or DDF_DIST")
class PublicEndpointLive(unittest.TestCase):
    def test_fresh_replies_pass_and_match_the_public_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run([*NODE, str(ROOT / "tests/node/public_endpoint_check.mjs"), str(DIST), "--out", tmp],
                                 capture_output=True, text=True, timeout=900, cwd=ROOT)
            self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr[-3000:])
            self.assertTrue(out.stdout.strip().endswith("ok"))
            self.assertEqual({p.stem for p in Path(tmp).glob("*.json")}, EXPECTED_FIXTURES)
            self.assertEqual(dir_errors(Path(tmp)), [])
            # The grid build's own source checks (build_public_data.py), on leagues outside the grid.
            bundle = json.loads((DIST / "assets" / "comparison-sources-data.json").read_text(encoding="utf-8"))
            page = (DIST / "index.html").read_text(encoding="utf-8")
            players = json.loads(re.search(r'id="players-data"[^>]*>(.*?)</script>', page, re.S).group(1))["players"]
            pos_of = {int(p["player_key"]): p["pos"] for p in players}
            tables = [p for p in sorted(Path(tmp).glob("cell_*.json")) if not p.stem.startswith("cell_err_")]
            self.assertEqual(len(tables), 4)
            for path in tables:
                doc = json.loads(path.read_text(encoding="utf-8"))
                self.assertGreater(len(doc["rows"]), 200, path.stem)
                self.assertEqual(public_data_schema.fingerprint_findings(path.stem, doc, source_columns(bundle)), [])
                self.assertEqual(public_data_schema.linear_fit_findings(path.stem, doc, source_columns(bundle, digits=None), pos_of), [])

    # Not a default check: a later PR may change the private answers on purpose, and CI checkouts are shallow.
    @unittest.skipUnless(os.environ.get("PRIVATE_ENDPOINT_BASE"), "set PRIVATE_ENDPOINT_BASE=<git ref> to compare with it")
    def test_private_answers_unchanged(self):
        out = subprocess.run([*NODE, str(ROOT / "tests/node/private_endpoint_unchanged_check.mjs"), str(DIST),
                              "--baseline", os.environ["PRIVATE_ENDPOINT_BASE"]],
                             capture_output=True, text=True, timeout=900, cwd=ROOT)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr[-3000:])
        self.assertTrue(out.stdout.strip().endswith("ok"))


if __name__ == "__main__":
    unittest.main()
