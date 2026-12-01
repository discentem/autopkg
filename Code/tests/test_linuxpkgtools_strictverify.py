#!/usr/local/autopkg/python
#
# Copyright 2026 Elliot Jordan
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tests for autopkglib.linuxpkgtools.strictverify, which wraps `rcodesign verify-strict`.

rcodesign is replaced by a small script that prints a chosen JSON report, so these tests cover the wrapper's handling of
the report (and its refusal to guess) without needing the real binary.
"""

import json
import os
import stat
import sys
import tempfile
import unittest

from autopkglib.linuxpkgtools.strictverify import strict_verify

GOOD = {
    "ok": True,
    "kind": "pkg",
    "identity": {
        "identifier": "com.example.pkg",
        "team_id": "TEAM123",
        "chain": ["Developer ID Installer: Example (TEAM123)", "Apple Root CA"],
    },
    "findings": [],
}


@unittest.skipIf(
    sys.platform == "win32",
    "the stand-in rcodesign is a #! script, which Windows cannot execute",
)
class TestStrictVerify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.pkg = os.path.join(self.tmp, "a.pkg")
        open(self.pkg, "wb").close()

    def fake_rcodesign(self, report=None, exit_code=0, stdout=None, help_ok=True):
        """An executable that behaves like `rcodesign verify-strict` and records its arguments and environment."""
        path = os.path.join(self.tmp, "rcodesign")
        out = stdout if stdout is not None else json.dumps(report)
        with open(path, "w") as fh:
            fh.write(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "if '--help' in sys.argv:\n"
                f"    sys.exit({0 if help_ok else 2})\n"
                f"open({os.path.join(self.tmp, 'seen.json')!r}, 'w').write(json.dumps("
                "{'argv': sys.argv[1:], 'env': sorted(k for k in os.environ if k.startswith('RCODESIGN_'))}))\n"
                f"sys.stdout.write({out!r})\n"
                f"sys.exit({exit_code})\n"
            )
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return path

    def seen(self):
        with open(os.path.join(self.tmp, "seen.json")) as fh:
            return json.load(fh)

    def test_a_valid_package_reports_its_chain(self):
        r = strict_verify(self.pkg, rcodesign=self.fake_rcodesign(GOOD))
        self.assertTrue(r.valid)
        self.assertEqual(r.kind, "pkg")
        self.assertEqual(r.chain[0], "Developer ID Installer: Example (TEAM123)")
        self.assertEqual(r.team_id, "TEAM123")

    def test_exit_status_and_report_must_both_say_yes(self):
        r = strict_verify(self.pkg, rcodesign=self.fake_rcodesign(GOOD, exit_code=1))
        self.assertFalse(r.valid)
        r = strict_verify(self.pkg, rcodesign=self.fake_rcodesign(dict(GOOD, ok=False)))
        self.assertFalse(r.valid)

    def test_a_report_without_an_identity_is_not_valid(self):
        r = strict_verify(
            self.pkg, rcodesign=self.fake_rcodesign(dict(GOOD, identity={}))
        )
        self.assertFalse(r.valid)

    def test_an_unsatisfied_requirement_is_not_valid(self):
        report = dict(GOOD, requirement_satisfied=False)
        r = strict_verify(
            self.pkg, "identifier x", rcodesign=self.fake_rcodesign(report)
        )
        self.assertFalse(r.valid)
        r = strict_verify(self.pkg, "identifier x", rcodesign=self.fake_rcodesign(GOOD))
        self.assertFalse(
            r.valid
        )  # a requirement was asked for but the report never confirmed it

    def test_error_findings_become_the_reason(self):
        report = dict(
            GOOD,
            ok=False,
            findings=[{"severity": "error", "path": "a.pkg", "message": "bad digest"}],
        )
        r = strict_verify(self.pkg, rcodesign=self.fake_rcodesign(report))
        self.assertFalse(r.valid)
        self.assertIn("bad digest", r.reason)

    def test_unparseable_output_is_not_valid(self):
        r = strict_verify(self.pkg, rcodesign=self.fake_rcodesign(stdout="not json"))
        self.assertFalse(r.valid)
        self.assertIn("unparseable", r.reason)

    def test_a_missing_rcodesign_is_not_valid_and_says_how_to_fix_it(self):
        r = strict_verify(self.pkg, rcodesign=os.path.join(self.tmp, "nope"))
        self.assertFalse(r.valid)
        self.assertIn("AUTOPKG_RCODESIGN", r.reason)

    def test_an_rcodesign_without_verify_strict_is_not_valid(self):
        r = strict_verify(self.pkg, rcodesign=self.fake_rcodesign(GOOD, help_ok=False))
        self.assertFalse(r.valid)
        self.assertIn("verify-strict", r.reason)

    def test_arguments_are_passed_and_rcodesign_environment_is_scrubbed(self):
        os.environ["RCODESIGN_SOMETHING"] = "x"
        self.addCleanup(os.environ.pop, "RCODESIGN_SOMETHING", None)
        strict_verify(
            self.pkg,
            "identifier x",
            rcodesign=self.fake_rcodesign(GOOD),
            at="2030-01-01T00:00:00Z",
        )
        seen = self.seen()
        self.assertEqual(seen["env"], [])
        for want in ("verify-strict", self.pkg, "--json", "-R", "identifier x", "--at"):
            self.assertIn(want, seen["argv"])


if __name__ == "__main__":
    unittest.main()
