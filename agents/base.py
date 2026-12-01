"""Common contract every agent follows. Agents never call each other directly; they return
`requests` / `evidence` and the Orchestrator routes them (that is the A2A layer)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class AgentResult:
    data: dict
    summary: str
    status: str = "ok"                       # ok | degraded | insufficient_data
    requests: list = field(default_factory=list)   # [{"to","subject","payload"}]
    evidence: list = field(default_factory=list)   # [{"ref","doc","note"}]


class AgentContext:
    """Read-only view of the case handed to an agent."""

    def __init__(self, app: dict, documents: list[dict], results: dict, policy: dict,
                 trace_fn: Callable[[str], None]):
        self.app = app
        self.documents = documents
        self.results = results          # agent_key -> AgentResult.data (completed agents only)
        self.policy = policy
        self._trace = trace_fn

    def trace(self, message: str) -> None:
        self._trace(message)

    def data(self, agent_key: str) -> dict:
        return self.results.get(agent_key) or {}


class BaseAgent:
    key = "base"
    name = "Base Agent"
    model = ""            # the technique/library shown on the UI as the "AI model"
    description = ""

    def run(self, ctx: AgentContext, **kwargs) -> AgentResult:  # pragma: no cover
        raise NotImplementedError

    @classmethod
    def card(cls) -> dict:
        return {"key": cls.key, "name": cls.name, "model": cls.model, "description": cls.description}
