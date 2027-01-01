"""League settings loader for the DDF auction draft tool (JEG-1672).
Tests for app/draft/draft-league.js.

Gate: python3 -m unittest tests.test_draft_league

Fixture provenance: see tests/fixtures/draft_league/README.md.
  - sleeper_{league,users,drafts}.json: real Sleeper API data, sanitized
  - espn_league.json: reconstructed (all public ESPN leagues returned 401/404)
  - *-reconstructed.txt: paste text reconstructions (login-walled platform pages)
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "draft_league"


def _node():
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def _run(js: str) -> object:
    """Run a JS snippet in the module's cwd, return parsed JSON."""
    full = (
        "const DL=require('./app/draft/draft-league.js');"
        + js
    )
    result = subprocess.run(
        [_node(), "-e", full],
        capture_output=True, text=True, check=True, cwd=ROOT
    )
    return json.loads(result.stdout)


# ---------------------------------------------------------------------------
# parseRef
# ---------------------------------------------------------------------------

class ParseRef(unittest.TestCase):

    def _ref(self, text):
        return _run(f"process.stdout.write(JSON.stringify(DL.parseRef({json.dumps(text)})))")

    def test_sleeper_url(self):
        r = self._ref("https://sleeper.com/leagues/784452439588028416/team")
        self.assertEqual(r["platform"], "sleeper")
        self.assertEqual(r["id"], "784452439588028416")

    def test_sleeper_app_url(self):
        r = self._ref("sleeper.app/leagues/123456789012345678")
        self.assertEqual(r["platform"], "sleeper")

    def test_espn_url_with_season(self):
        r = self._ref("https://fantasy.espn.com/football/league?leagueId=336358&seasonId=2026")
        self.assertEqual(r["platform"], "espn")
        self.assertEqual(r["id"], "336358")
        self.assertEqual(r["season"], "2026")

    def test_espn_url_without_season(self):
        r = self._ref("https://fantasy.espn.com/football/league/settings?leagueId=12345")
        self.assertEqual(r["platform"], "espn")
        self.assertEqual(r["id"], "12345")
        self.assertNotIn("season", r or {})

    def test_espn_url_with_season_before_league(self):
        r = self._ref("https://fantasy.espn.com/football/league?seasonId=2026&leagueId=336358")
        self.assertEqual(r, {"platform": "espn", "id": "336358", "season": "2026"})

    def test_yahoo_url(self):
        r = self._ref("https://football.fantasysports.yahoo.com/f1/848938")
        self.assertEqual(r["platform"], "yahoo")
        self.assertEqual(r["id"], "848938")

    def test_bare_sleeper_id(self):
        r = self._ref("784452439588028416")
        self.assertEqual(r["platform"], "sleeper")

    def test_bare_espn_id(self):
        r = self._ref("336358")
        self.assertEqual(r["platform"], "espn")

    def test_null_on_garbage(self):
        r = self._ref("not a league")
        self.assertIsNone(r)

    def test_null_on_empty(self):
        r = self._ref("")
        self.assertIsNone(r)


# ---------------------------------------------------------------------------
# settingsUrl
# ---------------------------------------------------------------------------

class SettingsUrl(unittest.TestCase):

    def _url(self, platform, id_):
        return _run(
            f"process.stdout.write(JSON.stringify(DL.settingsUrl({{platform:{json.dumps(platform)},id:{json.dumps(id_)}}})))"
        )

    def test_espn(self):
        u = self._url("espn", "336358")
        self.assertIn("336358", u)
        self.assertIn("espn.com", u)

    def test_yahoo(self):
        u = self._url("yahoo", "848938")
        self.assertIn("848938", u)
        self.assertIn("yahoo.com", u)

    def test_sleeper(self):
        u = self._url("sleeper", "784452439588028416")
        self.assertIn("784452439588028416", u)
        self.assertIn("sleeper.com", u)


# ---------------------------------------------------------------------------
# fromSleeper
# ---------------------------------------------------------------------------

