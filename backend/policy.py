"""Load a versioned policy snapshot from a trusted configuration file."""

import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from backend.events import EventMode

DEFAULT_POLICY_PATH = Path(__file__).with_suffix(".toml")
PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)

    policy_version: PositiveInt
    mode: EventMode
    project_allowlist: Annotated[tuple[ProjectName, ...], Field(strict=False)]
    auto_integrate: Literal["demo-integration-only"]
    max_agents: PositiveInt
    max_concurrent_runs: PositiveInt
    max_discussion_rounds: PositiveInt
    max_rework_attempts: NonNegativeInt
    max_tasks_per_tick: PositiveInt
    max_tick_seconds: PositiveInt
    max_provider_calls_per_tick: NonNegativeInt
    max_daily_provider_calls: NonNegativeInt
    max_daily_cost_usd: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    external_network: Literal["deny-by-default"]
    allow_production_deploy: Literal[False]
    allow_policy_self_modify: Literal[False]

    @field_validator("allow_production_deploy", "allow_policy_self_modify", mode="before")
    @classmethod
    def require_disabled(cls, value: object) -> bool:
        if value is not False:
            raise ValueError("policy switch must be false")
        return False


def load_policy(path: Path = DEFAULT_POLICY_PATH) -> PolicyConfig:
    """Read a TOML policy, preserving its explicit policy_version."""
    with path.open("rb") as policy_file:
        return PolicyConfig.model_validate(tomllib.load(policy_file))
