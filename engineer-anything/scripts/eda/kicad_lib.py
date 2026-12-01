"""Read symbols (with inherited 'extends' resolved) and pin geometry from installed KiCad libraries."""
import copy
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sexpr import child, children, parse, q, unq  # noqa: E402

SYMBOL_DIRS = [Path(p) for p in os.environ.get("KICAD_SYMBOL_DIR", "/usr/share/kicad/symbols").split(os.pathsep)]


@lru_cache(maxsize=None)
def _library(lib):
    for d in SYMBOL_DIRS:
        f = d / f"{lib}.kicad_sym"
        if f.exists():
            return parse(f.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"KiCad symbol library {lib!r} not found in {SYMBOL_DIRS}")


def _raw_symbol(lib, name):
    for s in children(_library(lib), "symbol"):
        if unq(s[1]) == name:
            return s
    raise KeyError(f"{lib}:{name} not found")


def load_symbol(lib_id):
    """Return a self-contained symbol definition named 'lib:name' with any 'extends' flattened."""
    lib, name = lib_id.split(":", 1)
    sym = copy.deepcopy(_raw_symbol(lib, name))
    ext = child(sym, "extends")
    if ext is not None:
        parent = copy.deepcopy(_raw_symbol(lib, unq(ext[1])))
        pname = unq(parent[1])
        # child properties override the parent's; graphics/pins (sub-symbols) come from the parent
        props = {unq(p[1]): p for p in children(sym, "property")}
        merged = [parent[0], q(name)]
        for item in parent[2:]:
            if isinstance(item, list) and item[0] == "property" and unq(item[1]) in props:
                merged.append(props.pop(unq(item[1])))
            elif isinstance(item, list) and item[0] == "symbol":
                item[1] = q(unq(item[1]).replace(pname, name, 1))
                merged.append(item)
            else:
                merged.append(item)
        merged.extend(props.values())
        sym = merged
    sym[1] = q(lib_id)
    return sym


def pins(symbol, unit=None):
    """Pins as dicts: number, name, type, x, y (symbol coords, Y up), angle, unit."""
    out = []
    for sub in children(symbol, "symbol"):
        sub_name = unq(sub[1])
        sub_unit = int(sub_name.rsplit("_", 2)[-2])
        if unit not in (None, 0) and sub_unit not in (0, unit):
            continue
        for p in children(sub, "pin"):
            at = child(p, "at")
            out.append({
                "number": unq(child(p, "number")[1]),
                "name": unq(child(p, "name")[1]),
                "type": p[1],
                "hidden": any(isinstance(x, list) and x[0] == "hide" for x in p) or "hide" in p,
                "x": float(at[1]), "y": float(at[2]), "angle": float(at[3]) if len(at) > 3 else 0.0,
                "unit": sub_unit,
            })
    return out


def property_value(symbol, key):
    for p in children(symbol, "property"):
        if unq(p[1]) == key:
            return unq(p[2])
    return None


if __name__ == "__main__":
    for lib_id in sys.argv[1:]:
        s = load_symbol(lib_id)
        print(json.dumps({"lib_id": lib_id, "footprint": property_value(s, "Footprint"),
                          "datasheet": property_value(s, "Datasheet"),
                          "pins": sorted(((p["number"], p["name"], p["type"]) for p in pins(s)),
                                         key=lambda t: (len(t[0]), t[0]))}))
