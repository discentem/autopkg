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

"""Tests for autopkglib.linuxpkgtools: reading pkg Payload archives (cpio inside pbzx/gzip/bzip2/xz) without ditto or aa."""

import bz2
import gzip
import io
import lzma
import os
import stat
import struct
import sys
import tempfile
import unittest

from autopkglib.linuxpkgtools import (
    PayloadError,
    _parallel,
    extract_payload,
    open_payload,
)
from autopkglib.linuxpkgtools.cpio import CpioError, extract_cpio
from tests.archive_builders import newc, odc, payload_cpio, pbzx


def pbzx_stream(chunks):
    """chunks: list of (usize, data) written as-is, so tests can lie about sizes."""
    out = io.BytesIO()
    out.write(b"pbzx")
    out.write(struct.pack(">Q", 1 << 24))
    for usize, data in chunks:
        out.write(struct.pack(">QQ", usize, len(data)))
        out.write(data)
    return out.getvalue()


def read_all(blob):
    s = open_payload(io.BytesIO(blob))
    try:
        return s.read()
    finally:
        s.close()


class WithThreads:
    """Run the body with LINUXPKGTOOLS_THREADS set, restoring the environment and the shared pool afterwards."""

    def __init__(self, n):
        self.n = str(n)

    def __enter__(self):
        self.old = os.environ.get("LINUXPKGTOOLS_THREADS")
        os.environ["LINUXPKGTOOLS_THREADS"] = self.n
        _parallel._pool = None

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop("LINUXPKGTOOLS_THREADS", None)
        else:
            os.environ["LINUXPKGTOOLS_THREADS"] = self.old
        _parallel._pool = None


