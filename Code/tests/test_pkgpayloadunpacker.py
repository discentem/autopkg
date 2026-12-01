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
import stat
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from autopkglib import ProcessorError
from autopkglib.PkgPayloadUnpacker import PkgPayloadUnpacker
from tests.archive_builders import odc, payload_cpio, pbzx

# autopkglib exposes the processor class under the module's name, so a dotted patch() target such as
# "autopkglib.PkgPayloadUnpacker.is_mac" resolves to the class on Python 3.10. Patch the module object instead.
_mod = sys.modules[PkgPayloadUnpacker.__module__]


def _fake_proc(returncode, stderr=""):
    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate.return_value = ("", stderr)
    return proc


class TestPkgPayloadUnpacker(unittest.TestCase):
    """The macOS path (ditto, then aa), exercised with mocks."""

    def setUp(self):
        # these simulate macOS; without this they would take the off-macOS path on a Linux runner
        patcher = patch.object(_mod, "is_mac", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.processor = PkgPayloadUnpacker()
        self.processor.env = {
            "pkg_payload_path": "/tmp/Payload",
            "destination_path": "/tmp/dest",
        }

    def _unpack(self, procs, aa_exists=True):
        """Run unpack_pkg_payload with Popen returning each proc in turn."""
        with (
            patch(
                "os.path.exists",
                side_effect=lambda p: aa_exists if p == "/usr/bin/aa" else True,
            ),
            patch("subprocess.Popen", side_effect=procs),
            patch.object(self.processor, "output"),
        ):
            self.processor.unpack_pkg_payload()

    def test_both_extractors_failing_reports_both_errors(self):
        """The ditto diagnostic must survive the aa fallback also failing —
        otherwise the more informative of the two errors is discarded."""
        with self.assertRaises(ProcessorError) as err:
            self._unpack(
                [
                    _fake_proc(1, "ditto: Invalid argument"),
                    _fake_proc(1, "aa: unrecognized archive"),
                ]
            )

        message = str(err.exception)
        self.assertIn("ditto: Invalid argument", message)
        self.assertIn("aa: unrecognized archive", message)

    def test_ditto_failure_alone_is_reported_when_aa_is_absent(self):
        with self.assertRaises(ProcessorError) as err:
            self._unpack([_fake_proc(1, "ditto: Invalid argument")], aa_exists=False)

        self.assertIn("ditto: Invalid argument", str(err.exception))

    def test_aa_success_clears_the_ditto_error(self):
        """A successful fallback must not surface ditto's failure as an error."""
        self._unpack([_fake_proc(1, "ditto: Invalid argument"), _fake_proc(0)])

    def test_unrunnable_ditto_does_not_raise_unbound_local_error(self):
        """When ditto can't be executed at all there is no proc to inspect."""
        with (
            patch("os.path.exists", return_value=False),
            # exists() False sends the processor down the mkdir path; don't let
            # it touch the real filesystem.
            patch("os.makedirs"),
            patch("subprocess.Popen", side_effect=OSError(2, "No such file")),
            patch.object(self.processor, "output"),
        ):
            with self.assertRaises(ProcessorError) as err:
                self.processor.unpack_pkg_payload()

        self.assertIn("ditto execution failed", str(err.exception))


class TestPkgPayloadUnpackerWithoutMacTools(unittest.TestCase):
    """Off macOS the payload is read directly: no ditto, no aa."""

    def setUp(self):
        patcher = patch.object(_mod, "is_mac", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.processor = PkgPayloadUnpacker()
        self.processor.env = {
            "pkg_payload_path": os.path.join(self.tmp, "Payload"),
            "destination_path": os.path.join(self.tmp, "dest"),
        }

    def _payload(self, blob):
        with open(self.processor.env["pkg_payload_path"], "wb") as fh:
            fh.write(blob)

    def test_unpacks_a_pbzx_payload_without_running_ditto(self):
        self._payload(pbzx(payload_cpio()))
        with patch("subprocess.Popen") as popen, patch.object(self.processor, "output"):
            self.processor.unpack_pkg_payload()
        popen.assert_not_called()
        run = os.path.join(self.tmp, "dest", "Applications", "Foo.app", "run")
        with open(run, "rb") as fh:
            self.assertEqual(fh.read(), b"#!/bin/sh\necho hi\n")
        if sys.platform != "win32":  # Windows does not keep POSIX mode bits
            self.assertEqual(
                stat.S_IMODE(os.stat(run).st_mode), 0o755
            )  # setuid dropped

    def _run_with_stale_file(self, **env):
        dest = self.processor.env["destination_path"]
        os.makedirs(dest)
        stale = os.path.join(dest, "stale")
        with open(stale, "w") as fh:
            fh.write("old")
        self.processor.env.update(env)
        self._payload(payload_cpio())
        with patch.object(self.processor, "output"):
            self.processor.unpack_pkg_payload()
        return stale

    def test_purge_destination_is_honoured(self):
        self.assertFalse(
            os.path.exists(self._run_with_stale_file(purge_destination=True))
        )

    def test_without_purge_destination_existing_files_are_kept(self):
        self.assertTrue(os.path.exists(self._run_with_stale_file()))

    def test_a_payload_that_cannot_be_read_is_a_processor_error(self):
        self._payload(b"AA01" + b"\0" * 64)  # Apple Archive: not supported here
        with patch.object(self.processor, "output"):
            with self.assertRaisesRegex(ProcessorError, "Apple Archive"):
                self.processor.unpack_pkg_payload()

    def test_a_path_that_escapes_the_destination_is_refused(self):
        self._payload(odc([("../escape", stat.S_IFREG | 0o644, b"x")]))
        with patch.object(self.processor, "output"):
            with self.assertRaises(ProcessorError):
                self.processor.unpack_pkg_payload()
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "escape")))


if __name__ == "__main__":
    unittest.main()
