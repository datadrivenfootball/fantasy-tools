"""JEG-2234: approved findings of public.monitoring_security_posture().

config/security_approvals.json names the views and the one table Jeremy approved. They must not keep the security alert open, and no
other finding may hide behind it: not another view, not another category, not a changed definition of the same view,
and not a broken list.
"""
import contextlib
import copy
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from pipelines import build_monitoring_summary as bms
from pipelines import monitor_alerts as ma

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "config/security_approvals.json"
VIEW = "public.draft_projections_latest"
INJURY_VIEW = "public.draft_injury_status"
LEAGUES = "public.draft_leagues (authenticated)"   # a table people save to, as the function names the grant
GRANTS = "anon_or_auth_write_grants"
KINDS = ("tables_without_rls", "anon_or_auth_write_grants", "public_definer_views", "mutable_search_path_functions",
         "anon_executable_definer_functions")
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def posture(ok=False, **found):
    """What the database function returns, with these names found."""
    names = {k: list(found.get(k, [])) for k in KINDS}
    return {"schema": "ddf-security-posture-v1", "checked_at": NOW.isoformat(), "ok": ok, "api_definer_views_accepted": 5,
            **{k: len(v) for k, v in names.items()}, "details": names}


def approved_only():
    return posture(public_definer_views=[VIEW])


def alert(sec):
    found = ma.evaluate({"security": sec, "checks": []}, {}, NOW)
    return found[0] if found else None


def approvals():
    """The module as monitor_alerts.py imports it."""
    return ma.security_approvals


