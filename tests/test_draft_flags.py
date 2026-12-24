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
        self.assertFalse(result["snake"])
        self.assertFalse(result["news"])
        self.assertEqual(result["on"], ["nominations", "opponents"])

    def test_single_flag(self):
        result = run(r"""
            const flags = F.fromQuery('snake');
            return { snake: flags.isOn('snake'), opponents: flags.isOn('opponents') };
        """)
        self.assertTrue(result["snake"])
        self.assertFalse(result["opponents"])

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
        result = run(r"""
            const flags = F.fromQuery('alpha,beta_feature');
            return { on: Array.from(flags.on), unknowns: flags.unknowns.sort() };
        """)
        self.assertEqual(result["on"], [])
        self.assertEqual(sorted(result["unknowns"]), ["alpha", "beta_feature"])


class Defaults(unittest.TestCase):
    def test_empty_beta_all_off(self):
        result = run(r"""
            const flags = F.fromQuery('');
            return { any: flags.on.size > 0 };
        """)
        self.assertFalse(result["any"])

    def test_null_beta_all_off(self):
        result = run(r"""
            const flags = F.fromQuery(null);
            return { any: flags.on.size > 0 };
        """)
        self.assertFalse(result["any"])

    def test_undefined_beta_all_off(self):
        result = run(r"""
            const flags = F.fromQuery(undefined);
            return { any: flags.on.size > 0 };
        """)
        self.assertFalse(result["any"])

    def test_default_on_list_is_empty(self):
        result = run(r"""
            return { count: F.DEFAULT_ON.length };
        """)
        self.assertEqual(result["count"], 0)


class EncodeDecodeRoundTrip(unittest.TestCase):
    def test_round_trip_known_flags(self):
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
        self.assertIn("opponents", result["str"])
        self.assertIn("snake", result["str"])
        self.assertTrue(result["opponents"])
        self.assertTrue(result["snake"])
        self.assertFalse(result["nominations"])
        self.assertEqual(result["unknowns"], [])

    def test_encode_empty_flags_gives_empty_string(self):
        result = run(r"""
            const flags = F.fromQuery('');
            return { str: F.encode(flags) };
        """)
        self.assertEqual(result["str"], "")

    def test_decode_empty_string(self):
        result = run(r"""
            const flags = F.decode('');
            return { any: flags.on.size > 0, unknowns: flags.unknowns };
        """)
        self.assertFalse(result["any"])
        self.assertEqual(result["unknowns"], [])

    def test_encode_is_sorted(self):
        result = run(r"""
            const flags = F.fromQuery('news,opponents,nominations,snake');
            return { str: F.encode(flags) };
        """)
        self.assertEqual(result["str"], "news,nominations,opponents,snake")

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
        # betaFromLink returns the raw string; fromQuery filters unknowns
        raw = run(r"""
            return F.betaFromLink('https://example.com/?beta=xyzzy');
        """)
        self.assertEqual(raw, "xyzzy")
        decoded = run(r"""
            var raw = F.betaFromLink('https://example.com/?beta=xyzzy');
            var flags = F.fromQuery(raw);
            return { on: Array.from(flags.on), unknowns: flags.unknowns };
        """)
        self.assertEqual(decoded["on"], [])
        self.assertEqual(decoded["unknowns"], ["xyzzy"])

    def test_xss_value_not_carried_through_fromquery(self):
        # XSS-style value should end up in unknowns and not in on
        result = run(r"""
            var raw = F.betaFromLink('https://example.com/?beta=%3Cscript%3E');
            var flags = F.fromQuery(raw);
            return { on: Array.from(flags.on), unknowns: flags.unknowns };
        """)
        self.assertEqual(result["on"], [])
        # The decoded value is in unknowns but never echoed into links
        self.assertIn("<script>", result["unknowns"])

    def test_empty_text_returns_null(self):
        result = run(r"""
            return F.betaFromLink('');
        """)
        self.assertIsNone(result)

    def test_flags_off_encode_gives_empty_string_no_beta(self):
        # When flags are off, encode() returns '' and no beta param should appear in links.
        result = run(r"""
            var flags = F.fromQuery(null);
            return { encoded: F.encode(flags), on: Array.from(flags.on) };
        """)
        self.assertEqual(result["encoded"], "")
        self.assertEqual(result["on"], [])

    def test_link_flags_round_trip(self):
        # Simulate: encode flags -> build a link fragment -> betaFromLink -> fromQuery -> same flags.
        result = run(r"""
            var original = F.fromQuery('nominations,opponents');
            var encoded = F.encode(original);
            var fragment = '#s=FAKETOKEN+AB&beta=' + encoded;
            var raw = F.betaFromLink(fragment);
            var restored = F.fromQuery(raw);
            return {
              nominations: restored.isOn('nominations'),
              opponents: restored.isOn('opponents'),
              snake: restored.isOn('snake')
            };
        """)
        self.assertTrue(result["nominations"])
        self.assertTrue(result["opponents"])
        self.assertFalse(result["snake"])


if __name__ == '__main__':
    unittest.main()
