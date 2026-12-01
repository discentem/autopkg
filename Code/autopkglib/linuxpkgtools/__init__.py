"""Pure-Python (standard library only) replacements for macOS package tools, used where those tools are missing.

Used by the processors only when they are not running on macOS (see ``autopkglib.is_mac``).
"""
from .expand import expand_flat_pkg
from .payload import PayloadError, extract_payload, open_payload
from .xar import XarArchive, XarError

__all__ = [
    "PayloadError",
    "XarArchive",
    "XarError",
    "expand_flat_pkg",
    "extract_payload",
    "open_payload",
]
