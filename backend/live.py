"""Run the three live Gemini roles and record session-separation evidence."""

from datetime import UTC, datetime
from hashlib import sha256
import json
from uuid import uuid4

from backend.demo import BRANCH, REPOSITORY, ROOT, SOURCE_PATH, usage_payload
from backend.event_store import EventStore
from backend.events import EventDraft, EventType, JsonValue
from backend.execution_control import ExecutionControl
from backend.gemini_adapter import GEMINI_MODELS, GeminiAdapter, GeminiSession, review_input
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.provider import ProviderResult
from backend.state_machine import OrganizationState

LIVE_MODE = "live"
PROJECT = "local-live"
GOAL = "Fix the age eligibility boundary in eligibility.py so that age 18 is eligible."


def run_live_sessions(store: EventStore, policy: PolicyConfig) -> dict[str, JsonValue]:
    """Exercise the role handoffs on the local fixture without executing the patch."""
    if policy.mode != LIVE_MODE or policy.max_agents < 3:
        raise PolicyDenied("session validation requires live mode and three allowed agents")
    operation = Operation(REPOSITORY, BRANCH, "provider_call")
    policy.authorize(PROJECT, operation, root=ROOT)
    policy.authorize(PROJECT, Operation(REPOSITORY, BRANCH, "read_file", (SOURCE_PATH,)), root=ROOT)
    base = (ROOT / SOURCE_PATH).read_text(encoding="utf-8")

    with store._atomic_write() as db:
        project = db.execute(
            "SELECT repo_ref, default_branch FROM projects WHERE project_id = ?", (PROJECT,),
        ).fetchone()
        if project is None:
            store.create_project(
                PROJECT, repo_ref=REPOSITORY, default_branch=BRANCH,
                goal=GOAL, state=OrganizationState.RUNNING,
            )
        elif tuple(project) != (REPOSITORY, BRANCH):
            raise PolicyDenied("existing project does not match the live fixture")

    planner = GeminiSession.open("planner")
    implementer = GeminiSession.open("implementer")
    reviewer = GeminiSession.open("reviewer")
    control = ExecutionControl(store, PROJECT, policy, checkout=ROOT)
    reservation = control.reserve(str(uuid4()), operation, provider_calls=3 * len(GEMINI_MODELS))

    def remaining() -> float:
        return (reservation.deadline - datetime.now(UTC)).total_seconds()

    def record(
        session: GeminiSession, operation: str, result: ProviderResult,
        evidence: dict[str, JsonValue] | None = None,
    ) -> None:
        store.append(EventDraft(
            schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
            type=EventType.TOOL_COMPLETED, project_id=PROJECT, agent_id=session.agent_id,
            run_id=reservation.reservation_id, mode=LIVE_MODE, source="gemini_adapter",
            payload={
                "operation": operation, "provider": "gemini", "model": result.model,
                "session_ref": session.session_ref, "usage": usage_payload(result.usage),
                **(evidence or {}),
            },
        ))

    try:
        plan = GeminiAdapter(planner).propose(planner.agent_id, GOAL, timeout_seconds=remaining())
        record(planner, "propose", plan)
        proposal = plan.value
        patch = GeminiAdapter(implementer).implement(
            implementer.agent_id, proposal.task_id, base, None,
            criteria=proposal.criteria, timeout_seconds=remaining(),
        )
        record(implementer, "implement", patch)
        handoff = review_input(patch.value, proposal.criteria)
        digest = sha256(json.dumps(handoff, ensure_ascii=False, sort_keys=True).encode("utf-8"))
        review = GeminiAdapter(reviewer).review(
            reviewer.agent_id, proposal.task_id, patch.value,
            criteria=proposal.criteria, timeout_seconds=remaining(),
        )
        record(reviewer, "review", review, {
            "input_fields": list(handoff),
            "input_sha256": digest.hexdigest(),
            "verdict": review.value.verdict,
        })
        return {"mode": LIVE_MODE, "run_id": reservation.reservation_id, "verdict": review.value.verdict}
    finally:
        control.release(reservation.reservation_id)
