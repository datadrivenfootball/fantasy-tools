"""ci/local/deploy-cloudflare.sh retries the Cloudflare upload, and only the upload.

On 2026-12-24 two live deploys passed every check and then failed because Cloudflare dropped the connection on the
last request. The script runs here with stand-ins for make and npx, so nothing is built or published.
"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ci/local/deploy-cloudflare.sh"


class DeployUploadRetry(unittest.TestCase):
    def deploy(self, upload_failures: int, failing_check: str = "", wait: str = "0") -> tuple[int, list[str], str]:
        """Run the script; the first `upload_failures` uploads fail with code 7."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            calls = root / "calls"
            stubs = {
                "make": f'echo "make $1" >> "{calls}"; [ "$1" != "{failing_check}" ]',
                "npx": f'echo upload >> "{calls}"; [ "$(grep -c upload "{calls}")" -gt {upload_failures} ] || exit 7',
                "python3": "exit 0",
            }
            for name, body in stubs.items():
                stub = root / "bin" / name
                stub.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
                stub.chmod(0o755)
            env = {
                "PATH": f"{root / 'bin'}:/usr/bin:/bin", "HOME": tmp, "DDF_RUN_DIR": tmp, "DDF_UPLOAD_WAIT": wait,
                "CLOUDFLARE_API_TOKEN": "stub", "CLOUDFLARE_ACCOUNT_ID": "stub",
            }
            done = subprocess.run(["/bin/bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
            return done.returncode, calls.read_text(encoding="utf-8").splitlines(), done.stdout + done.stderr

    CHECKS = ["make sync", "make validate-base", "make data-gate"]

    def test_a_clean_upload_runs_once(self):
        code, calls, out = self.deploy(0)
        self.assertEqual((code, calls), (0, self.CHECKS + ["upload"]))
        self.assertIn("Deploy complete", out)

    def test_a_dropped_upload_is_retried_without_building_again(self):
        for drops in (1, 2):
            with self.subTest(drops=drops):
                code, calls, out = self.deploy(drops)
                self.assertEqual((code, calls), (0, self.CHECKS + ["upload"] * (drops + 1)))
                self.assertIn("Deploy complete", out)

    def test_three_dropped_uploads_fail_the_deploy(self):
        code, calls, out = self.deploy(99)
        self.assertEqual((code, calls), (1, self.CHECKS + ["upload"] * 3))
        self.assertIn("upload FAILED", out)
        self.assertNotIn("Deploy complete", out)

    def test_a_bad_wait_never_reports_a_deploy(self):
        for wait in ("08x", "soon", "1 +"):
            with self.subTest(wait):
                code, _, out = self.deploy(99, wait=wait)
                self.assertNotEqual(code, 0)
                self.assertNotIn("Deploy complete", out)

    def test_a_failed_check_is_never_uploaded(self):
        for check in ("sync", "validate-base", "data-gate"):
            with self.subTest(check):
                code, calls, _ = self.deploy(0, failing_check=check)
                self.assertNotEqual(code, 0)
                self.assertNotIn("upload", calls)


if __name__ == "__main__":
    unittest.main()
