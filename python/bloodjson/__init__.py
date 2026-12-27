"""Decode one JSON document into ordinary Python objects."""
from json import JSONDecodeError

from ._native import clear_key_cache, loads

__version__ = "0.2.0"
__all__ = ["loads", "load", "clear_key_cache", "JSONDecodeError"]


def load(fp):
    """Read a text or binary file to EOF and decode a single JSON value."""
    return loads(fp.read())
