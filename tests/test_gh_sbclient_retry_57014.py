"""JEG-2047 part 2: gh_sbclient retries GET reads cancelled by a statement timeout.

Covers:
- 57014 then success returns the rows (single retry path).
- Persistent 57014 raises SupabaseError after exactly 3+1 attempts (3 retries).
- A non-57014 HTTP 500 is NOT retried.
- POST (write) is never retried, even for 57014.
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


def _run(urlopen_side_effect):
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
        result = sb.get("source_trade_values")
    return result, buf.getvalue(), sleep_calls


def _run_post(urlopen_side_effect):
    """Call sb.post (a write) with a fake urlopen list."""
    sb._BYTES.clear()
    effects = iter(urlopen_side_effect)

    def fake_urlopen(req, timeout=60):
        effect = next(effects)
        if isinstance(effect, Exception):
            raise effect
        class FakeResp:
            def __init__(self, raw):
                self._raw = raw
                self.headers = {}
            def read(self):
                return self._raw
        return FakeResp(effect)

    with mock.patch.dict(os.environ, ENV), \
         mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
         mock.patch("time.sleep") as mock_sleep:
        try:
            sb.post("source_trade_values", body={"x": 1})
        except sb.SupabaseError:
            pass
        return mock_sleep.call_count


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

    def test_post_not_retried(self):
        sleep_count = _run_post([_make_http_error(500, _57014_BODY)])
        self.assertEqual(sleep_count, 0, "POST must never be retried")


class GetAllRetryOnMiddlePageTest(unittest.TestCase):
    """get_all resumes the failed page from the same cursor (no dropped/duplicated rows)."""

    def test_57014_on_middle_page_returns_full_set(self):
        BATCH = 3
        all_rows = [{"id": f"id{i:04d}", "v": i} for i in range(7)]

        # Pages: [0:3] ok, [3:6] first attempt -> 57014, [3:6] retry -> ok, [6:7] ok
        call_count = [0]

        def fake_request(method, path, params="", body=None, prefer=""):
            call_count[0] += 1
            # Parse id=gt.X for keyset or offset= for offset paging
            last_id = None
            offset = 0
            for part in params.lstrip("?").split("&"):
                if part.startswith("id=gt."):
                    last_id = part[len("id=gt."):]
                if part.startswith("offset="):
                    offset = int(part[len("offset="):])

            if last_id is not None:
                pool = [r for r in all_rows if r["id"] > last_id]
            else:
                pool = all_rows[offset:]
            page = pool[:BATCH]

            # Inject 57014 on call #2 (first attempt at the middle page)
            if call_count[0] == 2:
                import urllib.error, io
                err_bytes = json.dumps({"code": "57014"}).encode()
                raise urllib.error.HTTPError(
                    url="x", code=500, msg="Error", hdrs=None,
                    fp=io.BytesIO(err_bytes)
                )
            return page

        sleep_calls = []
        with mock.patch.object(sb, "_request", side_effect=fake_request), \
             mock.patch("time.sleep", side_effect=sleep_calls.append):
            # get_all calls _request directly (not _is_statement_timeout via
            # _request's inner loop), so retry must be inside _request itself.
            # To exercise the full path, patch urlopen instead.
            pass

        # --- Full-stack version: patch urlopen so _request's retry fires ---
        call_idx = [0]
        responses = [
            json.dumps(all_rows[0:3]).encode(),   # page 1 ok
            _make_http_error(500, _57014_BODY),    # page 2 attempt 1 -> 57014
            json.dumps(all_rows[3:6]).encode(),    # page 2 retry ok
            json.dumps(all_rows[6:7]).encode(),    # page 3 ok
        ]

        def fake_urlopen(req, timeout=60):
            resp = responses[call_idx[0]]
            call_idx[0] += 1
            if isinstance(resp, Exception):
                raise resp
            class FakeResp:
                def __init__(self, raw):
                    self._raw = raw
                    self.headers = {}
                def read(self):
                    return self._raw
            return FakeResp(resp)

        sleep_calls.clear()
        sb._BYTES.clear()
        buf = io.StringIO()
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch("time.sleep", side_effect=sleep_calls.append), \
             redirect_stderr(buf):
            result = sb.get_all("source_trade_values", batch=BATCH)

        self.assertEqual(result, all_rows,
                         "get_all must return all rows with no drops or duplicates")
        self.assertEqual(len(sleep_calls), 1, "exactly one retry sleep expected")


if __name__ == "__main__":
    unittest.main()
