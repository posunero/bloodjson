"""Common parser selection for the timing and conformance reports."""
import importlib
import sys
from importlib.metadata import version
from platform import python_version


def parser_version(name):
    name = name.removesuffix("-reuse")
    if name == "simdjson":
        return version("pysimdjson")
    if name == "json":
        return python_version()
    return getattr(sys.modules[name], "__version__", None)


def parsers(selected=None):
    available = {}
    names = selected or ["bloodjson", "json", "simplejson", "ujson", "orjson", "rapidjson",
                         "msgspec", "simdjson"]
    for name in names:
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if selected or name in ("json", "bloodjson") or exc.name != name:
                raise
            print(f"Skipping unavailable {name}", file=sys.stderr)
            continue
        available[name] = mod.json.decode if name == "msgspec" else mod.loads
    return available