class TestCpio(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.d = self._t.name

    def w(self, name, data):
        p = os.path.join(self.d, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def test_cpio_newc_and_odc(self):
        for blob in (payload_cpio(),):
            out = os.path.join(self.d, "o1")
            extract_cpio(io.BytesIO(blob), out)
            run = os.path.join(out, "Applications/Foo.app/run")
            self.assertEqual(open(run, "rb").read(), b"#!/bin/sh\necho hi\n")
            if sys.platform != "win32":  # Windows does not keep POSIX mode bits
                self.assertEqual(
                    stat.S_IMODE(os.stat(run).st_mode), 0o755
                )  # setuid dropped
            self.assertEqual(
                os.readlink(os.path.join(out, "Applications/link")), "Foo.app/run"
            )
        o = os.path.join(self.d, "o2")
        extract_cpio(
            io.BytesIO(
                odc(
                    [
                        ("a", stat.S_IFREG | 0o600, b"x"),
                        ("d", stat.S_IFDIR | 0o755, b""),
                    ]
                )
            ),
            o,
        )
        self.assertEqual(open(os.path.join(o, "a"), "rb").read(), b"x")

    def test_cpio_hardlink(self):
        blob = newc(
            [
                ("a", stat.S_IFREG | 0o644, b"data", 2, 7),
                ("b", stat.S_IFREG | 0o644, b"", 2, 7),
            ]
        )
        o = os.path.join(self.d, "h")
        extract_cpio(io.BytesIO(blob), o)
        self.assertEqual(open(os.path.join(o, "b"), "rb").read(), b"data")

    def test_cpio_traversal_rejected(self):
        blob = newc([("../evil", stat.S_IFREG | 0o644, b"x")])
        with self.assertRaises(ValueError):
            extract_cpio(io.BytesIO(blob), os.path.join(self.d, "t"))
        self.assertFalse(os.path.exists(os.path.join(self.d, "evil")))

    def test_cpio_no_write_through_symlink(self):
        outside = os.path.join(self.d, "outside")
        os.mkdir(outside)
        blob = newc(
            [
                ("l", stat.S_IFLNK | 0o777, outside.encode()),
                ("l/pwn", stat.S_IFREG | 0o644, b"x"),
            ]
        )
        with self.assertRaises(CpioError):
            extract_cpio(io.BytesIO(blob), os.path.join(self.d, "t"))
        self.assertEqual(os.listdir(outside), [])

    def test_payload_wrappers(self):
        raw = payload_cpio()

        variants = {
            "gz": gzip.compress(raw),
            "bz": bz2.compress(raw),
            "xz": lzma.compress(raw),
            "pbzx": pbzx(raw),
            "pbzx_raw": pbzx(raw, compress=False),
            "bare": raw,
        }
        for k, blob in variants.items():
            o = os.path.join(self.d, k)
            extract_payload(self.w(k + ".bin", blob), o)
            self.assertTrue(
                os.path.exists(os.path.join(o, "Applications/Foo.app/run")), k
            )

    def test_payload_apple_archive_clear_error(self):
        with self.assertRaisesRegex(PayloadError, "Apple Archive"):
            extract_payload(
                self.w("aa", b"AA01" + b"\0" * 64), os.path.join(self.d, "x")
            )


class TestPbzx(unittest.TestCase):
    def test_serial_and_parallel_give_the_same_bytes_in_order(self):
        raws = [
            os.urandom(300000) + bytes([i]) * 70000 for i in range(20)
        ]  # 20 chunks, more than any pool window
        blob = pbzx_stream([(len(r), lzma.compress(r)) for r in raws])
        want = b"".join(raws)
        for n in (1, 2, 8):
            with WithThreads(n):
                self.assertEqual(read_all(blob), want, f"threads={n}")

    def test_raw_and_xz_chunks_can_be_mixed(self):
        a, b, c = os.urandom(5000), b"x" * 90000, os.urandom(7000)
        blob = pbzx_stream([(len(a), a), (len(b), lzma.compress(b)), (len(c), c)])
        for n in (1, 4):
            with WithThreads(n):
                self.assertEqual(read_all(blob), a + b + c)

    def test_small_reads_do_not_depend_on_chunk_boundaries(self):
        raws = [bytes(range(256)) * 400 for _ in range(5)]
        blob = pbzx_stream([(len(r), lzma.compress(r)) for r in raws])
        with WithThreads(4):
            s = open_payload(io.BytesIO(blob))
            got = bytearray()
            while True:
                piece = s.read(777)  # not a divisor of the chunk size
                if not piece:
                    break
                got += piece
        self.assertEqual(bytes(got), b"".join(raws))

    def test_declared_size_must_match(self):
        raw = os.urandom(10000)
        for lie in (len(raw) - 1, len(raw) + 1):
            blob = pbzx_stream([(lie, lzma.compress(raw))])
            for n in (1, 4):
                with WithThreads(n), self.assertRaises(PayloadError):
                    read_all(blob)

    def test_a_chunk_that_expands_far_past_its_declared_size_is_refused_not_buffered(
        self,
    ):
        bomb = lzma.compress(b"\0" * (64 << 20))  # tiny on disk, 64 MiB when expanded
        blob = pbzx_stream([(1000, bomb)])
        with WithThreads(2), self.assertRaises(PayloadError):
            read_all(blob)

    def test_corrupt_and_unrecognised_chunks_are_errors(self):
        good = lzma.compress(os.urandom(4000))
        blob = pbzx_stream([(4000, good[:-20] + b"\xff" * 20)])
        with WithThreads(2), self.assertRaises(PayloadError):
            read_all(blob)
        with WithThreads(2), self.assertRaises(PayloadError):
            read_all(pbzx_stream([(10, b"not xz at all, and not the declared size")]))
        with WithThreads(2), self.assertRaises(PayloadError):
            read_all(pbzx_stream([(1 << 40, b"x")]))  # implausible declared size

    def test_truncated_stream(self):
        raw = os.urandom(50000)
        blob = pbzx_stream([(len(raw), lzma.compress(raw))])
        for cut in (len(blob) - 5, 20, 14):
            with WithThreads(2), self.assertRaises(PayloadError):
                read_all(blob[:cut])


if __name__ == "__main__":
    unittest.main()
