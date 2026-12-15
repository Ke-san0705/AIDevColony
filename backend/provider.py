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
class TestReport:
    """Result of a test command executed by the trusted runner."""

    command: tuple[str, ...]
    exit_code: int


@dataclass(frozen=True)
class Patch:
    """A unified diff and its repository-relative paths.

    The trusted runner attaches test results after applying the diff.
    An empty tuple means no test runs have been reported.
    """

    diff: str
    changed_files: tuple[str, ...]
    test_results: tuple[TestReport, ...] = ()


@dataclass(frozen=True)
class Review:
    verdict: Literal["approved", "changes_requested"]
    summary: str
    recommend_planner: bool = False


@dataclass(frozen=True)
class ProviderResult[T]:
    value: T
    usage: Usage
    model: str | None = None
    provider: str | None = None
    session_ref: str | None = None


class ProviderAdapter(Protocol):
    """Adapter contract v1. Add optional capabilities via separate Protocols.

    Operations accept a finite positive timeout in seconds.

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
    ) -> ProviderResult[Patch]: ...

    def review(
        self, agent_id: str, task_id: str, candidate: Patch,
        *, timeout_seconds: float,
    ) -> ProviderResult[Review]: ...
