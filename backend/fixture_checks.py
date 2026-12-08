"""Trusted checks for the discovery fixture's canonical source and cases."""

import json
import sys


def failed_cases(source: str, cases: list[tuple[str, int, int | bool]]) -> list[str]:
    namespace = {}
    # The discovery runner supplies canonical source, never provider text.
    exec(source, namespace)
    return [name for name, argument, expected in cases if namespace[name](argument) != expected]


if __name__ == "__main__":
    print(json.dumps(failed_cases(*json.load(sys.stdin))))