class FromSleeper(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.league  = json.loads((FIX / "sleeper_league.json").read_text())
        cls.users   = json.loads((FIX / "sleeper_users.json").read_text())
        cls.drafts  = json.loads((FIX / "sleeper_drafts.json").read_text())

    def _convert(self):
        js = (
            f"const lg={json.dumps(self.league)};"
            f"const us={json.dumps(self.users)};"
            f"const dr={json.dumps(self.drafts)};"
            "process.stdout.write(JSON.stringify(DL.fromSleeper(lg,us,dr)))"
        )
        return _run(js)

    def test_platform(self):
        r = self._convert()
        self.assertEqual(r["platform"], "sleeper")

    def test_league_id(self):
        r = self._convert()
        self.assertEqual(r["leagueId"], str(self.league["league_id"]))

    def test_name(self):
        r = self._convert()
        self.assertEqual(r["name"], self.league["name"])

    def test_teams_count(self):
        r = self._convert()
        self.assertEqual(len(r["teams"]), len(self.users))

    def test_teams_names_from_metadata(self):
        # Users with team_name in metadata should use it
        r = self._convert()
        # First user (index 0) has team_name "Team 1" in fixture
        self.assertEqual(r["teams"][0]["name"], "Team 1")

    def test_teams_names_fallback_to_display_name(self):
        # Users without team_name should fall back to display_name
        r = self._convert()
        # Second user (index 1) has empty team_name in fixture -> uses display_name
        self.assertEqual(r["teams"][1]["name"], "user2")

    def test_budget_default(self):
        # No budget key in draft settings -> default 200
        r = self._convert()
        self.assertEqual(r["budget"], 200)

    def test_budget_on_teams(self):
        r = self._convert()
        for t in r["teams"]:
            self.assertEqual(t["budget"], 200)

    def test_min_bid(self):
        r = self._convert()
        self.assertEqual(r["minBid"], 1)

    def test_slots_qb(self):
        r = self._convert()
        # Fixture has QB, QB -> 2 QBs
        self.assertEqual(r["slots"]["QB"], 2)

    def test_slots_rb(self):
        r = self._convert()
        self.assertEqual(r["slots"]["RB"], 3)

    def test_slots_wr(self):
        r = self._convert()
        self.assertEqual(r["slots"]["WR"], 3)

    def test_slots_te(self):
        r = self._convert()
        self.assertEqual(r["slots"]["TE"], 2)

    def test_slots_flex(self):
        r = self._convert()
        self.assertEqual(r["slots"]["FLEX"], 3)

    def test_slots_bn(self):
        r = self._convert()
        self.assertEqual(r["slots"]["BN"], 14)

    def test_scoring_pass_yds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["pass_yds"], 0.04)

    def test_scoring_pass_tds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["pass_tds"], 4.0)

    def test_scoring_ints(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["ints"], -2.0)

    def test_scoring_rush_yds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rush_yds"], 0.1)

    def test_scoring_rush_tds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rush_tds"], 6.0)

    def test_scoring_rec(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rec"], 1.0)

    def test_scoring_rec_yds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rec_yds"], 0.1)

    def test_scoring_rec_tds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rec_tds"], 6.0)

    def test_scoring_fum_lost(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["fum_lost"], -2.0)

    def test_scoring_label_ppr(self):
        r = self._convert()
        self.assertEqual(r["scoringLabel"], "PPR")

    def test_budget_from_draft_settings(self):
        """When draft.settings.budget is present, use it."""
        drafts_with_budget = [dict(self.drafts[0], settings={"budget": 250})]
        js = (
            f"const lg={json.dumps(self.league)};"
            f"const us={json.dumps(self.users)};"
            f"const dr={json.dumps(drafts_with_budget)};"
            "process.stdout.write(JSON.stringify(DL.fromSleeper(lg,us,dr)))"
        )
        r = _run(js)
        self.assertEqual(r["budget"], 250)

    def test_half_ppr_label(self):
        lg = dict(self.league, scoring_settings=dict(self.league["scoring_settings"], rec=0.5))
        js = (
            f"const lg={json.dumps(lg)};"
            f"const us={json.dumps(self.users)};"
            "process.stdout.write(JSON.stringify(DL.fromSleeper(lg,us,[])))"
        )
        r = _run(js)
        self.assertEqual(r["scoringLabel"], "Half PPR")

    def test_standard_label(self):
        lg = dict(self.league, scoring_settings=dict(self.league["scoring_settings"], rec=0))
        js = (
            f"const lg={json.dumps(lg)};"
            f"const us={json.dumps(self.users)};"
            "process.stdout.write(JSON.stringify(DL.fromSleeper(lg,us,[])))"
        )
        r = _run(js)
        self.assertEqual(r["scoringLabel"], "Standard")


# ---------------------------------------------------------------------------
# fromEspn
# ---------------------------------------------------------------------------

class FromEspn(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads((FIX / "espn_league.json").read_text())

    def _convert(self):
        js = (
            f"const f={json.dumps(self.fixture)};"
            "process.stdout.write(JSON.stringify(DL.fromEspn(f)))"
        )
        return _run(js)

    def test_platform(self):
        r = self._convert()
        self.assertEqual(r["platform"], "espn")

    def test_league_id(self):
        r = self._convert()
        self.assertEqual(r["leagueId"], str(self.fixture["id"]))

    def test_name(self):
        r = self._convert()
        self.assertEqual(r["name"], self.fixture["settings"]["name"])

    def test_teams_count(self):
        r = self._convert()
        self.assertEqual(len(r["teams"]), 10)

    def test_team_names(self):
        r = self._convert()
        self.assertEqual(r["teams"][0]["name"], "Team One")
        self.assertEqual(r["teams"][1]["name"], "Team Two")

    def test_budget(self):
        r = self._convert()
        self.assertEqual(r["budget"], 200)

    def test_min_bid(self):
        r = self._convert()
        self.assertEqual(r["minBid"], 1)

    def test_slots_qb(self):
        r = self._convert()
        self.assertEqual(r["slots"]["QB"], 1)

    def test_slots_rb(self):
        r = self._convert()
        self.assertEqual(r["slots"]["RB"], 2)

    def test_slots_wr(self):
        r = self._convert()
        self.assertEqual(r["slots"]["WR"], 2)

    def test_slots_te(self):
        r = self._convert()
        self.assertEqual(r["slots"]["TE"], 1)

    def test_slots_flex(self):
        r = self._convert()
        self.assertEqual(r["slots"]["FLEX"], 1)

    def test_slots_k(self):
        r = self._convert()
        self.assertEqual(r["slots"]["K"], 1)

    def test_slots_dst(self):
        r = self._convert()
        self.assertEqual(r["slots"]["DST"], 1)

    def test_slots_bn(self):
        r = self._convert()
        self.assertEqual(r["slots"]["BN"], 6)

    def test_scoring_pass_yds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["pass_yds"], 0.04)

    def test_scoring_pass_tds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["pass_tds"], 4.0)

    def test_scoring_ints(self):
        # statId=20, isReversal=true, points=2.0 -> -2
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["ints"], -2.0)

    def test_scoring_rush_yds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rush_yds"], 0.1)

    def test_scoring_rush_tds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rush_tds"], 6.0)

    def test_scoring_rec(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rec"], 0.5)

    def test_scoring_rec_yds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rec_yds"], 0.1)

    def test_scoring_rec_tds(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["rec_tds"], 6.0)

    def test_scoring_fum_lost(self):
        r = self._convert()
        self.assertAlmostEqual(r["scoring"]["fum_lost"], -2.0)

    # The stat and slot IDs must agree with the live ESPN reader (app/next/espn-import.js).
    # The reconstructed fixture above cannot catch a swapped ID on its own: it was written
    # with the same swap once (Opus review, 2026-11-30). The live reader's fixture can.
    def _convert_obj(self, obj):
        return _run(f"process.stdout.write(JSON.stringify(DL.fromEspn({json.dumps(obj)})))")

    def test_stat_ids_match_live_reader_fixture(self):
        live = json.loads((ROOT / "tests" / "fixtures" / "espn" / "settings.json").read_text())
        items = {i["statId"]: i["points"] for i in live["settings"]["scoringSettings"]["scoringItems"]}
        r = self._convert_obj(live)
        self.assertAlmostEqual(r["scoring"]["rec"], items[53])       # 53 is a reception
        self.assertAlmostEqual(r["scoring"]["rec_yds"], items[42])   # 42 is a receiving yard
        self.assertEqual(r["slots"]["WR"], 3)
        self.assertEqual(r["slots"]["FLEX"], 1)
        self.assertEqual(r["slots"]["BN"], 5)

    def test_ppr_reception_is_statid_53(self):
        f = {"settings": {"scoringSettings": {"scoringItems": [
            {"statId": 53, "isReversal": False, "points": 1.0},
            {"statId": 42, "isReversal": False, "points": 0.1}]}}}
        r = self._convert_obj(f)
        self.assertAlmostEqual(r["scoring"]["rec"], 1.0)
        self.assertAlmostEqual(r["scoring"]["rec_yds"], 0.1)
        self.assertEqual(r["scoringLabel"], "PPR")

    def test_flex_slot_ids(self):
        # 3 RB/WR, 5 WR/TE and 23 RB/WR/TE each have their own slot; 24 (IDP) and 25 (Rookie) are not counted.
        f = {"settings": {"rosterSettings": {"lineupSlotCounts":
             {"0": 1, "2": 2, "3": 1, "4": 2, "5": 1, "6": 1, "21": 1, "23": 1, "24": 2, "25": 1}}}}
        r = self._convert_obj(f)
        self.assertEqual([r["slots"].get(k) for k in ("FLEX", "RBWR", "WRTE", "IR")], [1, 1, 1, 1])
        self.assertEqual(r["slots"]["RB"], 2)
        self.assertEqual(r["slots"]["WR"], 2)

    def test_scoring_label_half_ppr(self):
        r = self._convert()
        self.assertEqual(r["scoringLabel"], "Half PPR")

    def test_budget_on_teams(self):
        r = self._convert()
        for t in r["teams"]:
            self.assertEqual(t["budget"], 200)


# ---------------------------------------------------------------------------
# load() with injected fetch
# ---------------------------------------------------------------------------

class Load(unittest.TestCase):

    def _load(self, ref: dict, fetch_js: str) -> dict:
        """Run load() with an injected fetch and return the result."""
        ref_json = json.dumps(ref)
        js = (
            f"const ref={ref_json};"
            f"const f={fetch_js};"
            "DL.load(ref,{fetch:f}).then(function(r){"
            "process.stdout.write(JSON.stringify(r));process.exit(0);"
            "}).catch(function(e){"
            "process.stdout.write(JSON.stringify({ok:false,err:String(e)}));"
            "process.exit(0);});"
        )
        return _run(js)

    def test_yahoo_returns_paste(self):
        r = self._load({"platform": "yahoo", "id": "12345"}, "null")
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "paste")
        self.assertIn("settingsUrl", r)

    def test_sleeper_ok(self):
        """Injected fetch returning 200 with league+users+drafts data."""
        league = json.loads((FIX / "sleeper_league.json").read_text())
        users  = json.loads((FIX / "sleeper_users.json").read_text())
        drafts = json.loads((FIX / "sleeper_drafts.json").read_text())
        fetch_js = (
            "(function(){"
            + "var lg=" + json.dumps(league) + ";"
            + "var us=" + json.dumps(users) + ";"
            + "var dr=" + json.dumps(drafts) + ";"
            + "return function(url){"
            + "var body=url.indexOf('/users')>=0?us:url.indexOf('/drafts')>=0?dr:lg;"
            + "return Promise.resolve({ok:true,status:200,json:function(){return Promise.resolve(body)}});"
            + "}})()"
        )
        r = self._load({"platform": "sleeper", "id": str(league["league_id"])}, fetch_js)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["league"]["platform"], "sleeper")
        self.assertEqual(r["league"]["scoring"]["rec"], 1.0)

    def test_sleeper_404_returns_notfound(self):
        fetch_js = (
            "function(url){return Promise.resolve({ok:false,status:404,json:function(){return Promise.resolve(null)}})}"
        )
        r = self._load({"platform": "sleeper", "id": "799999999999999999"}, fetch_js)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "notfound")
        self.assertIn("settingsUrl", r)

    def test_sleeper_network_error(self):
        fetch_js = "function(url){return Promise.reject(new Error('connection refused'))}"
        r = self._load({"platform": "sleeper", "id": "799999999999999999"}, fetch_js)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "network")

    def test_espn_ok(self):
        """Injected fetch returning the ESPN fixture."""
        espn_fix = json.loads((FIX / "espn_league.json").read_text())
        fetch_js = (
            "(function(){"
            + "var body=" + json.dumps(espn_fix) + ";"
            + "return function(url){"
            + "return Promise.resolve({ok:true,status:200,json:function(){return Promise.resolve(body)}});"
            + "}})()"
        )
        r = self._load({"platform": "espn", "id": "336358"}, fetch_js)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["league"]["platform"], "espn")
        self.assertEqual(r["league"]["budget"], 200)

    def test_espn_401_returns_private(self):
        fetch_js = (
            "function(url){return Promise.resolve({ok:false,status:401,json:function(){return Promise.resolve({})}})}"
        )
        r = self._load({"platform": "espn", "id": "336358"}, fetch_js)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "private")
        self.assertIn("settingsUrl", r)

    def test_espn_403_returns_private(self):
        fetch_js = (
            "function(url){return Promise.resolve({ok:false,status:403,json:function(){return Promise.resolve({})}})}"
        )
        r = self._load({"platform": "espn", "id": "336358"}, fetch_js)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "private")

    def test_espn_404_returns_notfound(self):
        fetch_js = (
            "function(url){return Promise.resolve({ok:false,status:404,json:function(){return Promise.resolve({})}})}"
        )
        r = self._load({"platform": "espn", "id": "999"}, fetch_js)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "notfound")

    def _espn_in_january(self, ref: dict, status_by_season: dict) -> dict:
        """load() with the clock in January 2027; ESPN answers by season (404 if unlisted)."""
        espn_fix = json.loads((FIX / "espn_league.json").read_text())
        return _run(
            "Date.prototype.getFullYear=function(){return 2027};"
            f"const body={json.dumps(espn_fix)},by={json.dumps(status_by_season)},asked=[];"
            "const f=function(url){const y=url.split('/seasons/')[1].slice(0,4);asked.push(y);"
            "return Promise.resolve({status:by[y]||404,json:function(){return Promise.resolve(body)}})};"
            f"DL.load({json.dumps(ref)},{{fetch:f}}).then(function(r){{"
            "process.stdout.write(JSON.stringify({asked:asked,r:r}))});"
        )

    def test_espn_uses_the_season_in_the_link(self):
        ref = _run("process.stdout.write(JSON.stringify(DL.parseRef("
                   "'https://fantasy.espn.com/football/league?leagueId=12345&seasonId=2026')))")
        out = self._espn_in_january(ref, {"2026": 200, "2027": 200})
        self.assertEqual(out["asked"], ["2026"])
        self.assertTrue(out["r"]["ok"], out)
        self.assertEqual(out["r"]["season"], "2026")

    def test_espn_link_season_not_found_does_not_try_another(self):
        out = self._espn_in_january({"platform": "espn", "id": "12345", "season": "2025"}, {"2026": 200, "2027": 200})
        self.assertEqual(out["asked"], ["2025"])
        self.assertEqual(out["r"]["code"], "notfound")

    def test_espn_without_a_season_falls_back_a_year_in_january(self):
        out = self._espn_in_january({"platform": "espn", "id": "12345"}, {"2026": 200})
        self.assertEqual(out["asked"], ["2027", "2026"])
        self.assertTrue(out["r"]["ok"], out)
        self.assertEqual(out["r"]["season"], "2026")

    def test_espn_without_a_season_takes_the_renewed_league(self):
        out = self._espn_in_january({"platform": "espn", "id": "12345"}, {"2026": 200, "2027": 200})
        self.assertEqual(out["asked"], ["2027"])
        self.assertEqual(out["r"]["season"], "2027")

    def test_espn_missing_in_both_seasons(self):
        out = self._espn_in_january({"platform": "espn", "id": "12345"}, {})
        self.assertEqual(out["asked"], ["2027", "2026"])
        self.assertEqual(out["r"]["code"], "notfound")
        self.assertIn("2027 or 2026", out["r"]["message"])

    def test_espn_private_last_season_links_that_season(self):
        out = self._espn_in_january({"platform": "espn", "id": "12345"}, {"2026": 401})
        self.assertEqual(out["r"]["code"], "private")
        self.assertIn("seasonId=2026", out["r"]["settingsUrl"])

    def test_espn_private_or_down_this_season_does_not_fall_back(self):
        for status, code in ((401, "private"), (500, "network")):
            out = self._espn_in_january({"platform": "espn", "id": "12345"}, {"2027": status, "2026": 200})
            self.assertEqual(out["asked"], ["2027"])
            self.assertEqual(out["r"]["code"], code)

    def test_no_credentials_sent_to_sleeper(self):
        """The injected fetch must receive no authorization/cookie headers."""
        js = (
            "var ref={platform:'sleeper',id:'799999999999999999'};"
            "var headers=null;"
            "var f=function(url,opts){"
            "headers=opts&&opts.headers?opts.headers:null;"
            "return Promise.reject(new Error('captured'));};"
            "DL.load(ref,{fetch:f}).then(function(){"
            "process.stdout.write(JSON.stringify({headers:headers}));process.exit(0);"
            "}).catch(function(){"
            "process.stdout.write(JSON.stringify({headers:headers}));process.exit(0);"
            "});"
        )
        r = _run(js)
        # headers must be null (no opts passed) or not contain auth/cookie
        h = r.get("headers")
        self.assertIsNone(h, "fetch should not be called with custom headers; got: " + str(h))

    def test_no_credentials_sent_to_espn(self):
        js = (
            "var ref={platform:'espn',id:'336358'};"
            "var headers=null;"
            "var f=function(url,opts){"
            "headers=opts&&opts.headers?opts.headers:null;"
            "return Promise.reject(new Error('captured'));};"
            "DL.load(ref,{fetch:f}).then(function(){"
            "process.stdout.write(JSON.stringify({headers:headers}));process.exit(0);"
            "}).catch(function(){"
            "process.stdout.write(JSON.stringify({headers:headers}));process.exit(0);"
            "});"
        )
        r = _run(js)
        h = r.get("headers")
        self.assertIsNone(h, "fetch should not be called with custom headers; got: " + str(h))


