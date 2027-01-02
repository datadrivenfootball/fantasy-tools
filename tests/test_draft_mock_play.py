"""Playing a mock auction (JEG-2402): app/draft/draft-mock-play.js.

Each test runs one check in tests/draft_mock_play_checks.js: whole seeded
auctions against DraftMock's rivals, saved, reloaded, undone and compared with
the Game plan, without touching the real draft's state.
"""
import json
import shutil
import subprocess
import unittest

from tests import _render_env
from tests.draft_app_fixture import bundle
from tests.test_draft_new_card import LINEUP, ROOT


class MockPlay(unittest.TestCase):
    def check(self, name):
        node = shutil.which("node")
        if not node:
            if _render_env.required():
                self.fail("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
            self.skipTest("node not found")
        res = subprocess.run([node, "tests/draft_mock_play_checks.js", name], input=json.dumps({"bundle": bundle(), "lineup": LINEUP}),
                             capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(res.returncode, 0, res.stderr[-3000:])


for _name in ("fullDraft", "otherLeagues", "sameSeed", "ourTurn", "undo", "saveAndReload", "compare", "realDraftUntouched", "notAvailable", "browser"):
    setattr(MockPlay, f"test_{_name}", lambda self, name=_name: self.check(name))

if __name__ == "__main__":
    unittest.main()
