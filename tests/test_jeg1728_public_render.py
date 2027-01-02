"""JEG-1728 on the public build: every test of test_jeg1728_paste_settings_on_next_render, on dist-public with the public engine.
Also every test of test_jeg2406_entry_settings_render (JEG-2406, JEG-2416).

Needs dist-public/ (``make sync-public``), so it runs beside test_public_site_render in preview.yml's public build step and is
not in tests/registry. The two engines keep a waiting league's settings by hand-matched code, and the public one once missed
a piece of it that the private tests could not see. Skipped without dist-public/ unless PUBLIC_BUILD_REQUIRED=1.
"""
from __future__ import annotations

import unittest

from tests import test_jeg1728_paste_settings_on_next_render as private
from tests import test_jeg2406_entry_settings_render as jeg2406
from tests.test_public_site_render import _require_public_dir


class PublicSite:
    @classmethod
    def site(cls):
        return _require_public_dir()

    def test_the_public_engine_runs_here(self):
        page = self.page()
        self.go(page, "connect.html")
        self.assertIn("leagueReady", page.evaluate("() => Object.keys(DDF.engine)"))


class ReadFromTheBox(PublicSite, private.ReadFromTheBox): pass
class ReadWithFixedNames(PublicSite, private.ReadWithFixedNames): pass
class OneLeagueAtATime(PublicSite, private.OneLeagueAtATime): pass
class OtherWritersWhileItWaits(PublicSite, private.OtherWritersWhileItWaits): pass
class EveryWayToRead(PublicSite, private.EveryWayToRead): pass
class PasteMyLeague(PublicSite, private.PasteMyLeague): pass
class LeaveBeforeNext(PublicSite, jeg2406.LeaveBeforeNext): pass
class ChangesSurviveBack(PublicSite, jeg2406.ChangesSurviveBack): pass


class EveryClassIsHere(unittest.TestCase):
    def test_no_class_is_left_out(self):
        tested = {n for module in (private, jeg2406) for n, c in vars(module).items() if isinstance(c, type) and issubclass(c, unittest.TestCase) and any(m.startswith("test_") for m in dir(c))}
        self.assertEqual(tested, {n for n in tested if issubclass(globals().get(n, object), PublicSite)})


if __name__ == "__main__":
    unittest.main()