# ---------------------------------------------------------------------------
# parsePaste
# ---------------------------------------------------------------------------

class ParsePasteEspn(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = (FIX / "espn_settings_paste-reconstructed.txt").read_text()

    def _parse(self, text=None):
        t = text if text is not None else self.text
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(t)})))"
        return _run(js)

    def test_platform(self):
        r = self._parse()
        self.assertEqual(r["platform"], "espn")

    def test_ok(self):
        r = self._parse()
        self.assertTrue(r["ok"], r)

    def test_budget(self):
        r = self._parse()
        self.assertEqual(r["league"]["budget"], 200)

    def test_slot_qb(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["QB"], 1)

    def test_slot_rb(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["RB"], 2)

    def test_slot_wr(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["WR"], 2)

    def test_slot_te(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["TE"], 1)

    def test_slot_flex(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["FLEX"], 1)

    def test_slot_k(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["K"], 1)

    def test_slot_dst(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["DST"], 1)

    def test_slot_bn(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["BN"], 6)

    def test_scoring_pass_yds(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["pass_yds"], 0.04)

    def test_scoring_pass_tds(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["pass_tds"], 4.0)

    def test_scoring_ints(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["ints"], -2.0)

    def test_scoring_rec(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["rec"], 0.5)

    def test_scoring_fum_lost(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["fum_lost"], -2.0)

    def test_scoring_label_half_ppr(self):
        r = self._parse()
        self.assertEqual(r["league"]["scoringLabel"], "Half PPR")


