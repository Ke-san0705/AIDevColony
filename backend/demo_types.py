"""Fixture types for the deterministic mock demo."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Example:
    function: str
    argument: int
    expected: int | bool


@dataclass(frozen=True)
class DemoCandidate:
    """An in-memory snapshot and proposed test examples for the P1 fixture."""

    source: str
    examples: tuple[Example, ...]
