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

"""Helpers for tests that compare the non-macOS readers with the real macOS tools.

These tests build a package with pkgbuild, which only exists on macOS, and skip
everywhere else.
"""

import os
import shutil
import stat
import subprocess
import sys
import unittest

ON_MAC = sys.platform == "darwin" and shutil.which("pkgbuild") is not None
needs_macos = unittest.skipUnless(ON_MAC, "needs macOS (pkgbuild, pkgutil, ditto)")


def make_root(root: str) -> None:
    """A small payload tree: a nested file, an executable, an empty file, a symlink."""
    os.makedirs(os.path.join(root, "Applications", "Foo.app", "Contents", "MacOS"))
    with open(
        os.path.join(root, "Applications", "Foo.app", "Contents", "Info.plist"), "w"
    ) as fh:
        fh.write("<plist/>\n")
    run = os.path.join(root, "Applications", "Foo.app", "Contents", "MacOS", "Foo")
    with open(run, "w") as fh:
        fh.write("#!/bin/sh\necho hi\n")
    os.chmod(run, 0o755)
    open(os.path.join(root, "Applications", "empty"), "w").close()
    os.symlink("Foo.app/Contents/MacOS/Foo", os.path.join(root, "Applications", "link"))


def build_pkg(root: str, pkg: str) -> None:
    """Build a flat component package from root with the real pkgbuild."""
    subprocess.run(
        [
            "pkgbuild",
            "--root",
            root,
            "--identifier",
            "org.example.foo",
            "--version",
            "1.0",
            pkg,
        ],
        check=True,
        capture_output=True,
    )


def snapshot(top: str) -> dict:
    """Map each relative path to (kind, mode bits, content or link target)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(top):
        for name in dirnames + filenames:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, top)
            st = os.lstat(path)
            mode = stat.S_IMODE(st.st_mode) & 0o777
            if stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", os.readlink(path))
            elif stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", mode)
            else:
                with open(path, "rb") as fh:
                    out[rel] = ("file", mode, fh.read())
    return out
