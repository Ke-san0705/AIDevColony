import pytest
from pydantic import ValidationError

from backend.policy import DEFAULT_POLICY_PATH, load_policy


def test_load_default_policy():
    assert load_policy().model_dump(mode="json") == {
        "policy_version": 1,
        "mode": "demo",
        "project_allowlist": ["local-demo"],
        "repository_allowlist": ["local/demo"],
        "branch_allowlist": ["main"],
        "path_allowlist": ["fixtures/demo-repo"],
        "tool_allowlist": ["read_file", "write_file", "provider_call"],
        "auto_integrate": "demo-integration-only",
        "max_agents": 5,
        "max_concurrent_runs": 2,
        "max_discussion_rounds": 4,
        "max_rework_attempts": 3,
        "max_tasks_per_tick": 2,
        "max_tick_seconds": 900,
        "max_provider_calls_per_tick": 20,
        "max_daily_provider_calls": 100,
        "max_daily_cost_usd": 0,
        "external_network": "deny-by-default",
        "allow_production_deploy": False,
        "allow_policy_self_modify": False,
    }


def test_preserves_version_from_file(tmp_path):
    path = tmp_path / "policy.toml"
    path.write_text(DEFAULT_POLICY_PATH.read_text().replace("policy_version = 1", "policy_version = 2"))

    assert load_policy(path).policy_version == 2
    assert load_policy().policy_version == 1


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("policy_version = 1", ""),
        ("policy_version = 1", "policy_version = 0"),
        ("allow_policy_self_modify = false", "allow_policy_self_modify = true"),
        ("allow_policy_self_modify = false", "allow_policy_self_modify = 0"),
        ("allow_production_deploy = false", "allow_production_deploy = true"),
        ('external_network = "deny-by-default"', 'external_network = "allow-by-default"'),
    ],
)
def test_rejects_invalid_policy(tmp_path, original, replacement):
    path = tmp_path / "policy.toml"
    path.write_text(DEFAULT_POLICY_PATH.read_text().replace(original, replacement))

    with pytest.raises(ValidationError):
        load_policy(path)
