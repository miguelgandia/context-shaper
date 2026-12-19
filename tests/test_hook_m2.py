from ctxshaper.hook import run
from test_hook_m1 import make_agents


def call(tmp_path, mode, pl, env=None, config=None, agents=None):
    return run(
        mode,
        pl,
        env or {},
        tmp_path / "state",
        config if config is not None else {},
        agents if agents is not None else make_agents(tmp_path),
    )


def handback(chars, agent_type="investigator", agent_id="abcdef123456"):
    pl = {"session_id": "s1", "tool_name": "SubagentHandback", "tool_input": {"message": "x" * chars}}
    if agent_type:
        pl["agent_type"] = agent_type
        pl["agent_id"] = agent_id
    return pl


def stop(chars, active=False, agent_type="investigator", agent_id="abcdef123456"):
    pl = {
        "session_id": "s1",
        "stop_hook_active": active,
        "last_assistant_message": "x" * chars,
    }
    if agent_type:
        pl["agent_type"] = agent_type
        pl["agent_id"] = agent_id
    return pl


def test_handback_over_cap_denied_once(tmp_path):
    out = call(tmp_path, "pre-handback", handback(1200))
    spec = out["hookSpecificOutput"]
    assert spec["permissionDecision"] == "deny"
    assert spec["permissionDecisionReason"] == (
        "over 500 tokens: move details to .claude/ctxshaper/scratch/report-abcdef12.md, "
        "return a summary and that path"
    )
    assert call(tmp_path, "pre-handback", handback(1200)) is None


def test_handback_under_cap_allowed(tmp_path):
    assert call(tmp_path, "pre-handback", handback(1000)) is None


def test_custom_cap(tmp_path):
    assert call(tmp_path, "pre-handback", handback(1000), config={"report_cap_tokens": 100}) is not None


def test_stop_blocks_once(tmp_path):
    out = call(tmp_path, "subagent-stop", stop(2000))
    assert out["decision"] == "block"
    assert "report-abcdef12.md" in out["reason"]
    assert call(tmp_path, "subagent-stop", stop(2000, active=True)) is None
    assert call(tmp_path, "subagent-stop", stop(2000)) is None


def test_stop_active_does_not_block_fresh(tmp_path):
    assert call(tmp_path, "subagent-stop", stop(2000, active=True)) is None


def test_stop_skips_after_handback_block(tmp_path):
    assert call(tmp_path, "pre-handback", handback(1200)) is not None
    assert call(tmp_path, "subagent-stop", stop(2000)) is None


def test_stop_under_cap_allowed(tmp_path):
    assert call(tmp_path, "subagent-stop", stop(500)) is None


def test_non_lean_agent_ignored(tmp_path):
    assert call(tmp_path, "pre-handback", handback(2000, agent_type="Explore")) is None
    assert call(tmp_path, "subagent-stop", stop(2000, agent_type="Explore")) is None


def test_uninstalled_lean_agent_ignored(tmp_path):
    agents = make_agents(tmp_path, names=["reviewer"])
    assert call(tmp_path, "subagent-stop", stop(2000), agents=agents) is None


def test_main_session_ignored(tmp_path):
    assert call(tmp_path, "pre-handback", handback(2000, agent_type=None)) is None
    assert call(tmp_path, "subagent-stop", stop(2000, agent_type=None)) is None


def test_disabled(tmp_path):
    assert call(tmp_path, "subagent-stop", stop(2000), env={"CTXSHAPER_DISABLE": "m2"}) is None
    cfg = {"enabled": {"m1": True, "m2": False}}
    assert call(tmp_path, "pre-handback", handback(2000), config=cfg) is None
