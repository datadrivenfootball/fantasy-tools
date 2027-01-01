"""JEG-1748: DDF has one address, ddf.galleryparkholdings.com. GitHub Pages is retired."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD_SITE = re.compile(r"(?:datadrivenfootball|jb-barrel-droid)\.github\.io")
# History and generated files are left as they were written.
HISTORY = ("archive/", "docs/", "lanes/inbox/", "data/", "output/", "dist/")
# Open PRs move these files around (#2604, #2470, #1681, #2664), so whole folders are exempt.
SIGNED_IN = ("staging/", "supabase/functions/")
# Still to repoint: #2667, and the permission list, which only Jeremy edits.
PENDING = {"tests/node/jeg_1061_logging_contract.mjs", ".claude/settings.json"}
# These name the old hosts in order to forbid them.
GUARDS = {"tests/test_site_single_home.py", "tests/test_org_cutover.py"}


def files_with_old_site():
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    found = set()
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if name.startswith(HISTORY + SIGNED_IN) or name in GUARDS or not path.is_file():
            continue
        if OLD_SITE.search(path.read_text(encoding="utf-8", errors="ignore")):
            found.add(name)
    return found


class SiteSingleHomeTest(unittest.TestCase):
    def test_no_new_reference_to_the_old_site(self):
        self.assertEqual(set(), files_with_old_site() - PENDING,
                         "use https://ddf.galleryparkholdings.com")

    def test_no_workflow_publishes_to_github_pages(self):
        for path in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
            with self.subTest(workflow=path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"),
                                    r"actions/(?:deploy|configure)-pages|upload-pages-artifact|pages: write")

    def test_unowned_deploy_is_not_recorded_as_a_deploy(self):
        text = (ROOT / ".github/workflows/record-pages-deploy.yml").read_text(encoding="utf-8")
        self.assertIn("  record:\n    if: vars.DDF_DEPLOY_OWNER == 'github'\n", text)


if __name__ == "__main__":
    unittest.main()