class ApprovedFindingTest(unittest.TestCase):
    def test_the_approved_view_alone_raises_no_alert(self):
        self.assertIsNone(alert(approved_only()))

    def test_both_approved_views_together_raise_no_alert(self):
        self.assertIsNone(alert(posture(public_definer_views=[VIEW, INJURY_VIEW])))

    def test_the_approved_table_raises_no_alert_alone_or_with_the_views(self):
        self.assertIsNone(alert(posture(**{GRANTS: [LEAGUES]})))
        self.assertIsNone(alert(posture(public_definer_views=[VIEW, INJURY_VIEW], **{GRANTS: [LEAGUES]})))

    def test_any_other_write_grant_or_finding_still_alerts_next_to_the_approved_table(self):
        for name in ("public.draft_leagues (anon)", "public.draft_leagues", "api.draft_leagues (authenticated)",
                     "public.draft_leagues_v2 (authenticated)", "public.draft_league (authenticated)", LEAGUES + " "):
            with self.subTest(name=name):
                body = alert(posture(**{GRANTS: sorted([LEAGUES, name])})).body
                self.assertIn(f"- {GRANTS}: 1\n", body)
                self.assertIn(name, body)
        for kind in KINDS:
            if kind != GRANTS:
                for name in (LEAGUES, "public.draft_leagues"):   # above all: its row security turned off
                    with self.subTest(kind=kind, name=name):
                        self.assertIn(f"- {kind}: 1\n", alert(posture(**{GRANTS: [LEAGUES], kind: [name]})).body)

    def test_every_other_finding_still_alerts_next_to_it(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                sec = approved_only()
                sec[kind] += 1
                sec["details"][kind].append("public.other_thing")
                body = alert(sec).body
                self.assertIn(f"- {kind}: 1\n", body, "the approved view is not in the count")
                self.assertIn("public.other_thing", body)
                self.assertIn(f"Approved, not counted: {VIEW}", body)

    def test_the_name_and_the_kind_must_match_exactly(self):
        for name in ("public.draft_projections_latest_v2", "public.draft_projections", "api.draft_projections_latest",
                     "public.Draft_Projections_Latest", VIEW + " "):
            with self.subTest(name=name):
                self.assertIsNotNone(alert(posture(public_definer_views=[name])))
        for kind in KINDS:
            if kind != "public_definer_views":
                with self.subTest(kind=kind):
                    self.assertIsNotNone(alert(posture(**{kind: [VIEW]})))

    def test_a_finding_that_is_counted_but_not_named_alerts(self):
        """The function names at most 25 per category, and an answer can be incomplete."""
        for change in ({"public_definer_views": 2}, {"details": {}}, {"details": None}, {"public_definer_views": "1"},
                       {"public_definer_views": None}, {"public_definer_views": True}, {"tables_without_rls": 1}):
            with self.subTest(change=change):
                self.assertIsNotNone(alert({**approved_only(), **change}))
        sec = approved_only()
        sec["details"]["public_definer_views"].append("public.other_view")   # named, but the count says 1
        self.assertIn("public.other_view", alert(sec).body)

    def test_a_category_this_code_does_not_know_alerts(self):
        self.assertIn("public_buckets: 1", alert({**approved_only(), "public_buckets": 1}).body)
        sec = approved_only()
        sec["details"]["public_buckets"] = ["exports"]
        self.assertIn("exports", alert(sec).body)
        self.assertIsNotNone(alert(posture()), "not clean, and nothing says why")

    def test_an_odd_shape_is_a_finding_and_stops_nothing(self):
        """One TypeError here would stop every alert and the summary build."""
        for odd in (5, True, 1.5, "x", {"a": 1}, [5], [None, {"a": 1}], [["x"]]):
            for change in ({"new_cat": odd}, {"tables_without_rls": odd}, {"details": odd},
                           {"details": {**approved_only()["details"], "new_cat": odd}},
                           {"details": {**approved_only()["details"], "tables_without_rls": odd}},
                           {"details": {"public_definer_views": odd}}):
                with self.subTest(change=change):
                    sec = {**approved_only(), **change}
                    self.assertIsNotNone(alert(sec))
                    self.assertIs(False, bms.security_snapshot(lambda: sec)["only_approved"])

    def test_the_run_prints_what_it_left_out(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            summary, health = Path(d) / "s.json", Path(d) / "h.json"
            summary.write_text(json.dumps({"security": approved_only(), "checks": []}))
            health.write_text("{}")
            self.assertEqual(0, ma.main(["--summary", str(summary), "--import-health", str(health), "--dry-run"]))
        self.assertIn(f"approved, no alert: public_definer_views {VIEW}", out.getvalue())
        self.assertIn("0 alert condition(s) hold", out.getvalue())


class BrokenListTest(unittest.TestCase):
    """A list that cannot be trusted approves nothing."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("migrations", "rollbacks"):
            shutil.copytree(ROOT / "supabase" / name, self.root / "supabase" / name)
        (self.root / "config").mkdir()
        self.doc = json.loads(LIST.read_text(encoding="utf-8"))
        self.entry = self.doc["approved"][0]
        self.first = self.entry["defined_in"]
        self.sql = self.root / self.first
        self.enterContext(mock.patch.object(approvals(), "ROOT", self.root))

    def check(self, doc=None, text=None):
        path = self.root / "config/security_approvals.json"
        path.write_text(text if text is not None else json.dumps(doc or self.doc), encoding="utf-8")
        return alert(approved_only())

    def test_the_copy_itself_is_good(self):
        self.assertIsNone(self.check())

    def test_an_unreadable_or_malformed_list_approves_nothing(self):
        self.assertIsNotNone(alert(approved_only()), "no list at all")
        for text in ("", "{", "[]", "null", '{"schema": 1}', '{"schema": 2, "approved": []}', '{"schema": 1, "approved": {}}'):
            with self.subTest(text=text):
                self.assertIn("The list of approved findings was not used", self.check(text=text).body)

    def test_one_bad_entry_voids_the_list(self):
        good = self.entry
        bad = [{**good, "kind": k} for k in ("unknown_kind", "tables_without_rls", "", None)]
        bad += [{**good, "object": o} for o in ("public.*", "public.draft_%", "public.draft_projections_.*", "public.", "", None,
                                                 ["public.a"], "public.other_view")]
        bad += [{**good, "approved_on": v} for v in ("", "soon", None)] + [{**good, "reason": " "}, {**good, "approved_by": ""}]
        bad += [{**good, "defined_in": v} for v in ("", "docs/x.sql", "supabase/migrations/none.sql", "supabase/migrations/../x.sql")]
        bad += [{**good, "files": v} for v in ({}, None, [self.first], {self.first: "0" * 64}, {self.first: None},
                                               {**good["files"], "supabase/migrations/none.sql": "0" * 64})]
        bad += [{**good, "until": "2027"}, "public.x", None]
        bad += [{k: v for k, v in good.items() if k != field} for field in good]
        for entry in bad:
            for entries in ([entry], [good, entry]):
                with self.subTest(entry=entry, n=len(entries)):
                    self.assertIsNotNone(self.check({**self.doc, "approved": entries}))

    def test_only_a_signed_in_write_grant_can_be_approved_and_by_its_full_name(self):
        good = next(e for e in self.doc["approved"] if e["kind"] == GRANTS)
        self.assertIsNone(self.check({**self.doc, "approved": [self.entry, good]}))
        for change in ({"object": "public.draft_leagues (anon)"}, {"object": "public.draft_leagues"},
                       {"object": "public.draft_leagues (authenticated, anon)"}, {"object": "draft_leagues (authenticated)"},
                       {"object": "public.* (authenticated)"}, {"object": "public.other (authenticated)"},
                       {"kind": "public_definer_views"}, {"kind": "tables_without_rls"}):
            with self.subTest(change=change):
                self.assertIsNotNone(self.check({**self.doc, "approved": [self.entry, {**good, **change}]}))

    def test_a_changed_rule_on_the_table_ends_the_approval(self):
        """A policy or a grant in the file that makes the table, or in a new one."""
        self.assertIsNone(self.check())
        path = self.root / "supabase/migrations/draft_leagues_20261229.sql"
        before = path.read_text()
        path.write_text(before.replace("grant select, delete on", "grant select, delete, truncate on"))
        self.assertNotEqual(before, path.read_text())
        self.assertIn("Review the table again", self.check().body)
        path.write_text(before)
        later = self.root / "supabase/migrations/later.sql"
        later.write_text("create policy everyone on public.draft_leagues for delete to authenticated using (true);")
        self.assertIn("later.sql is not in the approval", self.check().body)

    def test_a_changed_definition_ends_the_approval(self):
        self.sql.write_text(self.sql.read_text().replace("f.team,", "f.team, n.email,"))
        body = self.check().body
        self.assertIn(f"{self.first} changed since the approval", body)
        self.assertIn("Review the view again, then update its entry in config/security_approvals.json", body)

    def test_another_file_that_names_the_view_ends_the_approval(self):
        """Every directory with SQL that gets applied, and any case of the extension."""
        for rel, sql in (("supabase/migrations/later.sql", f"create or replace view {VIEW} as select * from public.players;"),
                         ("supabase/migrations/later.SQL", 'CREATE VIEW "public"."Draft_Projections_Latest" as select 1;'),
                         ("supabase/rollbacks/later.sql", "alter view public.other rename to draft_projections_latest;"),
                         ("sql/migrations/later.sql", f"drop view {VIEW};"), ("sql/contract/later.Sql", f"-- {VIEW}"),
                         ("pipelines/sql/later.sql", f"grant all on {VIEW} to anon;")):
            with self.subTest(rel=rel):
                path = self.root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(sql)
                self.assertIn(f"{rel} is not in the approval", self.check().body)
                path.unlink()
                self.assertIsNone(self.check())

    def test_a_redefined_view_can_be_approved_again(self):
        """All files that name the view are reviewed together, also one that only mentions it."""
        added = {"supabase/migrations/later.sql": f"create or replace view {VIEW} as select season from public.x;",
                 "supabase/rollbacks/later.sql": f"-- puts back {VIEW}"}
        for rel, sql in added.items():
            (self.root / rel).parent.mkdir(exist_ok=True)
            (self.root / rel).write_text(sql)
            self.assertIsNotNone(self.check(), "not reviewed yet")
            self.entry["files"][rel] = hashlib.sha256(sql.encode()).hexdigest()
            self.entry["defined_in"] = "supabase/migrations/later.sql"
            self.assertIsNone(self.check(), "reviewed")
        for rel in (self.first, *added):
            with self.subTest(changed=rel):
                before = (self.root / rel).read_bytes()
                (self.root / rel).write_bytes(before + b"\n")
                self.assertIn(f"{rel} changed since the approval", self.check().body)
                (self.root / rel).unlink()
                self.assertIn(f"{rel} is gone or no longer names it", self.check().body)
                (self.root / rel).write_bytes(before)


class ListInTheRepoTest(unittest.TestCase):
    def test_every_approval_still_matches_its_definition(self):
        """Fails in the PR that changes an approved view, before the alert does."""
        self.assertEqual({("public_definer_views", VIEW), ("public_definer_views", INJURY_VIEW), (GRANTS, LEAGUES)},
                         set(approvals().load()))

    def test_the_check_reads_every_directory_with_sql_that_gets_applied(self):
        """archive/, docs/ and tests/ hold SQL that nobody applies. A new SQL directory must be added to SQL_DIRS."""
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        sql = [f for f in listed.split("\0") if f.lower().endswith(".sql")]
        self.assertGreater(len(sql), 60)
        self.assertEqual([], [f for f in sql if not f.startswith(
            (*(f"{d}/" for d in approvals().SQL_DIRS), "archive/", "docs/", "tests/"))])


class StatusPageTest(unittest.TestCase):
    """The page gets the verdict with the posture: the database's own answer stays as it is, the approval next to it."""

    def snapshot(self, sec):
        return bms.security_snapshot(lambda: copy.deepcopy(sec))

    def card(self, sec):
        """Run the page's own renderSecurity in node. Returns (card status, card html)."""
        html = (ROOT / "modules/status.html").read_text(encoding="utf-8")
        start = html.index("function renderSecurity(")
        source = html[start:html.index("\nfunction ", start + 1)]
        js = """const RANK=["ok","unk","warn","bad"], worst=(...s)=>s.flat().reduce((a,b)=>RANK.indexOf(b)>RANK.indexOf(a)?b:a,"ok");
        const esc=String, when=String, pill=(s,t)=>`[${s} ${t}]`, ageStatus=()=>"ok", feedLine=()=>"", missing=()=>"";
        let out; const card=(g,id,title,st,body)=>{out=[st,body]};\n""" + source + """
        renderSecurity({summary:{doc:{security:""" + json.dumps(sec) + """},status:"ok"}}); console.log(JSON.stringify(out));"""
        run = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
        self.assertEqual("", run.stderr)
        return json.loads(run.stdout)

    def test_the_summary_keeps_the_answer_and_adds_the_approval(self):
        snap = self.snapshot(approved_only())
        self.assertEqual({"public_definer_views": [VIEW]}, snap.pop("approved"))
        self.assertIs(True, snap.pop("only_approved"))
        self.assertEqual(approved_only(), snap)
        self.assertEqual(posture(ok=True), self.snapshot(posture(ok=True)))
        both = self.snapshot(posture(public_definer_views=[VIEW, "public.other_view"]))
        self.assertIs(False, both["only_approved"])
        self.assertIsNotNone(alert(both), "the alert reads the summary with these fields in it")
        self.assertIsNone(alert(self.snapshot(approved_only())))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_card_says_approved_and_is_red_for_anything_else(self):
        status, body = self.card(self.snapshot(approved_only()))
        self.assertEqual("ok", status)
        self.assertIn(f"approved: {VIEW}", body)
        self.assertNotIn("[bad", body)
        status, body = self.card(self.snapshot(posture(public_definer_views=[VIEW], **{GRANTS: [LEAGUES]})))
        self.assertEqual("ok", status)
        self.assertIn(f"approved: {LEAGUES}", body)
        self.assertNotIn("[bad", body)
        for sec in (posture(public_definer_views=[VIEW, "public.other_view"]), posture(public_definer_views=["public.other_view"]),
                    posture(public_definer_views=[VIEW], tables_without_rls=["public.open_table"])):
            with self.subTest(sec=sec["details"]):
                status, body = self.card(self.snapshot(sec))
                self.assertEqual("bad", status)
                self.assertIn("[bad 1]", body)
        self.assertEqual("bad", self.card(approved_only())[0], "a summary without the approval stays red")
        self.assertEqual("bad", self.card(self.snapshot({**approved_only(), "details": {"public_definer_views": 5}}))[0])


if __name__ == "__main__":
    unittest.main()
