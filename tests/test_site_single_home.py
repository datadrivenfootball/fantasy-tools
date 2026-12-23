"""JEG-1748: DDF has one address, ddf.galleryparkholdings.com. GitHub Pages is retired."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD_SITE = re.compile(r"(?:datadrivenfootball|jb-barrel-droid)\.github\.io")
# History and generated files are left as they were written.
HISTORY = ("archive/", "docs/", "lanes/inbox/", "data/", "output/", "dist/")
# Still to repoint, each owned by an open PR or by the signed-in test app.
# Delete an entry when its file is clean; test_pending_entries_are_still_needed enforces it.
PENDING = {
    "staging/README.md", "staging/account/app.js", "staging/account/connect-page.css",
    "staging/account/index.html", "staging/extension/background.js",
    "staging/extension/manifest.json", "staging/extension/popup.html",
    "staging/ios-app/DDF/Config.swift", "staging/publish.sh",
    "supabase/functions/ddf-account/index.ts",
    "supabase/functions/ddf-account/test/ddf_account_test.ts",
    "supabase/functions/get-values/index.ts",
    "tests/node/jeg_1061_logging_contract.mjs",
    ".claude/settings.json",
}
# These name the old hosts in order to forbid them.
GUARDS = {"tests/test_site_single_home.py", "tests/test_org_cutover.py"}


def files_with_old_site():
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    found = set()
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if name.startswith(HISTORY) or name in GUARDS or not path.is_file():
            continue
        if OLD_SITE.search(path.read_text(encoding="utf-8", errors="ignore")):
            found.add(name)
    return found


class SiteSingleHomeTest(unittest.TestCase):
    def test_no_new_reference_to_the_old_site(self):
        self.assertEqual(set(), files_with_old_site() - PENDING,
                         "use https://ddf.galleryparkholdings.com")

    def test_pending_entries_are_still_needed(self):
        self.assertEqual(set(), {p for p in PENDING if (ROOT / p).exists()} - files_with_old_site(),
                         "clean now: remove it from PENDING")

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
