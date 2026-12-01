"""Minimal, dependency-free KiCad S-expression reader/writer (lists of str atoms)."""
import re

_TOKEN = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()"]+')


def parse(text):
    """Parse one KiCad S-expression document into nested Python lists of string atoms.

    Quoted strings keep their quotes so they round-trip unchanged through dump().
    """
    stack, cur = [], []
    for tok in _TOKEN.findall(text):
        if tok == "(":
            stack.append(cur)
            cur = []
        elif tok == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        else:
            cur.append(tok)
    if stack:
        raise ValueError("unbalanced S-expression")
    return cur[0] if len(cur) == 1 else cur


def dump(node):
    if isinstance(node, list):
        return "(" + " ".join(dump(n) for n in node) + ")"
    return node


def unq(atom):
    return atom[1:-1].replace('\\"', '"') if atom.startswith('"') else atom


def q(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def children(node, head):
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def child(node, head):
    found = children(node, head)
    return found[0] if found else None