class ParsePasteYahoo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = (FIX / "yahoo_settings_paste-reconstructed.txt").read_text()

    def _parse(self, text=None):
        t = text if text is not None else self.text
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(t)})))"
        return _run(js)

    def test_platform(self):
        r = self._parse()
        self.assertEqual(r["platform"], "yahoo")

    def test_ok(self):
        r = self._parse()
        self.assertTrue(r["ok"], r)

    def test_budget(self):
        r = self._parse()
        self.assertEqual(r["league"]["budget"], 200)

    def test_slot_qb(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["QB"], 1)

    def test_slot_rb(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["RB"], 2)

    def test_slot_wr(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["WR"], 2)

    def test_slot_te(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["TE"], 1)

    def test_slot_flex(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["FLEX"], 1)

    def test_slot_dst(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["DST"], 1)

    def test_slot_bn(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["BN"], 6)

    def test_scoring_rec(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["rec"], 0.5)

    def test_scoring_ints_yahoo_default(self):
        # Yahoo default is -1 for ints
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["ints"], -1.0)

    def test_scoring_fum_lost(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["fum_lost"], -2.0)

    def test_scoring_label(self):
        r = self._parse()
        self.assertEqual(r["league"]["scoringLabel"], "Half PPR")


class ParsePasteSleeper(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = (FIX / "sleeper_settings_paste-reconstructed.txt").read_text()

    def _parse(self, text=None):
        t = text if text is not None else self.text
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(t)})))"
        return _run(js)

    def test_platform(self):
        r = self._parse()
        self.assertEqual(r["platform"], "sleeper")

    def test_ok(self):
        r = self._parse()
        self.assertTrue(r["ok"], r)

    def test_budget(self):
        r = self._parse()
        self.assertEqual(r["league"]["budget"], 200)

    def test_slot_qb(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["QB"], 2)

    def test_slot_flex(self):
        r = self._parse()
        self.assertEqual(r["league"]["slots"]["FLEX"], 3)

    def test_scoring_rec(self):
        r = self._parse()
        self.assertAlmostEqual(r["league"]["scoring"]["rec"], 1.0)

    def test_scoring_label_ppr(self):
        r = self._parse()
        self.assertEqual(r["league"]["scoringLabel"], "PPR")


class ParsePasteFailClosed(unittest.TestCase):

    def _parse(self, text):
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))"
        return _run(js)

    def test_garbage_text_ok_false(self):
        r = self._parse("zxqwerty garbage text nothing here 12345")
        self.assertFalse(r["ok"])

    def test_empty_text_ok_false(self):
        r = self._parse("")
        self.assertFalse(r["ok"])

    def test_missing_budget_in_missing(self):
        """ESPN paste without auction budget should put 'budget' in missing."""
        text = (
            "League Settings\n"
            "Fantasy Football\n"
            "Scoring Settings\n"
            "Passing Yards (PY)\t0.04 pts\n"
            "Interceptions Thrown (INT)\t-2 pts\n"
            "Quarterback (QB)\t1\n"
            "Bench\t6\n"
        )
        r = self._parse(text)
        self.assertIn("budget", r["missing"])
        # Budget defaults to 200 when missing
        self.assertEqual(r["league"]["budget"], 200)

    def test_found_and_missing_disjoint(self):
        """found and missing should not overlap for the same field."""
        text = (FIX / "espn_settings_paste-reconstructed.txt").read_text()
        r = self._parse(text)
        for f in r["found"]:
            self.assertNotIn(f, r["missing"], f"'{f}' in both found and missing")


# ---------------------------------------------------------------------------
# rosters-page paste: the live site's reader (reused, not re-written)
# ---------------------------------------------------------------------------

ROSTERS_JS = """
const fs=require('fs');
const rows=JSON.parse(fs.readFileSync('app/next/players-table-1.json','utf8')).map(r=>{const f=r.split('|');return {player_key:f[3],name:f[0],pos:f[1],team:f[2]}});
const out={};
for (const f of %s) out[f]=DL.parsePaste(fs.readFileSync('tests/fixtures/'+f+'.txt','utf8'),{rows});
out.noRows=DL.parsePaste(fs.readFileSync('tests/fixtures/league_paste/yahoo-league-rosters.txt','utf8'));
process.stdout.write(JSON.stringify(out));
"""
ROSTER_PAGES = ["league_paste/yahoo-league-rosters", "league_paste/espn-league-rosters", "league_paste/sleeper-league-rosters",
                "paste_defaults/espn-10team", "paste_defaults/sleeper-14team", "paste_defaults/yahoo-12team-superflex"]


class RostersPagePaste(unittest.TestCase):
    """A league rosters page pasted instead of a settings page (page shapes of tests/fixtures/league_paste and
    paste_defaults, the live site's own fixtures): team names and roster slots come from the live reader
    (app/next/league-paste.js); scoring and budget are not on the page and are listed as missing."""

    @classmethod
    def setUpClass(cls):
        cls.out = _run(ROSTERS_JS % json.dumps(ROSTER_PAGES))

    def test_team_names_and_platform(self):
        for f, platform in (("league_paste/yahoo-league-rosters", "yahoo"), ("league_paste/espn-league-rosters", "espn"),
                            ("league_paste/sleeper-league-rosters", "sleeper")):
            r = self.out[f]
            self.assertTrue(r["ok"], f)
            self.assertEqual(r["source"], "rosters")
            self.assertEqual(r["platform"], platform)
            self.assertEqual([t["name"] for t in r["league"]["teams"]][:2], ["Team Alpha", "Team Beta"])
            self.assertEqual(len(r["league"]["teams"]), 5)

    def test_league_sizes_and_slots(self):
        want = {"paste_defaults/espn-10team": (10, {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 6}),
                "paste_defaults/sleeper-14team": (14, {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 5}),
                "paste_defaults/yahoo-12team-superflex": (12, {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "SUPERFLEX": 1, "K": 1, "DST": 1, "BN": 6})}
        for f, (teams, slots) in want.items():
            r = self.out[f]
            self.assertEqual(len(r["league"]["teams"]), teams, f)
            self.assertEqual(r["league"]["slots"], slots, f)

    def test_scoring_and_budget_are_missing_not_guessed(self):
        for f in ROSTER_PAGES:
            r = self.out[f]
            self.assertIn("budget", r["missing"], f)
            self.assertIn("scoring", r["missing"], f)
            self.assertEqual(r["league"]["budget"], 200)
            self.assertEqual(r["league"]["scoring"]["rec"], 0)
        # a slot the teams disagree on is listed, and keeps the default
        self.assertIn("slots.DST", self.out["league_paste/sleeper-league-rosters"]["missing"])

    def test_no_player_rows_means_not_read(self):
        self.assertFalse(self.out["noRows"]["ok"])


