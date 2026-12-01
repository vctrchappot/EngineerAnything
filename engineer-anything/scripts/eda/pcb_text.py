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


def renumber_uuids(path, namespace="engineer-anything"):
    """Replace every `(uuid "...")` with uuid5(namespace, ordinal) in file order (deterministic boards).

    pcbnew assigns random KIIDs, which changes item order in Specctra exports and therefore the
    autorouter's result. Footprint `(path ...)` links to the schematic are not uuid tokens and are kept.
    """
    import uuid as _uuid
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    ns = _uuid.uuid5(_uuid.NAMESPACE_URL, namespace)
    counter = iter(range(10 ** 9))
    text = _UUID.sub(lambda m: f'(uuid "{_uuid.uuid5(ns, str(next(counter)))}")', text)
    path.write_text(text, encoding="utf-8")


def _dsn_children(text, start):
    """(child_start, child_end) spans of the direct children of the node opening at text[start]."""
    spans, depth, i, child = [], 0, start, None
    while True:
        c = text[i]
        if text.startswith('(string_quote "', i):
            i = text.index(")", i) + 1
            continue
        if c == '"':
            i = text.index('"', i + 1) + 1
            continue
        if c == "(":
            depth += 1
            if depth == 2:
                child = i
        elif c == ")":
            if depth == 2:
                spans.append((child, i + 1))
            depth -= 1
            if depth == 0:
                return spans, i + 1
        i += 1


def permute_dsn(text, seed):
    """Deterministically reorder the `(component` entries of `(placement` and the `(net` entries of
    `(network` in a Specctra DSN. Routing semantics are unchanged; Freerouting's item order is not."""
    import random
    rng = random.Random(seed)
    for section, head in (("(placement", "(component"), ("(network", "(net ")):
        s = text.index(section)
        spans, _ = _dsn_children(text, s)
        idx = [k for k, (a, b) in enumerate(spans) if text.startswith(head, a)]
        if len(idx) < 2:
            continue
        chosen = [spans[k] for k in idx]
        bodies = [text[a:b] for a, b in chosen]
        rng.shuffle(bodies)
        for (a, b), body in sorted(zip(chosen, bodies), key=lambda t: -t[0][0]):
            text = text[:a] + body + text[b:]
    return text


_REF = re.compile(r'\(property "Reference" "([^"]*)"')


def canonicalize(path, namespace="engineer-anything"):
    """Deterministic .kicad_pcb: footprints sorted by reference, tracks/vias/zones/drawings sorted by
    their uuid-free text (each kind stays in its own slots), then UUIDs renumbered in file order.

    KiCad saves items in KIID order and pcbnew assigns random KIIDs, so without this the same design
    produces a different file -- and a different Specctra item order -- on every run.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    nodes = list(_top_level_nodes(text))
    groups = {}
    for k, (s, e, head, body) in enumerate(nodes):
        groups.setdefault(head, []).append(k)

    def key(k):
        s, e, head, body = nodes[k]
        if head == "footprint":
            m = _REF.search(body)
            return (m.group(1) if m else "", _UUID.sub("", body))
        return ("", _UUID.sub("", body))

    order = list(range(len(nodes)))
    for head, ks in groups.items():
        if head in ("footprint", "segment", "via", "arc", "zone", "gr_line", "gr_arc", "gr_circle", "gr_poly", "gr_rect"):
            for slot, k in zip(ks, sorted(ks, key=key)):
                order[slot] = k
    pieces, last = [], 0
    for slot, (s, e, head, body) in enumerate(nodes):
        pieces.append(text[last:s])
        ns, ne, _, _ = nodes[order[slot]]
        pieces.append(text[ns:ne])
        last = e
    pieces.append(text[last:])
    path.write_text("".join(pieces), encoding="utf-8")
    renumber_uuids(path, namespace)
