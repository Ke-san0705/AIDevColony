"""Extract the AC-03 handoff event sequence from live-discover evidence.json."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from pydantic import TypeAdapter

from backend.events import Event, EventType

EVENTS = TypeAdapter(list[Event])
ASSIGNMENT_FIELDS = ("role", "from_agent_id", "to_agent_id", "reason", "evidence_refs")


def extract_handoffs(events: list[Event], correlation_id: str) -> list[list[Event]]:
    """Find ordered chains within a single live project, task, and run."""
    runs: dict[tuple[str, str, str], list[Event]] = defaultdict(list)
    for event in events:
        if (event.mode == "live" and event.correlation_id == correlation_id
                and event.task_id == "double-coverage" and event.run_id):
            runs[event.project_id, event.task_id, event.run_id].append(event)
    return [chain for run in runs.values() for chain in _run_handoffs(run)]


def _run_handoffs(events: list[Event]):
    ordered = sorted(events, key=lambda event: event.sequence)
    by_id = {event.event_id: event for event in ordered}
    if len(by_id) != len(ordered) or len({event.sequence for event in ordered}) != len(ordered):
        raise ValueError("Duplicate event ID or sequence in run")

    for index, recommendation in enumerate(ordered):
        payload = recommendation.payload
        if (recommendation.type != EventType.MESSAGE_RECORDED
                or recommendation.source != "role_assignment"
                or payload.get("intent") != "PROPOSE_ROLE"
                or payload.get("role") != "implement"):
            continue
        previous = payload.get("from_agent_id")
        successor = payload.get("to_agent_id")
        refs = payload.get("evidence_refs")
        if (not isinstance(previous, str) or not previous
                or not isinstance(successor, str) or not successor or successor == previous
                or not isinstance(refs, list) or len(refs) != 2
                or not all(isinstance(ref, str) and ref in by_id for ref in refs)):
            continue
        failure, review = (by_id[ref] for ref in refs)
        failures = failure.payload.get("failures")
        test_sha = failure.payload.get("test_sha")
        if (failure.type != EventType.VERIFICATION_COMPLETED
                or failure.payload.get("attempt") != 1 or failure.payload.get("passed") is not False
                or not isinstance(failures, list) or "missing_double_coverage" not in failures
                or review.type != EventType.TASK_REVIEW_COMPLETED
                or review.payload.get("verdict") != "changes_requested"
                or not isinstance(test_sha, str) or not test_sha
                or review.payload.get("head_sha") != test_sha
                or not recommendation.agent_id or review.agent_id != recommendation.agent_id
                or not failure.sequence < review.sequence < recommendation.sequence):
            continue

        # The role writer appends these records together in one transaction.
        outcome = ordered[index + 1:index + 3]
        if len(outcome) != 2:
            continue
        decision, change = outcome
        if (decision.type != EventType.DECISION_MADE or decision.payload.get("decision") != "handoff"
                or change.type != EventType.AGENT_ROLE_CHANGED or change.agent_id != successor
                or any(event.source != "role_assignment" or any(
                    event.payload.get(field) != payload.get(field) for field in ASSIGNMENT_FIELDS
                ) for event in outcome)):
            continue

        for event in ordered[index + 3:]:
            if event.type == EventType.AGENT_ROLE_CHANGED:
                break
            if event.type == EventType.TOOL_COMPLETED and event.payload.get("operation") == "implement":
                if event.agent_id == successor and event.payload.get("provider") == "gemini":
                    yield [failure, review, recommendation, decision, change, event]
                break


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="fixture/evidence.json from live-discover")
    args = parser.parse_args()
    try:
        document = json.loads(args.evidence.read_text(encoding="utf-8"))
        correlation_id = document["summary"]["correlation_id"]
        if not isinstance(correlation_id, str) or not correlation_id.strip():
            raise ValueError("Missing correlation ID")
        events = EVENTS.validate_python(document["events"])
        chains = extract_handoffs(events, correlation_id)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Could not read AC-03 evidence ({type(error).__name__})")

    print(json.dumps({
        "correlation_id": correlation_id,
        "chains": [[event.model_dump(mode="json") for event in chain] for chain in chains],
    }, ensure_ascii=False, indent=2))
    return 0 if chains else 1


if __name__ == "__main__":
    raise SystemExit(main())
