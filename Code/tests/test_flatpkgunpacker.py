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

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from autopkglib import ProcessorError
from autopkglib.FlatPkgUnpacker import FlatPkgUnpacker
from tests.archive_builders import xar

# autopkglib exposes the processor class under the module's name, so a dotted patch() target such as
# "autopkglib.FlatPkgUnpacker.is_mac" resolves to the class on Python 3.10. Patch the module object instead.
_mod = sys.modules[FlatPkgUnpacker.__module__]


class TestFlatPkgUnpackerWithoutMacTools(unittest.TestCase):
    """Off macOS the package is expanded directly: no pkgutil, no xar."""

    def setUp(self):
        patcher = patch.object(_mod, "is_mac", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.pkg = os.path.join(self.tmp, "a.pkg")
        with open(self.pkg, "wb") as fh:
            fh.write(
                xar(
                    {
                        "Distribution": b"<installer-gui-script/>",
                        "A.pkg": {"Payload": b"p"},
                    }
                )
            )
        self.dest = os.path.join(self.tmp, "out")
        self.processor = FlatPkgUnpacker()
        self.processor.env = {"flat_pkg_path": self.pkg, "destination_path": self.dest}
        self.processor.source_path = self.pkg

    def test_expands_the_package_without_running_pkgutil_or_xar(self):
        with patch("subprocess.Popen") as popen:
            self.processor.unpack_flat_pkg()
        popen.assert_not_called()
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "Distribution")))
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "A.pkg", "Payload")))

    def test_skip_payload_leaves_the_payload_out_and_keeps_the_destination(self):
        os.makedirs(self.dest)
        keep = os.path.join(self.dest, "keep")
        with open(keep, "w") as fh:
            fh.write("x")
        self.processor.env["skip_payload"] = True
        self.processor.unpack_flat_pkg()
        self.assertFalse(os.path.exists(os.path.join(self.dest, "A.pkg", "Payload")))
        self.assertTrue(os.path.exists(keep))

    def test_an_unreadable_package_is_a_processor_error(self):
        with open(self.pkg, "wb") as fh:
            fh.write(b"not a flat package at all" * 4)
        with self.assertRaisesRegex(ProcessorError, "extraction of .* failed"):
            self.processor.unpack_flat_pkg()


if __name__ == "__main__":
    unittest.main()
