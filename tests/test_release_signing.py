"""Exercise fail-closed release-signing orchestration without signing credentials."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.name == "nt", "Notarization shell driver runs on macOS/Linux CI")
class NotarizationTests(unittest.TestCase):
    def run_driver(self, status="Accepted", fail=""):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            tool = path / "xcrun"
            tool.write_text('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:3]) + "\\n")
if " ".join(sys.argv[1:3]) == os.environ.get("FAKE_FAIL"):
    raise SystemExit(1)
if sys.argv[1] == "notarytool":
    print(json.dumps({"status": os.environ["FAKE_STATUS"]}))
''', encoding="utf-8")
            tool.chmod(0o755)
            env = dict(os.environ, PATH=str(path) + os.pathsep + os.environ["PATH"],
                       APPLE_ID="fixture", APPLE_TEAM_ID="fixture", APPLE_APP_SPECIFIC_PASSWORD="fixture",
                       FAKE_LOG=str(path / "calls"), FAKE_STATUS=status, FAKE_FAIL=fail)
            result = subprocess.run(["sh", str(ROOT / "platforms/macos/notarize.sh"), "fixture.zip", "fixture.app"],
                                    env=env, capture_output=True, text=True)
            return result, (path / "calls").read_text().splitlines()

    def test_accepted_submission_staples_and_validates(self):
        result, calls = self.run_driver()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["notarytool submit", "stapler staple", "stapler validate"])

    def test_rejected_submission_never_staples(self):
        result, calls = self.run_driver("Invalid")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["notarytool submit"])

    def test_notary_command_failure_never_staples(self):
        result, calls = self.run_driver(fail="notarytool submit")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["notarytool submit"])

    def test_stapling_failure_stops_packaging(self):
        result, calls = self.run_driver(fail="stapler staple")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["notarytool submit", "stapler staple"])

    def test_missing_credentials_fail_before_keychain_setup(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("MACOS_", "APPLE_"))}
        env["RUNNER_TEMP"] = tempfile.gettempdir()
        result = subprocess.run(["sh", str(ROOT / "platforms/macos/signed-build.sh")],
                                env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing Developer ID certificate", result.stderr)


@unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "Authenticode runs on Windows CI")
class AuthenticodeTests(unittest.TestCase):
    def test_unsigned_file_cannot_pass_release_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "unsigned.exe"
            fixture.write_bytes(b"unsigned fixture, never executed")
            result = subprocess.run(["pwsh", "-NoProfile", "-File", str(ROOT / "platforms/windows/verify-signatures.ps1"),
                                     "-Paths", str(fixture), "-ExpectedPublisher", "Fixture"],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("valid, timestamped Authenticode signature", result.stderr)


if __name__ == "__main__":
    unittest.main()
