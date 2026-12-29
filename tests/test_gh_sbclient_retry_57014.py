"""JEG-2047 part 2: gh_sbclient retries GET reads cancelled by a statement timeout.

Covers:
- 57014 then success returns the rows (single retry path).
- Persistent 57014 raises SupabaseError after exactly 3+1 attempts (3 retries).
- A non-57014 HTTP 500 is NOT retried.
- Writes (POST, PATCH, DELETE) are never retried, even for 57014.
- get_all with a 57014 on a middle page returns the full row set (cursor replay).

All tests use injected fake transports and a mocked time.sleep; no network.
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipelines"))
import gh_sbclient as sb  # noqa: E402

ENV = {"SUPABASE_URL": "https://example.invalid", "SUPABASE_SERVICE_KEY": "TESTKEY"}

_57014_BODY = json.dumps({"code": "57014",
                           "message": "canceling statement due to statement timeout"
                           }).encode()

_OTHER_500_BODY = json.dumps({"code": "42P01",
                               "message": "relation does not exist"}).encode()


def _make_http_error(code, body_bytes):
    """Return a urllib.error.HTTPError with a readable body."""
    import urllib.error
    import io
    err = urllib.error.HTTPError(
        url="https://example.invalid/rest/v1/t",
        code=code,
        msg="Error",
        hdrs=None,
        fp=io.BytesIO(body_bytes),
    )
    return err


def _run(urlopen_side_effect, params=""):
    """Call sb.get with a fake urlopen list and return (result, stderr, sleep_calls)."""
    sb._BYTES.clear()
    sleep_calls = []
    effects = iter(urlopen_side_effect)

    def fake_urlopen(req, timeout=60):
        effect = next(effects)
        if isinstance(effect, Exception):
            raise effect
        # effect is raw bytes for a successful response
        class FakeResp:
            def __init__(self, raw):
                self._raw = raw
                self.headers = {}
            def read(self):
                return self._raw
        return FakeResp(effect)

    buf = io.StringIO()
    with mock.patch.dict(os.environ, ENV), \
         mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
         mock.patch("time.sleep", side_effect=sleep_calls.append), \
         redirect_stderr(buf):
        result = sb.get("source_trade_values", params)
    return result, buf.getvalue(), sleep_calls


class RetryOnTimeoutTest(unittest.TestCase):
    def test_57014_then_success_returns_rows(self):
        rows = [{"id": "abc", "value": 42}]
        result, stderr, sleeps = _run([
            _make_http_error(500, _57014_BODY),
            json.dumps(rows).encode(),
        ])
        self.assertEqual(result, rows)
        self.assertEqual(len(sleeps), 1)
        self.assertIn("[sbclient-retry]", stderr)
        self.assertIn("57014", stderr)
        # Must not leak URL or key
        self.assertNotIn("example.invalid", stderr)
        self.assertNotIn("TESTKEY", stderr)

    def test_the_retry_line_says_which_request_it_was(self):
        _, stderr, _ = _run(
            [_make_http_error(500, _57014_BODY), b"[]"],
            "?select=week,note&source=eq.usatoday&week=eq.12&note=eq.PRIVATE&apikey=TESTKEY"
            "&or=(scoring.lt.std,and(scoring.eq.std,id.gt.SOMEID))&order=scoring.desc,id&limit=1000")
        self.assertIn("57014 on GET source_trade_values (select source=eq.usatoday week=eq.12 note apikey or"
                      " order=scoring.desc,id limit=1000) attempt=1/3 ", stderr)
        for hidden in ("PRIVATE", "TESTKEY", "SOMEID", "example.invalid"):
            self.assertNotIn(hidden, stderr)

    def test_a_value_cannot_start_a_new_log_line(self):
        _, stderr, _ = _run([_make_http_error(500, _57014_BODY), b"[]"], "?source=eq.x\n::error::y" + "z" * 99)
        self.assertEqual(stderr.count("\n"), 1)
        self.assertNotIn("::", stderr)
        self.assertLess(len(stderr), 200)

    def test_persistent_57014_raises_after_bounded_attempts(self):
        """3 retries = 4 total attempts; raises SupabaseError on the 4th."""
        # Build fresh HTTPError objects (each has its own BytesIO fp).
        effects = [_make_http_error(500, _57014_BODY)
                   for _ in range(len(sb._RETRY_DELAYS) + 1)]
        sb._BYTES.clear()
        effects_iter = iter(effects)
        sleep_calls = []

        def fake_urlopen(req, timeout=60):
            effect = next(effects_iter)
            raise effect

        with mock.patch.dict(os.environ, ENV), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch("time.sleep", side_effect=sleep_calls.append):
            with self.assertRaises(sb.SupabaseError):
                sb.get("source_trade_values")

        self.assertEqual(len(sleep_calls), len(sb._RETRY_DELAYS))

    def test_non_57014_500_not_retried(self):
        sb._BYTES.clear()
        sleep_calls = []

        def fake_urlopen(req, timeout=60):
            raise _make_http_error(500, _OTHER_500_BODY)

        with mock.patch.dict(os.environ, ENV), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch("time.sleep", side_effect=sleep_calls.append):
            with self.assertRaises(sb.SupabaseError):
                sb.get("source_trade_values")

        self.assertEqual(sleep_calls, [], "non-57014 500 must not be retried")

    def test_writes_not_retried(self):
        for method in ("POST", "PATCH", "DELETE"):
            with self.subTest(method=method), \
                 mock.patch.dict(os.environ, ENV), \
                 mock.patch("urllib.request.urlopen",
                            side_effect=lambda *a, **k: (_ for _ in ()).throw(
                                _make_http_error(500, _57014_BODY))) as urlopen, \
                 mock.patch("time.sleep") as sleep:
                with self.assertRaises(sb.SupabaseError):
                    sb._request(method, "/rest/v1/source_trade_values", body={"x": 1})
                self.assertEqual(urlopen.call_count, 1)
                self.assertEqual(sleep.call_count, 0)


class GetAllRetryOnMiddlePageTest(unittest.TestCase):
    """get_all retries the failed page at the same cursor (no dropped/duplicated rows)."""

    def test_57014_on_middle_page_returns_full_set(self):
        all_rows = [{"id": f"id{i:04d}", "v": i} for i in range(7)]
        urls = []

        class FakeResp:
            headers = {}

            def __init__(self, rows):
                self._raw = json.dumps(rows).encode()

            def read(self):
                return self._raw

        def fake_urlopen(req, timeout=60):
            # Answers from the cursor and limit actually asked for, so a retry at the
            # wrong cursor would drop or repeat rows.
            urls.append(req.full_url)
            q = parse_qs(urlsplit(req.full_url).query)
            if len(urls) == 2:
                raise _make_http_error(500, _57014_BODY)
            after = q["id"][0][len("gt."):] if "id" in q else ""
            start = int(q.get("offset", ["0"])[0])
            pool = [r for r in all_rows if r["id"] > after][start:]
            return FakeResp(pool[:int(q["limit"][0])])

        with mock.patch.dict(os.environ, ENV), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch("time.sleep") as sleep, \
             redirect_stderr(io.StringIO()):
            result = sb.get_all("source_trade_values", batch=3)

        self.assertEqual(result, all_rows)
        self.assertEqual(urls[1], urls[2], "the retry must ask for the failed page again")
        self.assertEqual(len(urls), 4)
        self.assertEqual(sleep.call_count, 1)


if __name__ == "__main__":
    unittest.main()
