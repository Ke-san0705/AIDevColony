"""Typed provider boundary. Only the trusted runner admits and applies results."""

from dataclasses import dataclass
from typing import Literal, Protocol


class ProviderTimeout(TimeoutError):
    """The provider could not complete inside the caller's time budget."""


@dataclass(frozen=True)
class Usage:
    """Counts per operation. None indicates unreported token usage."""

    calls: int
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | Literal["unknown"]


@dataclass(frozen=True)
class Proposal:
    task_id: str
    dedupe_key: str
    criteria: tuple[str, ...]


@dataclass(frozen=True)
class Example:
    function: str
    argument: int
    expected: int | bool


@dataclass(frozen=True)
class Candidate:
    """An in-memory snapshot and proposed test examples for the P1 fixture."""

    source: str
    examples: tuple[Example, ...]


@dataclass(frozen=True)
class Review:
    verdict: Literal["approved", "changes_requested"]
    summary: str


@dataclass(frozen=True)
class ProviderResult[T]:
    value: T
    usage: Usage


class ProviderAdapter(Protocol):
    """Operations accept a finite positive timeout in seconds.

    Adapters must bound execution by that timeout and raise ProviderTimeout
    on expiration. Each request identifies the logical agent independently
    of the provider and model. Returned usage describes the completed call.
    """

    def propose(
        self, agent_id: str, goal: str, *, timeout_seconds: float,
    ) -> ProviderResult[Proposal]: ...

    def implement(
        self, agent_id: str, task_id: str, base: str, feedback: Review | None,
        *, timeout_seconds: float,
    ) -> ProviderResult[Candidate]: ...

    def review(
        self, agent_id: str, task_id: str, candidate: Candidate,
        *, timeout_seconds: float,
    ) -> ProviderResult[Review]: ...
