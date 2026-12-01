"""Text-level edits of .kicad_pcb files that keep every untouched byte identical.

Used where pcbnew's SWIG bindings are unreliable (KiCad 9.0.2: removing tracks from Python can leave
BOARD.Tracks() non-iterable). Only top-level (depth-1) nodes are considered.
"""
import re
from pathlib import Path

_UUID = re.compile(r'\(uuid "([0-9a-fA-F-]+)"\)')


def _top_level_nodes(text):
    """Yield (start, end, head) for each depth-1 node; end is exclusive and includes the newline."""
    depth, i, n = 0, 0, len(text)
    start = None
    while i < n:
        c = text[i]
        if c == '"':  # skip quoted strings (may contain parens)
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c == "(":
            depth += 1
            if depth == 2:
                start = i
        elif c == ")":
            if depth == 2 and start is not None:
                end = i + 1
                line_start = text.rfind("\n", 0, start) + 1
                if text[line_start:start].strip() == "":
                    start_eff = line_start
                    end_eff = end + 1 if end < n and text[end] == "\n" else end
                else:
                    start_eff, end_eff = start, end
                head = re.match(r"\((\w+)", text[start:start + 40]).group(1)
                yield start_eff, end_eff, head, text[start:end]
                start = None
            depth -= 1
        i += 1


def remove_by_uuid(path, uuids, heads=("via", "segment", "arc")):
    """Remove top-level nodes of the given kinds whose own uuid is in `uuids`. Returns count removed."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    uuids = set(uuids)
    cuts = []
    for s, e, head, body in _top_level_nodes(text):
        if head in heads:
            m = _UUID.findall(body)
            if m and m[-1] in uuids:
                cuts.append((s, e))
    for s, e in reversed(cuts):
        text = text[:s] + text[e:]
    path.write_text(text, encoding="utf-8")
    return len(cuts)


def count(path, heads=("segment", "via", "arc")):
    text = Path(path).read_text(encoding="utf-8")
    out = dict.fromkeys(heads, 0)
    for _, _, head, _ in _top_level_nodes(text):
        if head in out:
            out[head] += 1
    return out


_WIDTH = re.compile(r"\(width ([0-9.]+)\)")


def widen_tracks(path, min_width_mm, heads=("segment", "arc")):
    """Raise every track narrower than `min_width_mm` to that width (router neck-downs at pads).

    Returns the number of tracks changed. Clearance is NOT re-checked here; run DRC afterwards.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    edits = []
    for s, e, head, body in _top_level_nodes(text):
        if head in heads:
            m = _WIDTH.search(body)
            if m and float(m.group(1)) < min_width_mm - 1e-9:
                edits.append((s + (text[s:e].index(body)) + m.start(1), s + text[s:e].index(body) + m.end(1)))
    for a, b in reversed(edits):
        text = text[:a] + f"{min_width_mm:g}" + text[b:]
    path.write_text(text, encoding="utf-8")
    return len(edits)
