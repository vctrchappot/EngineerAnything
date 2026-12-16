"""Small check-collection helper. A grader returns Report.to_dict()."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Check:
    id: str
    passed: bool
    weight: float
    group: str
    detail: str = ""


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    measured: dict = field(default_factory=dict)

    def add(self, cid: str, passed: bool, weight: float = 1.0, group: str = "spec", detail: str = "") -> bool:
        self.checks.append(Check(cid, bool(passed), weight, group, str(detail)))
        return bool(passed)

    def guard(self, cid: str, fn, weight: float = 1.0, group: str = "spec"):
        """Run fn() -> (passed, detail); an exception counts as a failed check."""
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"error: {type(exc).__name__}: {exc}"
        return self.add(cid, ok, weight, group, detail)

    def to_dict(self) -> dict:
        total = sum(c.weight for c in self.checks) or 1.0
        got = sum(c.weight for c in self.checks if c.passed)
        groups: dict[str, dict] = {}
        for c in self.checks:
            g = groups.setdefault(c.group, {"passed": 0.0, "total": 0.0})
            g["total"] += c.weight
            g["passed"] += c.weight if c.passed else 0.0
        return {
            "score": round(got / total, 4),
            "all_passed": all(c.passed for c in self.checks),
            "groups": {k: round(v["passed"] / v["total"], 4) for k, v in groups.items()},
            "checks": [c.__dict__ for c in self.checks],
            "measured": self.measured,
        }


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def text_of(path: Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
