"""Pure-Python (standard library only) replacements for macOS package tools, used where those tools are missing.

Used by the processors only when they are not running on macOS (see ``autopkglib.is_mac``).
"""
from .payload import PayloadError, extract_payload, open_payload

__all__ = ["PayloadError", "extract_payload", "open_payload"]
