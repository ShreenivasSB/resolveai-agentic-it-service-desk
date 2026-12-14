"""Incident-local admission limits shared with LangGraph workers."""

from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock
from time import monotonic


@dataclass
class EvaluationBudget:
    requests: int
    tools: int
    tokens: int
    seconds: float

    def __post_init__(self):
        self.deadline = monotonic() + self.seconds
        self.lock = Lock()
        self.exhausted = False

    def admit(self, kind, reserve=0):
        with self.lock:
            if monotonic() >= self.deadline or getattr(self, kind) <= 0 or (reserve and self.tokens < reserve):
                self.exhausted = True
                return False
            setattr(self, kind, getattr(self, kind) - 1)
            if reserve:
                self.tokens -= reserve
            return True

    def refund(self, reserved, observed):
        with self.lock:
            self.tokens += reserved - observed


active_budget: ContextVar[EvaluationBudget | None] = ContextVar("resolveai_evaluation_budget", default=None)
