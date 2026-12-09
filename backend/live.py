"""Run the three live Gemini roles and record session-separation evidence."""

from datetime import UTC, datetime
from hashlib import sha256
import json
from uuid import uuid4

from backend.demo import BRANCH, REPOSITORY, ROOT, SOURCE_PATH, usage_payload
from backend.event_store import EventStore
from backend.events import Event, EventDraft, EventType, JsonValue
from backend.execution_control import BudgetExceeded, ExecutionControl
from backend.gemini_adapter import GEMINI_MODELS, GeminiAdapter, GeminiSession, review_input
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.provider import ProviderResult, Review
from backend.roles import record_handoff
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
            "SELECT repo_ref, default_branch, goal FROM projects WHERE project_id = ?", (PROJECT,),
        ).fetchone()
        if project is None:
            store.create_project(
                PROJECT, repo_ref=REPOSITORY, default_branch=BRANCH,
                goal=GOAL, state=OrganizationState.RUNNING,
            )
        elif (project["repo_ref"], project["default_branch"]) != (REPOSITORY, BRANCH):
            raise PolicyDenied("existing project does not match the live fixture")
        goal = GOAL if project is None else project["goal"]

    planner = GeminiSession.open("planner")
    implementer = GeminiSession.open("implementer")
    reviewer = GeminiSession.open("reviewer")
    control = ExecutionControl(store, PROJECT, policy, checkout=ROOT)
    # One extra implementation and independent review fit inside the same reservation.
    handoff_calls = 5 * len(GEMINI_MODELS)
    allow_handoff = (
        policy.max_rework_attempts > 0 and handoff_calls <= policy.max_provider_calls_per_tick
    )
    tick_id = str(uuid4())
    try:
        reservation = control.reserve(
            tick_id, operation,
            provider_calls=handoff_calls if allow_handoff else 3 * len(GEMINI_MODELS),
        )
    except BudgetExceeded:
        if not allow_handoff:
            raise
        # Preserve the original three-session run when only its budget remains.
        allow_handoff = False
        reservation = control.reserve(tick_id, operation, provider_calls=3 * len(GEMINI_MODELS))
    run_id = reservation.reservation_id

    def remaining() -> float:
        return (reservation.deadline - datetime.now(UTC)).total_seconds()

    def emit(
        kind: EventType, agent_id: str, payload: dict[str, JsonValue], *, source: str,
    ) -> Event:
        return store.append(EventDraft(
            schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
            type=kind, project_id=PROJECT, agent_id=agent_id,
            task_id=run_id, run_id=run_id, correlation_id=run_id, mode=LIVE_MODE, source=source,
            payload=payload,
        ))

    def record(
        session: GeminiSession, operation: str, result: ProviderResult,
        evidence: dict[str, JsonValue] | None = None,
    ) -> None:
        emit(EventType.TOOL_COMPLETED, session.agent_id, {
            "operation": operation, "provider": "gemini", "model": result.model,
            "session_ref": session.session_ref, "usage": usage_payload(result.usage),
            **(evidence or {}),
        }, source="gemini_adapter")

    try:
        plan = GeminiAdapter(planner).propose(planner.agent_id, goal, timeout_seconds=remaining())
        record(planner, "propose", plan)
        proposal = plan.value
        emit(EventType.TASK_PROPOSED, planner.agent_id, {
            "criteria_count": len(proposal.criteria),
        }, source="live_sessions")

        def attempt(worker: GeminiSession, feedback: Review | None) -> tuple[Review, Event]:
            patch = GeminiAdapter(worker).implement(
                worker.agent_id, proposal.task_id, base, feedback,
                criteria=proposal.criteria, timeout_seconds=remaining(),
            )
            record(worker, "implement", patch)
            handoff = review_input(patch.value, proposal.criteria)
            digest = sha256(json.dumps(handoff, ensure_ascii=False, sort_keys=True).encode("utf-8"))
            review = GeminiAdapter(reviewer).review(
                reviewer.agent_id, proposal.task_id, patch.value,
                criteria=proposal.criteria, timeout_seconds=remaining(),
                allow_handoff=allow_handoff and feedback is None,
            )
            evidence = {
                "input_fields": list(handoff),
                "input_sha256": digest.hexdigest(),
                "verdict": review.value.verdict,
            }
            record(reviewer, "review", review, evidence)
            event = emit(EventType.TASK_REVIEW_COMPLETED, reviewer.agent_id, evidence,
                         source="live_sessions")
            return review.value, event

        review, result = attempt(implementer, None)
        if allow_handoff and review.verdict == "changes_requested" and review.recommend_planner:
            record_handoff(
                store, (result,), previous=implementer.agent_id, successor=planner.agent_id,
                nominator=reviewer.agent_id,
            )
            review, _ = attempt(planner.reassign("implementer"), review)
        return {"mode": LIVE_MODE, "run_id": run_id, "verdict": review.verdict}
    finally:
        control.release(reservation.reservation_id)
