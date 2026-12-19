import json
import subprocess
import sys
from pathlib import Path

from ctxshaper import hook as hook_mod
from ctxshaper.hook import MANAGED_MARK, run

HOOK = str(Path(hook_mod.__file__))
LEAN = ["investigator", "test-runner", "implementer", "reviewer"]


def make_agents(tmp_path, names=LEAN, marked=True):
    agents = tmp_path / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    for name in names:
        body = f"---\nname: {name}\n---\n{MANAGED_MARK if marked else ''}\n"
        (agents / f"{name}.md").write_text(body)
    return agents


def payload(prompt="look around", subagent_type=None, description="task", session="s1"):
    tool_input = {"prompt": prompt, "description": description}
    if subagent_type is not None:
        tool_input["subagent_type"] = subagent_type
    return {"session_id": session, "tool_name": "Agent", "tool_input": tool_input}


def call(tmp_path, pl, env=None, config=None, agents=None):
    return run(
        "pre-agent",
        pl,
        env or {},
        tmp_path / "state",
        config if config is not None else {},
        agents if agents is not None else make_agents(tmp_path),
    )


def test_denies_untyped_once(tmp_path):
    out = call(tmp_path, payload())
    spec = out["hookSpecificOutput"]
    assert spec["hookEventName"] == "PreToolUse"
    assert spec["permissionDecision"] == "deny"
    assert "investigator" in spec["permissionDecisionReason"]
    assert "\n" not in spec["permissionDecisionReason"]
    assert call(tmp_path, payload()) is None


def test_denies_general_purpose(tmp_path):
    out = call(tmp_path, payload(subagent_type="general-purpose"))
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_allows_typed_and_fork(tmp_path):
    for kind in ("Explore", "fork", "investigator"):
        assert call(tmp_path, payload(subagent_type=kind)) is None


def test_escape_marker(tmp_path):
    assert call(tmp_path, payload(prompt="Needs Full Tools please")) is None
    assert call(tmp_path, payload(description="needs full tools")) is None


def test_disabled_by_env(tmp_path):
    assert call(tmp_path, payload(), env={"CTXSHAPER_DISABLE": "m1"}) is None
    assert call(tmp_path, payload(), env={"CTXSHAPER_DISABLE": "all"}) is None
    assert call(tmp_path, payload(), env={"CTXSHAPER_DISABLE": "m2, m1"}) is None
    assert call(tmp_path, payload(prompt="other"), env={"CTXSHAPER_DISABLE": "m2"}) is not None


def test_disabled_by_config(tmp_path):
    cfg = {"enabled": {"m1": False, "m2": True}}
    assert call(tmp_path, payload(), config=cfg) is None


def test_no_lean_agents_installed(tmp_path):
    assert call(tmp_path, payload(), agents=tmp_path / "missing") is None
    unmarked = make_agents(tmp_path / "u", marked=False)
    assert call(tmp_path, payload(), agents=unmarked) is None


def test_lists_only_installed(tmp_path):
    agents = make_agents(tmp_path, names=["investigator", "reviewer"])
    reason = call(tmp_path, payload(), agents=agents)["hookSpecificOutput"]["permissionDecisionReason"]
    assert "investigator" in reason and "reviewer" in reason
    assert "implementer" not in reason and "test-runner" not in reason


def test_reason_uses_measured_startup(tmp_path):
    out = call(tmp_path, payload(), config={"gp_startup_tokens": 33000})
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith("general-purpose starts at ~33K tokens here.")
    assert reason.endswith('Add "needs full tools" to the prompt to bypass.')


def test_reason_without_measurement(tmp_path):
    reason = call(tmp_path, payload())["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith("general-purpose subagents start much larger than lean ones.")


def test_missing_session_allows(tmp_path):
    pl = payload()
    del pl["session_id"]
    assert call(tmp_path, pl) is None


def test_malformed_config_values_use_defaults(tmp_path):
    assert call(tmp_path, payload(), config={"enabled": "x", "lean_agents": 5}) is not None


def test_hook_fail_silent(tmp_path):
    r = subprocess.run([sys.executable, HOOK, "pre-agent"], input="not json", capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""
    r = subprocess.run([sys.executable, HOOK, "bogus"], input=json.dumps({}), capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""


def test_other_tools_allowed_silently(tmp_path):
    for tool in ("Bash", "TaskCreate", "TaskUpdate"):
        pl = payload()
        pl["tool_name"] = tool
        assert call(tmp_path, pl) is None


def test_task_tool_name_is_covered(tmp_path):
    pl = payload()
    pl["tool_name"] = "Task"
    assert call(tmp_path, pl)["hookSpecificOutput"]["permissionDecision"] == "deny"
