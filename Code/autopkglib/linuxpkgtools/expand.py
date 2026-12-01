"""Equivalent of `pkgutil --expand` / `xar -x` for flat packages."""
import os
import shutil

from .xar import XarArchive


def expand_flat_pkg(pkg: str, dest: str, skip_payload: bool = False,
                    purge: bool = False) -> None:
    """Expand `pkg` into `dest`.

    Default mimics `pkgutil --expand` (as the real recipes assume: they run PkgPayloadUnpacker on Payload afterwards):
    plain xar extraction, Payload/Scripts stay as archive *files*, which the
    recipe then unpacks with PkgPayloadUnpacker. skip_payload=True mimics
    `xar -x --exclude Payload`.
    pkgutil requires a nonexistent destination; we are laxer but refuse a
    non-empty one unless purge=True.
    """
    if os.path.lexists(dest):
        if purge:
            for e in os.listdir(dest):
                p = os.path.join(dest, e)
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.unlink(p)
        elif os.listdir(dest) and not skip_payload:
            # xar -x (skip_payload) extracts into an existing directory; pkgutil --expand refuses one
            raise FileExistsError(f"destination not empty: {dest}")
    os.makedirs(dest, exist_ok=True)
    with XarArchive(pkg) as x:
        if skip_payload:
            x.extract(dest, exclude=lambda p: p.rsplit("/", 1)[-1] == "Payload")
            return
        x.extract(dest)
