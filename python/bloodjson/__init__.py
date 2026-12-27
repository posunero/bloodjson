"""Decode one JSON document into ordinary Python objects."""
from json import JSONDecodeError

from ._native import loads

__version__ = "0.1.0"
__all__ = ["loads", "load", "JSONDecodeError"]


def load(fp):
    """Read a text or binary file to EOF and decode a single JSON value."""
    return loads(fp.read())
