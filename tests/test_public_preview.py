"""JEG-1730: the source-neutral public version, published unlisted at /public-preview/."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app" / "public-preview"
sys.path.insert(0, str(ROOT / "pipelines"))

import build_next_preview  # noqa: E402


class PublicPreview(unittest.TestCase):
    def test_builds_noindex_at_public_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_next_preview.build(Path(tmp), "t1", source=SOURCE, output="public-preview")
            self.assertEqual(out, Path(tmp) / "public-preview")
            pages = sorted(out.rglob("*.html"))
            self.assertIn(out / "index.html", pages)
            self.assertIn(out / "values.html", pages)
            for page in pages:
                self.assertIn(build_next_preview.ROBOTS, page.read_text(encoding="utf-8"), str(page))
            self.assertFalse((Path(tmp) / "next").exists())
            for path in out.rglob("*"):
                if path.is_file() and path.suffix in {".html", ".js"}:
                    self.assertNotIn("REVIEW-START", path.read_text(encoding="utf-8"), str(path))

    def test_no_source_names(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "public_preview_denycheck.py"), str(SOURCE)],
                                capture_output=True, text=True)
        # Exit 1 = findings (printed in stdout, shown below); 2 = the check did not run (JEG-1907).
        self.assertNotEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines()[-1], "TOTAL 0", result.stdout[-3000:])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_not_linked_from_other_pages(self):
        for base in ("app", "modules"):
            for path in (ROOT / base).rglob("*"):
                if SOURCE in path.parents or not path.is_file() or path.suffix not in {".html", ".js", ".json", ".md"}:
                    continue
                self.assertNotIn("public-preview", path.read_text(encoding="utf-8", errors="ignore"), str(path))


if __name__ == "__main__":
    unittest.main()