# ---------------------------------------------------------------------------
# real settings pages (Jeremy's own select-all pastes, 2026-11-28)
# ---------------------------------------------------------------------------

class RealSettingsPages(unittest.TestCase):
    """yahoo_settings_paste-real.txt and espn_settings_paste-real.txt are the text of the real pages, as pasted by
    Jeremy on 2026-11-28 (ESPN member names replaced with "Member N"; nothing else changed). Both were unreadable
    before this test: the Yahoo page was taken for ESPN's, and neither layout matched the reconstructions."""

    @classmethod
    def setUpClass(cls):
        cls.out = _run("""
const fs=require('fs');const out={};
for (const f of ['yahoo','espn']) out[f]=DL.parsePaste(fs.readFileSync('tests/fixtures/draft_league/'+f+'_settings_paste-real.txt','utf8'));
process.stdout.write(JSON.stringify(out));""")

    def test_yahoo_uso_league(self):
        r = self.out["yahoo"]
        lg = r["league"]
        self.assertTrue(r["ok"])
        self.assertEqual(r["platform"], "yahoo")
        self.assertEqual((lg["name"], lg["leagueId"], len(lg["teams"]), lg["budget"]), ("USO Season XVIII", "848938", 12, 200))
        # the same league as tools/draft_leagues/uso-season-xviii-2026.json
        uso = json.loads((ROOT / "tools" / "draft_leagues" / "uso-season-xviii-2026.json").read_text())
        self.assertEqual({k: v for k, v in lg["slots"].items() if v}, uso["slots"])
        self.assertEqual(lg["scoring"], {"pass_yds": 0.04, "pass_tds": 4, "ints": -1, "rush_yds": 0.1, "rush_tds": 6,
                                         "rec": 0.5, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2, "two_pt": 2})
        self.assertEqual(lg["scoringLabel"], "Half PPR")
        self.assertEqual(r["missing"], [])
        # offense rows with no field here are listed, not applied; kicker and defense rows are not player scoring
        self.assertEqual(r["unread"], ["Return Touchdowns 6", "Offensive Fumble Return TD 6"])

    def test_espn_keeper_league(self):
        r = self.out["espn"]
        lg = r["league"]
        self.assertTrue(r["ok"])
        self.assertEqual(r["platform"], "espn")
        self.assertEqual((lg["name"], len(lg["teams"]), lg["budget"]), ("Ross 2015 Skeeper League", 12, 200))
        self.assertEqual(lg["slots"], {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "K": 1, "DST": 1, "BN": 5, "IR": 1})
        # no reception line on the page = no points per reception; the defense's "Each Interception 2" is not the passer's
        self.assertEqual(lg["scoring"], {"pass_yds": 0.04, "pass_tds": 4, "ints": -2, "rush_yds": 0.1, "rush_tds": 6,
                                         "rec": 0, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2, "two_pt": 2})
        self.assertEqual(lg["scoringLabel"], "Standard")
        self.assertEqual(r["missing"], [])
        names = [t["name"] for t in lg["teams"]]
        self.assertEqual(names[0], "Cig Pope")
        self.assertNotIn("Dalton Memorial Division", names)   # a division heading, not a team
        self.assertEqual(names[r["me"]], "Luther Burstyn")    # the one team not listed under Opposing Teams
        self.assertEqual([n for n in lg["notes"] if n.startswith("Keepers")], ["Keepers: up to 10 per team (2026); add them on the Keepers card"])
        self.assertFalse(any("2pt" in u for u in r["unread"]), r["unread"])  # all three kinds score 2: the 2-point field has them
        self.assertFalse(any("Sack" in u or "points allowed" in u for u in r["unread"]))

    def test_espn_page_from_a_narrow_window(self):
        """ESPN hides the scoring headings in a narrow window (seen on the real page, 2027-01-01). Every row reads the same."""
        r = _run("""
const fs=require('fs');const wide=fs.readFileSync('tests/fixtures/draft_league/espn_settings_paste-real.txt','utf8');
const H=/^(Passing|Rushing|Receiving|Kicking|Team Defense \\/ Special Teams|Miscellaneous)\\s*$/;
const lines=wide.split('\\n'),narrow=lines.filter(l=>!H.test(l));
const noDefense=narrow.filter(l=>!/\\((SK|INT|FR|SF|BLKK|BLKKRTD|INTTD|FRTD|PA\\d+|YA\\d+)\\)/.test(l)||/Thrown/.test(l));
process.stdout.write(JSON.stringify({dropped:lines.length-narrow.length,wide:DL.parsePaste(wide),narrow:DL.parsePaste(narrow.join('\\n')),noDefense:DL.parsePaste(noDefense.join('\\n'))}));""")
        self.assertEqual(r["dropped"], 6)
        self.assertEqual(r["narrow"], r["wide"])
        self.assertEqual(r["narrow"]["league"]["scoring"]["ints"], -2)   # not the defense's "Each Interception 2"
        self.assertEqual(r["noDefense"]["league"]["scoring"], r["wide"]["league"]["scoring"])


class ScoringLabelThresholds(unittest.TestCase):
    """draft-league.js scoring label thresholds must match draft-core.js: PPR>=0.75, Half>=0.25."""

    def _label_from_sleeper(self, rec_val: float) -> str:
        import json as _json
        lg = {
            "league_id": "1", "name": "Test", "total_rosters": 2,
            "settings": {"num_teams": 2, "draft_id": "d1"},
            "roster_positions": ["QB", "BN"],
            "scoring_settings": {"pass_yds": 0.04, "pass_tds": 4, "ints": -2, "rush_yds": 0.1,
                                 "rush_tds": 6, "rec": rec_val, "rec_yds": 0.1, "rec_tds": 6, "fum_lost": -2}
        }
        users = [{"user_id": "u1", "display_name": "A"}, {"user_id": "u2", "display_name": "B"}]
        js = (
            f"const lg={_json.dumps(lg)};"
            f"const us={_json.dumps(users)};"
            "process.stdout.write(JSON.stringify(DL.fromSleeper(lg,us,[])))"
        )
        return _run(js)["scoringLabel"]

    def test_ppr_at_exactly_0_75(self):
        self.assertEqual(self._label_from_sleeper(0.75), "PPR")

    def test_half_ppr_just_below_ppr_threshold(self):
        self.assertEqual(self._label_from_sleeper(0.3), "Half PPR")

    def test_half_ppr_at_exactly_0_25(self):
        self.assertEqual(self._label_from_sleeper(0.25), "Half PPR")

    def test_standard_just_below_half_threshold(self):
        self.assertEqual(self._label_from_sleeper(0.0), "Standard")


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# Review fixes on #1569 (JEG-1672, Opus review 2026-12-02)
# ---------------------------------------------------------------------------

