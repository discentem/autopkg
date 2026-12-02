#!/usr/local/autopkg/python
#
# Copyright 2026 The AutoPkg Authors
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

"""On macOS, check the non-macOS readers against the real macOS tools."""

import os
import subprocess
import tempfile
import unittest

from autopkglib.linuxpkgtools import expand_flat_pkg, extract_payload
from macos_crosscheck import build_pkg, make_root, needs_macos, snapshot


@needs_macos
class TestPayloadMatchesDitto(unittest.TestCase):
    def test_extract_payload_matches_ditto(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "root")
            make_root(root)
            pkg = os.path.join(tmp, "foo.pkg")
            build_pkg(root, pkg)
            expanded = os.path.join(tmp, "expanded")
            subprocess.run(["pkgutil", "--expand", pkg, expanded], check=True)
            payload = os.path.join(expanded, "Payload")

            by_ditto = os.path.join(tmp, "ditto")
            subprocess.run(["ditto", "-x", "-z", payload, by_ditto], check=True)
            by_us = os.path.join(tmp, "ours")
            extract_payload(payload, by_us)

            expected = snapshot(by_ditto)
            self.assertIn("Applications/Foo.app/Contents/MacOS/Foo", expected)
            self.assertEqual(snapshot(by_us), expected)


@needs_macos
class TestFlatPkgMatchesPkgutil(unittest.TestCase):
    def test_expand_flat_pkg_matches_pkgutil_expand(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "root")
            make_root(root)
            pkg = os.path.join(tmp, "foo.pkg")
            build_pkg(root, pkg)

            by_pkgutil = os.path.join(tmp, "pkgutil")
            subprocess.run(["pkgutil", "--expand", pkg, by_pkgutil], check=True)
            by_us = os.path.join(tmp, "ours")
            expand_flat_pkg(pkg, by_us)

            # Compare names, kinds and contents; xar does not record mode
            # bits for every member the way a payload does.
            def names_and_contents(top):
                return {rel: (v[0],) + v[2:] for rel, v in snapshot(top).items()}

            expected = names_and_contents(by_pkgutil)
            self.assertIn("PackageInfo", expected)
            self.assertIn("Payload", expected)
            self.assertEqual(names_and_contents(by_us), expected)


if __name__ == "__main__":
    unittest.main()
