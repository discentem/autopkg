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

"""Builders for small archives (cpio, pbzx) so the linuxpkgtools tests need no binary fixtures."""

import io
import lzma
import stat
import struct


def newc(entries):
    """entries: list of (name, mode, data_bytes, nlink=1, ino)"""
    out = io.BytesIO()
    ino = 1
    for e in entries:
        name, mode, data = e[0], e[1], e[2]
        nlink = e[3] if len(e) > 3 else 1
        i = e[4] if len(e) > 4 else ino
        ino += 1
        nb = name.encode() + b"\0"
        hdr = b"070701" + b"".join(
            b"%08x" % v
            for v in (i, mode, 0, 0, nlink, 0, len(data), 0, 0, 0, 0, len(nb), 0)
        )
        out.write(hdr + nb)
        out.write(b"\0" * ((-(110 + len(nb))) % 4))
        out.write(data)
        out.write(b"\0" * ((-len(data)) % 4))
    nb = b"TRAILER!!!\0"
    out.write(
        b"070701"
        + b"".join(b"%08x" % v for v in (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, len(nb), 0))
        + nb
    )
    out.write(b"\0" * ((-(110 + len(nb))) % 4))
    return out.getvalue()


def odc(entries):
    out = io.BytesIO()
    for name, mode, data in entries + [("TRAILER!!!", 0, b"")]:
        nb = name.encode() + b"\0"
        out.write(
            b"070707"
            + b"%06o%06o%06o%06o%06o%06o%06o%011o%06o%011o"
            % (0, 1, mode, 0, 0, 1, 0, 0, len(nb), len(data))
            + nb
            + data
        )
    return out.getvalue()


def pbzx(raw, chunk=64, compress=True):
    out = io.BytesIO()
    out.write(b"pbzx")
    out.write(struct.pack(">Q", chunk))
    for i in range(0, max(len(raw), 1), chunk):
        piece = raw[i : i + chunk]
        if compress:
            c = lzma.compress(piece, format=lzma.FORMAT_XZ)
            out.write(struct.pack(">QQ", len(piece), len(c)) + c)
        else:
            out.write(struct.pack(">QQ", len(piece), len(piece)) + piece)
    return out.getvalue()


def payload_cpio():
    return newc(
        [
            (".", stat.S_IFDIR | 0o755, b""),
            ("./Applications", stat.S_IFDIR | 0o755, b""),
            ("./Applications/Foo.app", stat.S_IFDIR | 0o755, b""),
            (
                "./Applications/Foo.app/run",
                stat.S_IFREG | 0o4755,
                b"#!/bin/sh\necho hi\n",
            ),
            ("./Applications/link", stat.S_IFLNK | 0o777, b"Foo.app/run"),
        ]
    )