class SleeperTeamsFromRosters(unittest.TestCase):
    """The team count is total_rosters, not /users: a 12-team league with 8 members joined, one of them a
    co-owner, is 12 teams, named from each roster's owner."""

    @classmethod
    def setUpClass(cls):
        lg = dict(json.loads((FIX / "sleeper_league.json").read_text()), total_rosters=12)
        lg["settings"] = dict(lg.get("settings") or {}, num_teams=12)
        users = [{"user_id": str(i), "display_name": f"member{i}", "metadata": {}} for i in range(1, 9)]
        users[0]["metadata"] = {"team_name": "Tiny Hands"}
        users.append({"user_id": "99", "display_name": "coowner", "metadata": {}})  # a co-owner of roster 2
        rosters = [{"roster_id": r, "owner_id": str(r) if r <= 8 else None, "co_owners": ["99"] if r == 2 else None}
                   for r in range(12, 0, -1)]  # out of order on purpose
        cls.out = _run(
            f"const lg={json.dumps(lg)};const us={json.dumps(users)};const ro={json.dumps(rosters)};"
            "process.stdout.write(JSON.stringify({withRosters: DL.fromSleeper(lg,us,[],ro),"
            " noRosters: DL.fromSleeper(lg,us,[])}))")

    def test_count_is_total_rosters(self):
        self.assertEqual(len(self.out["withRosters"]["teams"]), 12)
        self.assertEqual(len(self.out["noRosters"]["teams"]), 12)

    def test_names_from_roster_owners(self):
        names = [t["name"] for t in self.out["withRosters"]["teams"]]
        self.assertEqual(names[0], "Tiny Hands")
        self.assertEqual(names[1:8], [f"member{i}" for i in range(2, 9)])
        self.assertEqual(names[8:], ["Team 9", "Team 10", "Team 11", "Team 12"])
        self.assertNotIn("coowner", names)

    def test_without_rosters_members_do_not_name_mismatched_teams(self):
        self.assertEqual([t["name"] for t in self.out["noRosters"]["teams"]], [f"Team {i}" for i in range(1, 13)])


class DraftOrderImport(unittest.TestCase):
    """JEG-1959: the snake order is used only when it covers every team; otherwise the note says why."""

    ROSTERS = [{"roster_id": 3, "owner_id": "u3"}, {"roster_id": 1, "owner_id": "u1", "co_owners": ["c1"]}, {"roster_id": 2, "owner_id": None}]

    def sleeper(self, draft, rosters=None):
        lg = {"league_id": "1", "total_rosters": 3, "roster_positions": ["QB"], "scoring_settings": {}}
        return _run(f"process.stdout.write(JSON.stringify(DL.fromSleeper({json.dumps(lg)},[],{json.dumps([draft] if draft else [])},"
                    f"{json.dumps(self.ROSTERS if rosters is None else rosters)}).draft))")

    def test_sleeper_order_by_user_and_roster(self):
        # teams are in roster order (1, 2, 3); roster 2 has no owner, so only slot_to_roster_id places it
        full = self.sleeper({"type": "snake", "settings": {"reversal_round": 3}, "draft_order": {"u3": 1, "u1": 2}, "slot_to_roster_id": {"1": 3, "2": 1, "3": 2}})
        self.assertEqual(full, {"type": "snake", "order": [2, 0, 1], "reversal": True, "note": ""})
        co = self.sleeper({"type": "snake", "settings": {}, "draft_order": {"c1": 1, "u3": 2, "u2": 3}},
                          [{"roster_id": 1, "owner_id": "u1", "co_owners": ["c1"]}, {"roster_id": 2, "owner_id": "u2"}, {"roster_id": 3, "owner_id": "u3"}])
        self.assertEqual((co["order"], co["reversal"]), ([0, 2, 1], False))

    def test_sleeper_without_a_usable_order(self):
        for draft, note in (({"type": "snake", "settings": {}, "draft_order": None}, "not set on Sleeper yet"),
                            ({"type": "snake", "settings": {}, "draft_order": {"u3": 1, "u1": 2}}, "does not cover every team"),
                            ({"type": "snake", "settings": {}, "draft_order": {"u3": 1, "u1": 1}, "slot_to_roster_id": {"2": 1, "3": 1}}, "does not cover every team"),
                            ({"type": "linear", "settings": {}, "draft_order": {"u3": 1}}, "linear draft"),
                            ({"type": "auction", "settings": {"budget": 200}}, ""), (None, "")):
            with self.subTest(note=note):
                got = self.sleeper(draft)
                self.assertIsNone(got["order"])
                self.assertIn(note, got["note"])
        odd = self.sleeper({"type": "snake", "settings": {"reversal_round": 5}, "slot_to_roster_id": {"1": 1, "2": 2, "3": 3}})
        self.assertEqual((odd["order"], odd["reversal"]), ([0, 1, 2], False))
        self.assertIn("reverses round 5", odd["note"])

    def espn(self, draft):
        js = {"id": 9, "settings": {"draftSettings": draft}, "teams": [{"id": 4, "location": "A"}, {"id": 7, "location": "B"}, {"id": 1, "location": "C"}]}
        return _run(f"process.stdout.write(JSON.stringify(DL.fromEspn({json.dumps(js)}).draft))")

    def test_espn_order(self):
        self.assertEqual(self.espn({"type": "SNAKE", "orderType": "MANUAL", "pickOrder": [1, 4, 7]}), {"type": "snake", "order": [2, 0, 1], "reversal": False, "note": ""})
        # drawn when the draft starts: until then pickOrder is a placeholder
        drawn = self.espn({"type": "SNAKE", "orderType": "DRAFT_START", "pickOrder": [1, 4, 7]})
        self.assertIsNone(drawn["order"])
        self.assertIn("when the draft starts", drawn["note"])
        for bad in ([], [1, 4], [1, 4, 4], [1, 4, 99], None):
            got = self.espn({"type": "SNAKE", "orderType": "MANUAL", "pickOrder": bad})
            self.assertEqual((got["order"], got["note"]), (None, "The draft order is not set on ESPN yet."), bad)
        self.assertEqual(self.espn({"type": "AUCTION"}), {"type": "auction", "order": None, "reversal": False, "note": ""})


