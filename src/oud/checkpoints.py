"""Validation checkpoints. No table moves to the next stage until it passes the current checkpoint."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Dict, List


@dataclass
class Check:
    name: str
    passed: bool
    detail: str
    severity: str = "error"   # error: blocks the stage; warning/info: reported only

    @property
    def status(self) -> str:
        if self.passed:
            return "PASS"
        return "FAIL" if self.severity == "error" else "WARN"


@dataclass
class CheckpointResult:
    number: int
    name: str
    entity: str
    checks: List[Check] = field(default_factory=list)
    at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def add(self, name: str, passed: bool, detail: str, severity: str = "error") -> "CheckpointResult":
        self.checks.append(Check(name, bool(passed), detail, severity))
        return self

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks if c.severity == "error")

    @property
    def failures(self) -> List[Check]:
        return [c for c in self.checks if not c.passed and c.severity == "error"]

    @property
    def warnings(self) -> List[Check]:
        return [c for c in self.checks if not c.passed and c.severity != "error"]

    def summary(self) -> str:
        head = f"Checkpoint {self.number} ({self.name}) - {self.entity}: {'PASSED' if self.passed else 'FAILED'}"
        lines = [head] + [f"  [{c.status}] {c.name}: {c.detail}" for c in self.checks]
        return "\n".join(lines)

    def to_rows(self) -> List[dict]:
        return [{"checkpoint": f"{self.number}. {self.name}", "entity": self.entity, "check": c.name,
                 "status": c.status, "detail": c.detail, "at": self.at} for c in self.checks]

    def __str__(self) -> str:
        return self.summary()


def held_labels(held: Dict[str, CheckpointResult]) -> List[str]:
    """'Customer (checkpoint 1)' for every table that was held back."""
    return [f"{cp.entity.split(' -> ')[0]} (checkpoint {cp.number})" for cp in held.values()]


class CheckpointError(Exception):
    """Raised when a stage is attempted before its checkpoint has passed."""

    def __init__(self, result: CheckpointResult):
        self.result = result
        super().__init__(result.summary())
