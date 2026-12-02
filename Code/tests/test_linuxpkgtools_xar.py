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

"""Tests for autopkglib.linuxpkgtools: reading flat packages (xar archives) without pkgutil or xar."""

import gzip
import os
import stat
import tempfile
import unittest

from autopkglib.linuxpkgtools import XarArchive, XarError, expand_flat_pkg
from tests.archive_builders import newc, payload_cpio, xar


class XarTestCase(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.d = self._t.name

    def w(self, name, data):
        p = os.path.join(self.d, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p


class TestXarArchive(XarTestCase):
    def test_roundtrip_and_checksum(self):
        p = self.w("a.xar", xar({"dir": {"f": b"hello"}, "l": ("link", "dir/f")}))
        with XarArchive(p) as x:
            self.assertEqual(x.names(), ["dir", "dir/f", "l"])
            self.assertEqual(x.read("dir/f"), b"hello")
        bad = self.w("b.xar", xar({"f": b"hello"}, bad_checksum=True))
        with XarArchive(bad) as x, self.assertRaises(XarError):
            x.read("f")

    def test_bad_magic(self):
        with self.assertRaises(XarError):
            XarArchive(self.w("n", b"notxar" * 10))

    def test_a_name_with_a_slash_is_refused_at_parse_time(self):
        with self.assertRaises(XarError):
            XarArchive(self.w("t.xar", xar({"a/b": b"x"})))

    def test_entries_are_listed_in_file_id_order_even_if_the_toc_is_reversed(self):
        """`xar -tf` lists by file id; productbuild stores the TOC of a product archive reversed."""
        tree = {
            "core.pkg": {"Bom": b"b", "PackageInfo": b"<pkg-info/>"},
            "admin.pkg": {"PackageInfo": b"<pkg-info/>"},
            "Distribution": b"<installer-gui-script/>",
        }
        want = [
            "core.pkg",
            "core.pkg/Bom",
            "core.pkg/PackageInfo",
            "admin.pkg",
            "admin.pkg/PackageInfo",
            "Distribution",
        ]
        for reverse in (False, True):
            p = self.w("o.pkg", xar(tree, reverse_toc=reverse))
            with XarArchive(p) as x:
                self.assertEqual(x.names(), want, f"reverse_toc={reverse}")


class TestExpandFlatPkg(XarTestCase):
    def setUp(self):
        super().setUp()
        scripts = newc([("./postinstall", stat.S_IFREG | 0o755, b"#!/bin/sh\n")])
        self.pkg = self.w(
            "x.pkg",
            xar(
                {
                    "Distribution": b"<installer-gui-script/>",
                    "App.pkg": {
                        "PackageInfo": b"<pkg-info/>",
                        "Bom": b"BOM",
                        "Payload": gzip.compress(payload_cpio()),
                        "Scripts": gzip.compress(scripts),
                    },
                }
            ),
        )
        self.dest = os.path.join(self.d, "exp")

    def test_payload_and_scripts_stay_archive_files_like_pkgutil_expand(self):
        expand_flat_pkg(self.pkg, self.dest)
        for name in ("Payload", "Scripts", "Bom", "PackageInfo"):
            self.assertTrue(os.path.isfile(os.path.join(self.dest, "App.pkg", name)))

    def test_skip_payload_drops_only_the_payload(self):
        expand_flat_pkg(self.pkg, self.dest, skip_payload=True)
        self.assertFalse(os.path.exists(os.path.join(self.dest, "App.pkg/Payload")))
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "App.pkg/Scripts")))

    def test_a_non_empty_destination_is_refused_unless_purged(self):
        expand_flat_pkg(self.pkg, self.dest)
        with self.assertRaises(FileExistsError):
            expand_flat_pkg(self.pkg, self.dest)
        stale = os.path.join(self.dest, "stale")
        with open(stale, "w") as fh:
            fh.write("old")
        expand_flat_pkg(self.pkg, self.dest, purge=True)
        self.assertFalse(os.path.exists(stale))


if __name__ == "__main__":
    unittest.main()
