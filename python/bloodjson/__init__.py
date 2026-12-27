"""Decode one JSON document into ordinary Python objects."""
from json import JSONDecodeError
from struct import Struct as _Struct

from ._native import _extract, clear_key_cache, loads

__version__ = "0.4.0"
__all__ = ["loads", "load", "extract", "clear_key_cache", "JSONDecodeError"]
_step = _Struct("<BQ").pack


def load(fp):
    """Read a text or binary file to EOF and decode a single JSON value."""
    return loads(fp.read())


def extract(data, path, /):
    """Validate a document and return one fully decoded JSON value.

    A path is a list or tuple of string keys and nonnegative integer
    indices. Empty paths select the root. Missing keys, out-of-range
    indices and attempts to navigate a scalar raise LookupError.
    """
    if not isinstance(path, (tuple, list)):
        raise TypeError("path must be a tuple or list")
    parts = []
    for item in path:
        if type(item) is str:
            name = item.encode("utf-8", "surrogatepass")
            parts.append(_step(0, len(name)))
            parts.append(name)
        elif type(item) is int:
            if item < 0:
                raise ValueError("path indices must be nonnegative")
            # No byte length supported by the decoder can hold this
            # many elements. Still parse the document before reporting it.
            parts.append(_step(1, min(item, 0xFFFFFFFFFFFFFFFF)))
        else:
            raise TypeError("path components must be str or int")
    if not parts:
        return loads(data)
    return _extract(data, b"".join(parts))
