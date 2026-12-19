import json
from collections import Counter
from pathlib import Path

from ctxshaper.health import KIT_MARK, check
from ctxshaper.profile import Profile

KIT_CMD = 'python3 "$CLAUDE_PROJECT_DIR/' + KIT_MARK + '" '


def make_profile(versions=None, startup_tokens=None):
    return Profile(
        total_wt=1e6, wt_by_group={"main": 1e6, "sub": 0.0, "fork": 0.0},
        n_main=20, n_sub=10, n_fork=0, shares={}, startup_tokens=startup_tokens or {},
        startup_wt={}, rebuild_wt={"main": 0.0, "sub": 0.0}, delegations=Counter(),
        handback_tokens=[], bad_lines=0, versions=Counter(versions or {}), window_days=30)


def hook(command, matcher=None):
    entry = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
    if matcher is not None:
        entry["matcher"] = matcher
    return entry


def kit_settings():
    return {"hooks": {
        "PreToolUse": [hook(KIT_CMD + "pre-agent", "Agent|Task"),
                       hook(KIT_CMD + "pre-handback", "SubagentHandback")],
        "SubagentStop": [hook(KIT_CMD + "subagent-stop")]}}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def install(repo, enabled=None):
    write_json(repo / ".claude" / "ctxshaper" / "config.json",
               {"version": 1, "enabled": enabled or {"m1": True, "m2": True},
                "report_cap_tokens": 500, "gp_startup_tokens": None, "lean_agents": []})
    write_json(repo / ".claude" / "settings.json", kit_settings())


def run(tmp_path, profile=None, env=None, probe=lambda: None):
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    return check(repo, profile, env or {}, home=tmp_path / "home", version_probe=probe)


def test_detects_installed_and_disabled_by_env(tmp_path):
    install(tmp_path / "repo")
    h = run(tmp_path, make_profile({"2.0.9": 3, "2.0.10": 1}), {"CTXSHAPER_DISABLE": "m2"})
    assert h.installed == {"m1": True, "m2": True}
    assert h.disabled == {"m2"}
    assert h.claude_version == "2.0.10"
    assert run(tmp_path, None, {"CTXSHAPER_DISABLE": "all"}).disabled == {"m1", "m2"}


def test_disabled_by_config(tmp_path):
    install(tmp_path / "repo", {"m1": False, "m2": True})
    assert run(tmp_path).disabled == {"m1"}


def test_conflict_with_foreign_agent_hook(tmp_path):
    repo = tmp_path / "repo"
    install(repo)
    local = {"hooks": {"PreToolUse": [hook("echo hi", "Agent")],
                       "SubagentStop": [hook("echo bye")]}}
    write_json(repo / ".claude" / "settings.local.json", local)
    write_json(tmp_path / "home" / ".claude" / "settings.json",
               {"hooks": {"PreToolUse": [hook("echo all", "*")]}})
    h = run(tmp_path)
    assert "another PreToolUse hook also matches Agent (.claude/settings.local.json)" in h.conflicts
    assert "another PreToolUse hook also matches Agent (~/.claude/settings.json)" in h.conflicts
    assert any("SubagentStop" in c and ".claude/settings.local.json" in c for c in h.conflicts)
    assert not any(str(tmp_path) in c for c in h.conflicts)


def test_no_conflict_from_own_entries(tmp_path):
    install(tmp_path / "repo")
    write_json(tmp_path / "repo" / ".claude" / "settings.local.json",
               {"hooks": {"PreToolUse": [hook("echo x", "Bash|Edit")]}})
    assert run(tmp_path).conflicts == []


def test_m1_retired_on_small_gp_startup(tmp_path):
    p = make_profile(startup_tokens={"general-purpose": [9000, 10000, 11000],
                                     "investigator": [5000]})
    assert run(tmp_path, p).retired == ["m1"]
    p = make_profile(startup_tokens={"general-purpose": [20000, 21000], "investigator": [5000]})
    assert run(tmp_path, p).retired == []
    p = make_profile(startup_tokens={"general-purpose": [9000, 10000]})
    assert run(tmp_path, p).retired == []


def test_missing_settings_is_fine(tmp_path):
    h = run(tmp_path)
    assert h.installed == {"m1": False, "m2": False}
    assert (h.disabled, h.conflicts, h.retired) == (set(), [], [])
    assert h.claude_version is None


def test_version_fallback_probe_and_malformed_settings(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "settings.json").write_text("{not json")
    h = run(tmp_path, make_profile(), probe=lambda: "2.1.3")
    assert h.claude_version == "2.1.3"
    assert h.installed == {"m1": False, "m2": False}


def test_disabled_by_settings_local_env(tmp_path):
    install(tmp_path / "repo")
    write_json(tmp_path / "repo" / ".claude" / "settings.local.json",
               {"env": {"CTXSHAPER_DISABLE": "m1"}})
    assert run(tmp_path).disabled == {"m1"}
    assert run(tmp_path, env={"CTXSHAPER_DISABLE": "m2"}).disabled == {"m2"}