class UnappliedScoringIsListed(unittest.TestCase):
    """Bonuses are read and listed as not applied, never dropped without a word; TE premium is applied (JEG-1838)."""

    @classmethod
    def setUpClass(cls):
        lg = json.loads((FIX / "sleeper_league.json").read_text())
        lg = dict(lg, scoring_settings=dict(lg["scoring_settings"], bonus_rec_te=0.5, bonus_rush_yd_100=3, bonus_rush_yd_200=5,
                                            def_td=6, idp_tkl=1, rec_fd=0))
        espn = json.loads((FIX / "espn_league.json").read_text())
        items = espn["settings"]["scoringSettings"]["scoringItems"]
        for item in items:
            if item["statId"] == 53:
                item["pointsOverrides"] = {"6": 1.5}
        items.append({"statId": 17, "points": 2, "isReversal": False, "pointsOverrides": {}})   # an offense bonus
        items.append({"statId": 18, "points": 3, "isReversal": False, "pointsOverrides": {}})   # 400+ yards: no field for it
        items.append({"statId": 99, "points": 1, "isReversal": False, "pointsOverrides": {}})   # defense, not listed
        cls.out = _run(
            f"const lg={json.dumps(lg)};const es={json.dumps(espn)};"
            "process.stdout.write(JSON.stringify({sleeper: DL.fromSleeper(lg,[],[]), espn: DL.fromEspn(es)}))")

    def test_sleeper_te_premium_and_bonus_listed(self):
        notes = self.out["sleeper"]["notes"]
        self.assertFalse([n for n in notes if n.startswith("bonus_rec_te")], notes)
        self.assertEqual(self.out["sleeper"]["scoring"]["bonus_rec_te"], 0.5)
        self.assertEqual(self.out["sleeper"]["provenance"], {"scoring.bonus_rec_te": "imported", "scoring.rush_100": "imported"})
        self.assertEqual(self.out["sleeper"]["scoring"]["rush_100"], 3)
        self.assertIn("bonus_rush_yd_200 5 (read, not applied)", notes)
        self.assertFalse([n for n in notes if n.startswith(("def_", "idp_", "rec_fd"))], notes)
        self.assertEqual(self.out["sleeper"]["scoring"]["rec"], 1.0)  # the base rate is unchanged

    def test_espn_te_override_and_bonus_listed(self):
        notes = self.out["espn"]["notes"]
        self.assertFalse([n for n in notes if "for TE" in n], notes)
        self.assertEqual(self.out["espn"]["scoring"]["bonus_rec_te"], 1.0)  # TE rate 1.5 less base 0.5
        self.assertEqual(self.out["espn"]["provenance"], {"scoring.bonus_rec_te": "imported", "scoring.pass_300": "imported"})
        self.assertEqual(self.out["espn"]["scoring"]["pass_300"], 2)
        self.assertIn("ESPN stat 18 3 (read, not applied)", notes)
        self.assertFalse([n for n in notes if "stat 99" in n], notes)
        self.assertEqual(self.out["espn"]["scoring"]["rec"], 0.5)


class YahooPasteWithoutTeams(unittest.TestCase):
    """A Yahoo settings paste with no team count says the board assumed 12."""

    def test_missing_teams_is_reported(self):
        text = (FIX / "yahoo_settings_paste-real.txt").read_text()
        text = "\n".join(l for l in text.split("\n") if not l.lower().startswith("max teams"))
        r = _run(f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))")
        self.assertIn("teams (assumed 12)", r["missing"])
        full = _run("process.stdout.write(JSON.stringify(DL.parsePaste(require('fs').readFileSync("
                    "'tests/fixtures/draft_league/yahoo_settings_paste-real.txt','utf8'))))")
        self.assertNotIn("teams (assumed 12)", full["missing"])


class EspnOverrideOnlyWhenItDiffers(unittest.TestCase):
    """An ESPN position override equal to the base rate changes nothing and is not listed; 0 is listed."""

    def test_equal_override_skipped_zero_listed(self):
        espn = json.loads((FIX / "espn_league.json").read_text())
        for item in espn["settings"]["scoringSettings"]["scoringItems"]:
            if item["statId"] == 53:
                item["pointsOverrides"] = {"6": item["points"], "4": 0}
        notes = _run(f"const es={json.dumps(espn)};process.stdout.write(JSON.stringify(DL.fromEspn(es).notes))")
        self.assertEqual(notes, ["rec for WR 0 (read, not applied)"])


# ---------------------------------------------------------------------------
# JEG-1962: scoring-paste guard improvements
# ---------------------------------------------------------------------------

# Minimal Yahoo paste with the offense section and a 2-point label (value wrapped).
_YAHOO_OFFENSE_WRAP = (
    "League Name: TestLeague\nMax Teams: 10\nSalary Cap Draft Budget: $200\n"
    "Offense  League Value  Yahoo Default Value\n"
    "Receptions\n1\n"
    "{label}\n"
    "2\n"
)

# Minimal Sleeper paste with a 2-point label (value wrapped).
_SLEEPER_WRAP = (
    "League Name\nTestLeague\nLeague Size\n10 Teams\nDraft Type\nAuction (Linear)\n"
    "Auction Budget\n$200\n"
    "Scoring Settings\nPassing\nPassing Yards\t0.04\n"
    "{label}\n"
    "2\n"
)


class TwoPointGuardNonAsciiAndAbbrev(unittest.TestCase):
    """Non-ASCII hyphens and abbreviations 2PC/2XP in a 2-point label must go
    to unread in the Yahoo and Sleeper paste parsers (JEG-1962)."""

    def _parse(self, text):
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))"
        return _run(js)

    # --- Yahoo parser ---

    def test_yahoo_en_dash_in_2pt_label_goes_to_unread(self):
        # U+2013 EN DASH in "(2–Pt) Conversion"
        label = "2–Point Conversion"
        r = self._parse(_YAHOO_OFFENSE_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)

    def test_yahoo_2pc_label_goes_to_unread(self):
        label = "2PC Conversion"
        r = self._parse(_YAHOO_OFFENSE_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)

    def test_yahoo_2xp_label_goes_to_unread(self):
        label = "2XP Conversion"
        r = self._parse(_YAHOO_OFFENSE_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)

    # --- Sleeper parser ---

    def test_sleeper_en_dash_in_2pt_label_goes_to_unread(self):
        label = "2–Point Conversion"
        r = self._parse(_SLEEPER_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)

    def test_sleeper_2pc_label_goes_to_unread(self):
        label = "2PC Conversion"
        r = self._parse(_SLEEPER_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)

    def test_sleeper_2xp_label_goes_to_unread(self):
        label = "2XP Conversion"
        r = self._parse(_SLEEPER_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)

    # --- existing ASCII hyphen must still work ---

    def test_yahoo_ascii_hyphen_2pt_still_works(self):
        label = "2-Point Conversion"
        r = self._parse(_YAHOO_OFFENSE_WRAP.format(label=label))
        self.assertIn(label, r["unread"], r)


class EspnPasteValueFormatsAndGuard(unittest.TestCase):
    """ESPN paste parser must parse leading-dot values, 'points' suffix, and
    flag 2PC/2XP labels (JEG-1962)."""

    @classmethod
    def setUpClass(cls):
        cls.text = (FIX / "espn_settings_paste-reconstructed.txt").read_text()

    def _parse(self, text):
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))"
        return _run(js)

    def test_leading_dot_negative_value_parsed(self):
        # "-.5 pts" has no leading digit; the scoreM regex must handle it.
        text = self.text.replace("Receptions (REC)\t0.5 pts", "Receptions (REC)\t-.5 pts")
        r = self._parse(text)
        self.assertAlmostEqual(r["league"]["scoring"]["rec"], -0.5, places=4)

    def test_points_suffix_parsed(self):
        # "0.5 points" uses the full word; pts? does not match it.
        text = self.text.replace("Receptions (REC)\t0.5 pts", "Receptions (REC)\t0.5 points")
        r = self._parse(text)
        self.assertAlmostEqual(r["league"]["scoring"]["rec"], 0.5, places=4)

    def test_2pc_label_goes_to_notes_and_unread(self):
        # A "2PC" label must appear in both notes and unread, never silently dropped.
        line = "2PC Conversion\t2 pts"
        text = self.text.rstrip() + "\n" + line + "\n"
        r = self._parse(text)
        self.assertTrue(any("2PC" in u for u in r["unread"]), r["unread"])
        self.assertTrue(any("2PC" in n for n in r["league"]["notes"]), r["league"]["notes"])

    def test_espn_real_2pt_label_goes_to_notes_and_unread(self):
        # ESPN's real label "2pt Passing Conversion (2PC)" must land in notes+unread.
        # The (2PC) suffix is stripped before the old check ran, so it missed "2pt".
        line = "2pt Passing Conversion (2PC)\t2 pts"
        text = self.text.rstrip() + "\n" + line + "\n"
        r = self._parse(text)
        self.assertTrue(any("2pt" in u for u in r["unread"]), r["unread"])
        self.assertTrue(any("2pt" in n for n in r["league"]["notes"]), r["league"]["notes"])

    def test_espn_en_dash_2pt_label_is_read(self):
        # En dash (U+2013) in "2–Point" must be caught by the Unicode-safe predicate.
        line = "2–Point Conversion\t2 pts"
        text = self.text.rstrip() + "\n" + line + "\n"
        r = self._parse(text)
        self.assertEqual(r["league"]["scoring"]["two_pt"], 2)
        self.assertFalse(any("–" in u for u in r["unread"]), r["unread"])

    def test_espn_two_point_label_goes_to_notes_and_unread(self):
        # "Two-Point (2PC)" must be caught as a 2-point label.
        line = "Two-Point Conversion (2PC)\t2 pts"
        text = self.text.rstrip() + "\n" + line + "\n"
        r = self._parse(text)
        self.assertTrue(any("Two-Point" in u for u in r["unread"]), r["unread"])
        self.assertTrue(any("Two-Point" in n for n in r["league"]["notes"]), r["league"]["notes"])

    def test_espn_nbsp_in_2pt_label_goes_to_notes_and_unread(self):
        # "2 Point Conversion" (no-break space) must be caught as a 2-point
        # label.  U+00A0 is normalized to ASCII space by norm(), so
        # _is2PointConvLabel's word boundary check succeeds (JEG-2015 bug 1).
        line = "2 Point Conversion (2PC)\t2 pts"
        text = self.text.rstrip() + "\n" + line + "\n"
        r = self._parse(text)
        self.assertTrue(any("2" in u and "Point" in u for u in r["unread"]), r["unread"])
        self.assertTrue(any("2" in n and "Point" in n for n in r["league"]["notes"]), r["league"]["notes"])


