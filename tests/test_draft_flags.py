"""Draft tool feature flags (JEG-1958): app/draft/draft-flags.js under Node.

Gates:
- parse: known names appear in `on`, isOn() returns true for them.
- unknown names: ignored, appear in `unknowns`, known names still set.
- defaults: empty or absent `beta` value gives an all-off flag set.
- encode/decode round trip: flags -> string -> flags -> same isOn results.
- empty/absent beta: no crash, no flags on.
- betaFromLink: extracts beta from ?beta=, &beta= in fragment, or null when absent.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


PRELUDE = """
const F = require('./app/draft/draft-flags.js');
const input = JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'));
"""


def run(body: str, payload=None):
    """Run a JS body with F (DraftFlags) and `input`; must return a JSON value."""
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
        fname = f.name
    js = PRELUDE + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run(
        [node, "-e", js, fname],
        capture_output=True, text=True, cwd=ROOT, timeout=30,
    )
    Path(fname).unlink(missing_ok=True)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


class Parse(unittest.TestCase):
    def test_known_names_are_on(self):
        # snake is in DEFAULT_ON so it is on even when not listed explicitly.
        result = run(r"""
            const flags = F.fromQuery('opponents,nominations');
            return { opponents: flags.isOn('opponents'),
                     nominations: flags.isOn('nominations'),
                     snake: flags.isOn('snake'),
                     news: flags.isOn('news'),
                     on: Array.from(flags.on).sort() };
        """)
        self.assertTrue(result["opponents"])
        self.assertTrue(result["nominations"])
        self.assertTrue(result["snake"])   # DEFAULT_ON
        self.assertTrue(result["news"])   # DEFAULT_ON
        self.assertEqual(result["on"], ["news", "nominations", "opponents", "snake"])

    def test_single_flag(self):
        # opponents is DEFAULT_ON, so it's on even when only snake is listed.
        result = run(r"""
            const flags = F.fromQuery('snake');
            return { snake: flags.isOn('snake'), opponents: flags.isOn('opponents'),
                     news: flags.isOn('news') };
        """)
        self.assertTrue(result["snake"])
        self.assertTrue(result["opponents"])   # DEFAULT_ON
        self.assertTrue(result["news"])   # DEFAULT_ON

    def test_all_known_flags(self):
        result = run(r"""
            const flags = F.fromQuery('opponents,nominations,snake,news');
            return ['opponents','nominations','snake','news'].map(n => flags.isOn(n));
        """)
        self.assertEqual(result, [True, True, True, True])


class UnknownNames(unittest.TestCase):
    def test_unknown_ignored_known_still_set(self):
        result = run(r"""
            const flags = F.fromQuery('opponents,bogus,nominations,INVALID');
            return { opponents: flags.isOn('opponents'),
                     nominations: flags.isOn('nominations'),
                     bogus: flags.isOn('bogus'),
                     unknowns: flags.unknowns.slice().sort() };
        """)
        self.assertTrue(result["opponents"])
        self.assertTrue(result["nominations"])
        self.assertFalse(result["bogus"])
        self.assertEqual(sorted(result["unknowns"]), ["INVALID", "bogus"])

    def test_all_unknown(self):
        # Unknown flags are ignored; DEFAULT_ON flags still apply.
        result = run(r"""
            const flags = F.fromQuery('alpha,beta_feature');
            return { on: Array.from(flags.on).sort(), unknowns: flags.unknowns.sort() };
        """)
        self.assertEqual(sorted(result["on"]), ["news", "nominations", "opponents", "snake"])
        self.assertEqual(sorted(result["unknowns"]), ["alpha", "beta_feature"])


class Defaults(unittest.TestCase):
    """JEG-1960, JEG-2342: opponents, nominations, snake and news are on by default.
    Empty / null / undefined beta => DEFAULT_ON flags are on.
    ?beta=none turns everything off (emergency kill-switch).
    """

    def test_empty_beta_gives_default_on_flags(self):
        result = run(r"""
            const flags = F.fromQuery('');
            return { opponents: flags.isOn('opponents'), nominations: flags.isOn('nominations'),
                     snake: flags.isOn('snake'), news: flags.isOn('news'), none: flags.none };
        """)
        self.assertTrue(result["opponents"])
        self.assertTrue(result["nominations"])
        self.assertTrue(result["snake"])
        self.assertTrue(result["news"])   # DEFAULT_ON
        self.assertFalse(result["none"])

    def test_null_beta_gives_default_on_flags(self):
        result = run(r"""
            const flags = F.fromQuery(null);
            return { opponents: flags.isOn('opponents'), nominations: flags.isOn('nominations'),
                     snake: flags.isOn('snake'), news: flags.isOn('news'), none: flags.none };
        """)
        self.assertTrue(result["opponents"])
        self.assertTrue(result["nominations"])
        self.assertTrue(result["snake"])
        self.assertTrue(result["news"])   # DEFAULT_ON
        self.assertFalse(result["none"])

    def test_undefined_beta_gives_default_on_flags(self):
        result = run(r"""
            const flags = F.fromQuery(undefined);
            return { opponents: flags.isOn('opponents'), nominations: flags.isOn('nominations'),
                     snake: flags.isOn('snake') };
        """)
        self.assertTrue(result["opponents"])
        self.assertTrue(result["nominations"])
        self.assertTrue(result["snake"])

    def test_default_on_list_has_four_features(self):
        result = run(r"""
            return { count: F.DEFAULT_ON.length, names: F.DEFAULT_ON.slice().sort() };
        """)
        self.assertEqual(result["count"], 4)
        self.assertEqual(sorted(result["names"]), ["news", "nominations", "opponents", "snake"])

    def test_beta_none_turns_all_off(self):
        result = run(r"""
            const flags = F.fromQuery('none');
            return { opponents: flags.isOn('opponents'), nominations: flags.isOn('nominations'),
                     snake: flags.isOn('snake'), news: flags.isOn('news'),
                     none: flags.none, size: flags.on.size };
        """)
        self.assertFalse(result["opponents"])
        self.assertFalse(result["nominations"])
        self.assertFalse(result["snake"])
        self.assertFalse(result["news"])
        self.assertTrue(result["none"])
        self.assertEqual(result["size"], 0)

    def test_beta_none_encode_returns_none(self):
        result = run(r"""
            const flags = F.fromQuery('none');
            return { encoded: F.encode(flags) };
        """)
        self.assertEqual(result["encoded"], "none")

    def test_beta_none_survives_round_trip(self):
        result = run(r"""
            const f1 = F.fromQuery('none');
            const str = F.encode(f1);
            const f2 = F.decode(str);
            return { encoded: str, none: f2.none, opponents: f2.isOn('opponents') };
        """)
        self.assertEqual(result["encoded"], "none")
        self.assertTrue(result["none"])
        self.assertFalse(result["opponents"])

    def test_beta_none_with_added_flag_is_not_none(self):
        """'none,snake' clears defaults then adds snake back; none is false."""
        result = run(r"""
            const flags = F.fromQuery('none,snake');
            return { snake: flags.isOn('snake'), opponents: flags.isOn('opponents'),
                     none: flags.none, encoded: F.encode(flags) };
        """)
        self.assertTrue(result["snake"])
        self.assertFalse(result["opponents"])
        self.assertFalse(result["none"])


class EncodeDecodeRoundTrip(unittest.TestCase):
    def test_round_trip_known_flags(self):
        # snake and opponents are DEFAULT_ON; encode returns '' (no non-default extras).
        # Decoding '' gives DEFAULT_ON back, so every default flag is on.
        result = run(r"""
            const flags = F.fromQuery('snake,opponents');
            const str = F.encode(flags);
            const flags2 = F.decode(str);
            return {
              str: str,
              opponents: flags2.isOn('opponents'),
              snake: flags2.isOn('snake'),
              nominations: flags2.isOn('nominations'),
              unknowns: flags2.unknowns
            };
        """)
        self.assertEqual(result["str"], "")   # all DEFAULT_ON, nothing non-default
        self.assertTrue(result["opponents"])
        self.assertTrue(result["snake"])
        self.assertTrue(result["nominations"])  # DEFAULT_ON
        self.assertEqual(result["unknowns"], [])

    def test_encode_default_on_flags_gives_empty_string(self):
        """Default-on flags (opponents, nominations, snake, news) are not written into save links."""
        result = run(r"""
            const flags = F.fromQuery('');
            return { str: F.encode(flags), on: Array.from(flags.on).sort() };
        """)
        self.assertEqual(result["str"], "")
        self.assertEqual(sorted(result["on"]), ["news", "nominations", "opponents", "snake"])

    def test_partly_off_flags_stay_off_after_a_save(self):
        for beta in ("none", "none,snake", "none,nominations,opponents", "none,news,snake", "none,nominations,opponents,snake"):
            with self.subTest(beta=beta):
                result = run("""
                    const before = F.fromQuery(%r), str = F.encode(before), after = F.decode(str);
                    return { str: str, before: Array.from(before.on).sort(), after: Array.from(after.on).sort() };
                """ % beta)
                self.assertEqual(result["str"], beta)
                self.assertEqual(result["after"], result["before"])

    def test_encode_null_flags_gives_empty_string(self):
        """null beta -> DEFAULT_ON flags on; encode returns '' (all defaults, nothing non-default)."""
        result = run(r"""
            const flags = F.fromQuery(null);
            return { str: F.encode(flags) };
        """)
        self.assertEqual(result["str"], "")

    def test_encode_news_gives_empty_string(self):
        """news is in DEFAULT_ON (JEG-2342), so an old ?beta=news link saves clean."""
        result = run(r"""
            const flags = F.fromQuery('news');
            return { str: F.encode(flags) };
        """)
        self.assertEqual(result["str"], "")

    def test_decode_empty_string(self):
        result = run(r"""
            const flags = F.decode('');
            return { opponents: flags.isOn('opponents'), nominations: flags.isOn('nominations'),
                     snake: flags.isOn('snake'), unknowns: flags.unknowns };
        """)
        # Empty string -> DEFAULT_ON flags are on
        self.assertTrue(result["opponents"])
        self.assertTrue(result["nominations"])
        self.assertTrue(result["snake"])
        self.assertEqual(result["unknowns"], [])

    def test_encode_all_known_gives_empty_string(self):
        """Every known flag is on by default, so naming them all adds nothing."""
        result = run(r"""
            const flags = F.fromQuery('news,opponents,nominations,snake');
            return { str: F.encode(flags) };
        """)
        self.assertEqual(result["str"], "")

    def test_full_round_trip_all_known(self):
        result = run(r"""
            const original = F.fromQuery('opponents,nominations,snake,news');
            const str = F.encode(original);
            const decoded = F.decode(str);
            const names = ['opponents','nominations','snake','news'];
            return {
              original: names.map(n => original.isOn(n)),
              decoded: names.map(n => decoded.isOn(n)),
              str: str
            };
        """)
        self.assertEqual(result["original"], result["decoded"])


class BetaFromLink(unittest.TestCase):
    """JEG-1958 W3: betaFromLink extracts the raw beta value from various link formats."""

    def test_query_param_full_url(self):
        result = run(r"""
            return F.betaFromLink('https://example.com/draft/?beta=nominations&foo=1');
        """)
        self.assertEqual(result, "nominations")

    def test_fragment_beta_after_token(self):
        result = run(r"""
            return F.betaFromLink('#s=SOMETOKEN+AB&beta=opponents');
        """)
        self.assertEqual(result, "opponents")

    def test_fragment_beta_multiple_flags(self):
        result = run(r"""
            return F.betaFromLink('#s=SOMETOKEN+AB&beta=nominations%2Copponents');
        """)
        self.assertEqual(result, "nominations,opponents")

    def test_absent_beta_returns_null(self):
        result = run(r"""
            return F.betaFromLink('#s=SOMETOKEN+AB');
        """)
        self.assertIsNone(result)

    def test_absent_beta_bare_hash_returns_null(self):
        result = run(r"""
            return F.betaFromLink('#s=SOMETOKEN+AB&other=val');
        """)
        self.assertIsNone(result)

    def test_query_wins_over_fragment(self):
        # ?beta= in query takes precedence over &beta= in fragment
        result = run(r"""
            return F.betaFromLink('https://example.com/?beta=snake#s=TOKEN+AB&beta=nominations');
        """)
        self.assertEqual(result, "snake")

    def test_unknown_flag_name_in_link(self):
        # betaFromLink returns the raw string; fromQuery filters unknowns.
        # DEFAULT_ON flags are still on even when the beta value is unknown.
        raw = run(r"""
            return F.betaFromLink('https://example.com/?beta=xyzzy');
        """)
        self.assertEqual(raw, "xyzzy")
        decoded = run(r"""
            var raw = F.betaFromLink('https://example.com/?beta=xyzzy');
            var flags = F.fromQuery(raw);
            return { on: Array.from(flags.on).sort(), unknowns: flags.unknowns };
        """)
        self.assertEqual(sorted(decoded["on"]), ["news", "nominations", "opponents", "snake"])
        self.assertEqual(decoded["unknowns"], ["xyzzy"])

    def test_xss_value_not_carried_through_fromquery(self):
        # XSS-style value should end up in unknowns and not in on (beyond DEFAULT_ON).
        result = run(r"""
            var raw = F.betaFromLink('https://example.com/?beta=%3Cscript%3E');
            var flags = F.fromQuery(raw);
            return { on: Array.from(flags.on).sort(), unknowns: flags.unknowns };
        """)
        # DEFAULT_ON flags are still on; the XSS is in unknowns, not on
        self.assertEqual(sorted(result["on"]), ["news", "nominations", "opponents", "snake"])
        # The decoded value is in unknowns but never echoed into links
        self.assertIn("<script>", result["unknowns"])

    def test_empty_text_returns_null(self):
        result = run(r"""
            return F.betaFromLink('');
        """)
        self.assertIsNone(result)

    def test_default_flags_encode_gives_empty_string_no_beta(self):
        # DEFAULT_ON flags encode to '' so save links stay clean.
        result = run(r"""
            var flags = F.fromQuery(null);
            return { encoded: F.encode(flags), on: Array.from(flags.on).sort() };
        """)
        self.assertEqual(result["encoded"], "")
        self.assertEqual(sorted(result["on"]), ["news", "nominations", "opponents", "snake"])

    def test_link_flags_round_trip(self):
        # nominations and opponents are DEFAULT_ON; encode returns '' so the
        # fragment has no beta key; betaFromLink returns null; fromQuery(null)
        # restores DEFAULT_ON. snake is therefore on too.
        result = run(r"""
            var original = F.fromQuery('nominations,opponents');
            var encoded = F.encode(original);
            var fragment = encoded ? '#s=FAKETOKEN+AB&beta=' + encoded : '#s=FAKETOKEN+AB';
            var raw = F.betaFromLink(fragment);
            var restored = F.fromQuery(raw);
            return {
              nominations: restored.isOn('nominations'),
              opponents: restored.isOn('opponents'),
              snake: restored.isOn('snake'),
              encoded: encoded
            };
        """)
        self.assertEqual(result["encoded"], "")   # all DEFAULT_ON
        self.assertTrue(result["nominations"])
        self.assertTrue(result["opponents"])
        self.assertTrue(result["snake"])           # also DEFAULT_ON


if __name__ == '__main__':
    unittest.main()
