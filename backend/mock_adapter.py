"""Deterministic, side-effect-free provider for the local demo."""

from contextlib import contextmanager
from math import isfinite
from time import monotonic

from backend.demo_types import DemoCandidate, Example
from backend.provider import Proposal, ProviderResult, ProviderTimeout, Review, Usage

DEMO_MODE = "demo"
MOCK_USAGE = Usage(calls=1, input_tokens=0, output_tokens=0, cost_usd=0.0)
COVERAGE_TASK = "demo-add-double-coverage"
BUG_TASK = "demo-fix-adult-boundary"
DEMO_TASKS = {"coverage": COVERAGE_TASK, "bug": BUG_TASK}


@contextmanager
def _within_timeout(seconds: float):
    if not isfinite(seconds):
        raise ValueError("provider timeout must be finite")
    if seconds <= 0:
        raise ProviderTimeout("provider deadline reached")
    started = monotonic()
    yield
    if monotonic() - started >= seconds:
        raise ProviderTimeout("provider deadline reached")


class MockAdapter:
    def propose(
        self, agent_id: str, goal: str, *, timeout_seconds: float,
    ) -> ProviderResult[Proposal]:
        with _within_timeout(timeout_seconds):
            task_id = DEMO_TASKS[goal]
            criteria = ("Cover double with an example.",) if goal == "coverage" else (
                "Treat age 18 as adult and add a boundary example.",
            )
            return ProviderResult(Proposal(task_id, task_id, criteria), MOCK_USAGE)

    def implement(
        self, agent_id: str, task_id: str, base: str, feedback: Review | None,
        *, timeout_seconds: float,
    ) -> ProviderResult[DemoCandidate]:
        with _within_timeout(timeout_seconds):
            if task_id == COVERAGE_TASK:
                candidate = DemoCandidate(base, (Example("double", 3, 6),))
            elif task_id == BUG_TASK:
                examples = (Example("is_adult", 19, True),)
                if feedback is not None and feedback.verdict == "changes_requested":
                    examples += (Example("is_adult", 18, True),)
                candidate = DemoCandidate(base.replace("age > 18", "age >= 18"), examples)
            else:
                raise ValueError("unknown demo task")
            return ProviderResult(candidate, MOCK_USAGE)

    def review(
        self, agent_id: str, task_id: str, candidate: DemoCandidate,
        *, timeout_seconds: float,
    ) -> ProviderResult[Review]:
        with _within_timeout(timeout_seconds):
            required = {
                COVERAGE_TASK: Example("double", 3, 6),
                BUG_TASK: Example("is_adult", 18, True),
            }[task_id]
            if required not in candidate.examples:
                return ProviderResult(Review("changes_requested", "Required example missing"), MOCK_USAGE)
            return ProviderResult(Review("approved", "Required example present"), MOCK_USAGE)