# ---------------------------------------------------------------------------
# JEG-2015: wrapped value (label on one line, number on the next) in ESPN paste
# ---------------------------------------------------------------------------

_ESPN_WRAPPED_VALUE = (
    "League Name\tTest ESPN League\nTeams\t10\n"
    "Auction Budget\t$200\n"
    "Quarterback (QB)\t1\nRunning Back (RB)\t2\nWide Receiver (WR)\t2\n"
    "Tight End (TE)\t1\nFlex (W/R/T)\t1\nBench\t6\nKicker (K)\t1\n"
    "Defense/Special Teams (D/ST)\t1\n"
    "Passing Yards (PY)\n0.04 pts\n"
    "Passing Touchdowns (PTD)\t4 pts\n"
    "Interceptions Thrown (INT)\t-2 pts\n"
    "Rushing Yards (RY)\t0.1 pts\n"
    "Rushing Touchdowns (RTD)\t6 pts\n"
    "Receptions (REC)\t0.5 pts\n"
    "Receiving Yards (REY)\t0.1 pts\n"
    "Receiving Touchdowns (RETD)\t6 pts\n"
    "Fumbles Lost\t-2 pts\n"
)


class EspnWrappedValue(unittest.TestCase):
    """ESPN paste: label and value split across two lines must be paired
    correctly, not dropped (JEG-2015 bug 2)."""

    def _parse(self, text):
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))"
        return _run(js)

    def test_espn_wrapped_stat_value_is_applied(self):
        # "Passing Yards (PY)\n0.04 pts" — the value is on the next line.
        # It must be read and applied, not silently dropped.
        r = self._parse(_ESPN_WRAPPED_VALUE)
        scoring = r.get("league", {}).get("scoring", {})
        self.assertAlmostEqual(scoring.get("pass_yds"), 0.04, places=4, msg=scoring)
        prov = r.get("league", {}).get("provenance", {})
        self.assertEqual(prov.get("scoring.pass_yds"), "imported", prov)

    def test_espn_2pt_label_wrapped_bare_number_not_applied(self):
        # "2 Point Conversion\n2" — a 2PC label followed by a bare number.
        # The 2PC label must NOT consume the next line as a stat value.
        # The bare number should land in notes (not silently dropped).
        text = (
            "League Name\tTest ESPN League\nTeams\t10\nAuction Budget\t$200\n"
            "Quarterback (QB)\t1\nRunning Back (RB)\t2\nWide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\nFlex (W/R/T)\t1\nBench\t6\nKicker (K)\t1\n"
            "Defense/Special Teams (D/ST)\t1\n"
            "Passing Yards (PY)\t0.04 pts\n"
            "Passing Touchdowns (PTD)\t4 pts\n"
            "Interceptions Thrown (INT)\t-2 pts\n"
            "Rushing Yards (RY)\t0.1 pts\n"
            "Rushing Touchdowns (RTD)\t6 pts\n"
            "Receptions (REC)\t0.5 pts\n"
            "Receiving Yards (REY)\t0.1 pts\n"
            "Receiving Touchdowns (RETD)\t6 pts\n"
            "Fumbles Lost\t-2 pts\n"
            "2 Point Conversion (2PC)\n"
            "2\n"
        )
        r = self._parse(text)
        notes = r.get("league", {}).get("notes", [])
        # The 2PC label must be in notes.
        self.assertTrue(any("Point" in n for n in notes), notes)
        # The bare "2" that follows must also appear in notes (not silently dropped).
        self.assertTrue(any(n.strip() == "2" for n in notes), notes)


# ---------------------------------------------------------------------------
# JEG-1962 item 1: plural bonus and "Returned" labels must not apply scoring
# ---------------------------------------------------------------------------

_YAHOO_BONUS_WRAP = (
    "League Name: TestLeague\nMax Teams: 10\nSalary Cap Draft Budget: $200\n"
    "Offense  League Value  Yahoo Default Value\n"
    "Receptions\n1\n"
    "Rushing Yards Bonuses\n"
    "2\n"
)

_SLEEPER_RETURNED_WRAP = (
    "League Name\nTestLeague\nLeague Size\n10 Teams\nDraft Type\nAuction (Linear)\n"
    "Auction Budget\n$200\n"
    "Scoring Settings\nPassing\nPassing Yards\t0.04\n"
    "Returned For Touchdown\n"
    "6\n"
)


class BonusPluralAndReturnedGuard(unittest.TestCase):
    """'Rushing Yards Bonuses' and 'Returned ...' labels must NOT apply base
    stat scoring values when the value is wrapped on the next line (JEG-1962)."""

    def _parse(self, text):
        js = f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))"
        return _run(js)

    def test_yahoo_rushing_yards_bonuses_not_applied(self):
        # "Rushing Yards Bonuses\n2" must NOT apply rush_yds = 2 (the wrapped value).
        # The bonus label goes to unread; rush_yds stays at its default (not 2).
        r = self._parse(_YAHOO_BONUS_WRAP)
        self.assertTrue(any("Bonuses" in u for u in r["unread"]), r)
        scoring = r.get("league", {}).get("scoring", {})
        self.assertNotEqual(scoring.get("rush_yds"), 2, scoring)
        prov = r.get("league", {}).get("provenance", {})
        self.assertNotEqual(prov.get("scoring.rush_yds"), "imported", prov)

    def test_sleeper_returned_label_not_applied(self):
        # "Returned For Touchdown\n6" must NOT apply rush_tds from the wrapped value.
        # The returned label goes to unread; rush_tds stays at its default (not from this row).
        r = self._parse(_SLEEPER_RETURNED_WRAP)
        self.assertTrue(any("Returned" in u for u in r["unread"]), r)
        prov = r.get("league", {}).get("provenance", {})
        self.assertNotEqual(prov.get("scoring.rush_tds"), "imported", prov)
