"""Provider capabilities and public compatibility diagnostics. No credentials."""
import logging
from dataclasses import dataclass
from typing import Literal

ALL = ("propose", "implement", "review")
CLI = "claude-code-cli"
CODEX = "codex-cli"
type Version = tuple[int, int, int]


@dataclass(frozen=True)
class Descriptor:
    id: str
    name: str
    kind: Literal["cli", "bridge", "api", "mock"]
    operations: tuple[str, ...]
    auth: Literal["subscription", "external", "api_key", "none"]
    structured: bool
    session_ref: bool
    usage: bool
    sandbox: str
    verified: tuple[Version, Version] | None = None
    state: Literal["active", "experimental", "deprecated", "removed"] = "active"
    successor: str | None = None
    login: str | None = None

    def verified_version(self, version: str | None) -> bool:
        # Only normalized numeric versions from CliAdapter.version reach here.
        if not version or not self.verified:
            return False
        return self.verified[0] <= tuple(map(int, version.split("."))) <= self.verified[1]

    def notice(self) -> str:
        if self.state not in ("deprecated", "removed"):
            return ""
        action = "提供終了のため停止しました" if self.state == "removed" else "非推奨です"
        target = self.successor or "別の対応AI"
        return f"{self.name} は{action}。{target} を手動で選択してください。"


REGISTRY = {d.id: d for d in (
    Descriptor(CODEX, "Codex CLI", "cli", ("review",), "subscription", True, True, True,
               "read-only", ((0, 177, 4), (0, 177, 4)), login="ChatGPT"),
    Descriptor(CLI, "Claude Code CLI", "cli", ("review",), "subscription", True, True, True,
               "restricted-no-tools", login="Claude.ai"),
    Descriptor("mock", "Mock", "mock", ALL, "none", True, False, True, "in-process"),
    Descriptor("gemini", "Gemini", "api", ALL, "api_key", True, True, True, "remote"),
    Descriptor("codex-bridge", "Codex Bridge", "bridge", ALL, "external", True, True, True, "external"),
    Descriptor("claude-bridge", "Claude Bridge", "bridge", ALL, "external", True, True, True, "external"),
)}
CLI_PROVIDERS = tuple(d.id for d in REGISTRY.values() if d.kind == "cli")
BRIDGE_PROVIDERS = tuple(d.id for d in REGISTRY.values() if d.kind == "bridge")


def check_state(provider: str) -> Descriptor:
    descriptor = REGISTRY[provider]
    if notice := descriptor.notice():
        logging.getLogger(__name__).warning("%s", notice)
        if descriptor.state == "removed":
            raise ValueError(notice)
    return descriptor
