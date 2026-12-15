"""Load a versioned policy snapshot from a trusted configuration file."""

import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from backend.events import EventMode

DEFAULT_POLICY_PATH = Path(__file__).with_suffix(".toml")
PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


Tool = Literal["read_file", "write_file", "provider_call"]
NameList = Annotated[tuple[ProjectName, ...], Field(strict=False)]


class PolicyDenied(ValueError):
    """The requested execution falls outside the trusted policy."""


@dataclass(frozen=True)
class Operation:
    repository: str
    branch: str
    tool: Tool
    paths: tuple[str, ...] = ()


def _path_parts(path: str) -> tuple[str, ...]:
    parts = tuple(path.split("/"))
    if any(part in {"", ".", ".."} for part in parts) or any(
        char in path for char in ("\\", ":", "\x00")
    ):
        raise PolicyDenied("expected a canonical repository-relative path")
    return parts


class PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)

    policy_version: PositiveInt
    mode: EventMode
    project_allowlist: Annotated[tuple[ProjectName, ...], Field(strict=False)]
    repository_allowlist: NameList = ()
    branch_allowlist: NameList = ()
    path_allowlist: NameList = ()
    tool_allowlist: Annotated[tuple[Tool, ...], Field(strict=False)] = ()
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

    @field_validator("path_allowlist")
    @classmethod
    def require_canonical_roots(cls, paths: tuple[str, ...]) -> tuple[str, ...]:
        for path in paths:
            _path_parts(path)
        return paths

    def authorize(self, project_id: str, operation: Operation, *, root: Path | None) -> None:
        if (
            project_id not in self.project_allowlist
            or operation.repository not in self.repository_allowlist
            or operation.branch not in self.branch_allowlist
            or operation.tool not in self.tool_allowlist
        ):
            raise PolicyDenied("project, repository, branch or tool is not allowed")

        if operation.tool == "provider_call":
            if operation.paths:
                raise PolicyDenied("provider calls cannot access files")
            return
        if root is None or not operation.paths:
            raise PolicyDenied("file operations require a trusted checkout and declared paths")

        checkout = root.resolve(strict=True)
        allowed = tuple(PurePosixPath(path) for path in self.path_allowlist)
        for path in operation.paths:
            parts = _path_parts(path)
            # The trusted backend (including its policy, verifier and audit code)
            # and validation suites are outside the agent's write boundary.
            lowered = tuple(part.casefold() for part in parts)
            if ".git" in lowered or (
                operation.tool == "write_file"
                and lowered[0] in {"backend", "tests", ".github", "docs"}
            ):
                raise PolicyDenied("protected path")
            if not any(PurePosixPath(path).is_relative_to(base) for base in allowed):
                raise PolicyDenied("path is not allowed")
            target = checkout
            for part in parts:
                target /= part
                if target.is_symlink() or (hasattr(target, "is_junction") and target.is_junction()):
                    raise PolicyDenied("symbolic links are not allowed")
            if target.is_file() and target.stat().st_nlink != 1:
                raise PolicyDenied("hard-linked files are not allowed")


def load_policy(path: Path = DEFAULT_POLICY_PATH) -> PolicyConfig:
    """Read a TOML policy, preserving its explicit policy_version."""
    with path.open("rb") as policy_file:
        return PolicyConfig.model_validate(tomllib.load(policy_file))
