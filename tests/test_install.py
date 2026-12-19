import json
from pathlib import Path

import pytest

from ctxshaper import cli, install
from ctxshaper.health import KIT_MARK
from ctxshaper.hook import MANAGED_MARK

AGENTS = {
    "investigator": "Read, Grep, Glob, Write",
    "test-runner": "Bash, Read, Grep, Glob, Write",
    "implementer": "Read, Edit, Write, Bash, Grep, Glob",
    "reviewer": "Read, Grep, Glob, Bash, Write",
}


def _settings(repo):
    return json.loads((repo / ".claude" / "settings.json").read_text())


def _config(repo):
    return json.loads((repo / ".claude" / "ctxshaper" / "config.json").read_text())


def _kit_commands(settings):
    return [(ev, e.get("matcher"), h["command"])
            for ev, entries in settings.get("hooks", {}).items()
            for e in entries for h in e["hooks"] if KIT_MARK in h["command"]]


def _snapshot(repo):
    return {str(p.relative_to(repo)): p.read_bytes() for p in sorted(repo.rglob("*")) if p.is_file()}


def test_init_fresh_repo(tmp_path):
    install.init(tmp_path, {"m1", "m2"}, 12000)
    for name in AGENTS:
        assert MANAGED_MARK in (tmp_path / ".claude" / "agents" / f"{name}.md").read_text()
    assert (tmp_path / ".claude" / "ctxshaper" / "hook.py").is_file()
    kit = _kit_commands(_settings(tmp_path))
    assert len(kit) == 3
    assert {k[0] for k in kit} == {"PreToolUse", "SubagentStop"}
    cfg = _config(tmp_path)
    assert cfg["gp_startup_tokens"] == 12000
    assert cfg["enabled"] == {"m1": True, "m2": True}
    assert cfg["lean_agents"] == sorted(AGENTS) or set(cfg["lean_agents"]) == set(AGENTS)
    assert ".claude/ctxshaper/scratch/" in (tmp_path / ".gitignore").read_text().splitlines()


def test_init_idempotent(tmp_path):
    install.init(tmp_path, {"m1", "m2"}, None)
    first = _snapshot(tmp_path)
    install.init(tmp_path, {"m1", "m2"}, None)
    assert _snapshot(tmp_path) == first


def test_init_preserves_foreign_hooks(tmp_path):
    (tmp_path / ".claude").mkdir()
    bash = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo bash"}]}
    other = {"matcher": "Agent", "hooks": [{"type": "command", "command": "echo agent"}]}
    stop = {"hooks": [{"type": "command", "command": "echo stop"}]}
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps(
        {"model": "x", "hooks": {"PreToolUse": [bash, other], "Stop": [stop]}}, indent=2) + "\n")
    install.init(tmp_path, {"m1", "m2"}, None)
    install.init(tmp_path, {"m1", "m2"}, None)
    s = _settings(tmp_path)
    assert list(s) == ["model", "hooks"]
    assert s["hooks"]["PreToolUse"][:2] == [bash, other]
    assert s["hooks"]["Stop"] == [stop]
    assert len(_kit_commands(s)) == 3


def test_init_refuses_invalid_settings(tmp_path, capsys):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{not json")
    before = _snapshot(tmp_path)
    with pytest.raises(install.InstallError):
        install.init(tmp_path, {"m1", "m2"}, None)
    assert _snapshot(tmp_path) == before
    assert cli.main(["init", "--repo", str(tmp_path), "--no-profile"]) != 0
    assert _snapshot(tmp_path) == before


def test_init_skips_foreign_agent(tmp_path):
    agents = tmp_path / ".claude" / "agents"
    agents.mkdir(parents=True)
    (agents / "reviewer.md").write_text("my own reviewer\n")
    actions = install.init(tmp_path, {"m1", "m2"}, None)
    assert (agents / "reviewer.md").read_text() == "my own reviewer\n"
    assert "reviewer" not in _config(tmp_path)["lean_agents"]
    stop = [k for k in _kit_commands(_settings(tmp_path)) if k[0] == "SubagentStop"][0]
    assert "reviewer" not in stop[1].split("|")
    assert any("reviewer" in a and "skip" in a.lower() for a in actions)


def test_init_only_m1(tmp_path):
    install.init(tmp_path, {"m1"}, None)
    kit = _kit_commands(_settings(tmp_path))
    assert [(k[0], k[1]) for k in kit] == [("PreToolUse", "Agent|Task")]
    assert _config(tmp_path)["enabled"] == {"m1": True, "m2": False}


def test_disable_enable_roundtrip(tmp_path):
    install.init(tmp_path, {"m1", "m2"}, None)
    install.set_enabled(tmp_path, {"m1"}, False)
    assert _config(tmp_path)["enabled"] == {"m1": False, "m2": True}
    install.set_enabled(tmp_path, {"m1", "m2"}, False)
    assert _config(tmp_path)["enabled"] == {"m1": False, "m2": False}
    install.set_enabled(tmp_path, {"m1", "m2"}, True)
    assert _config(tmp_path)["enabled"] == {"m1": True, "m2": True}


def test_init_preserves_cap(tmp_path):
    install.init(tmp_path, {"m1", "m2"}, None)
    cfg = _config(tmp_path)
    cfg["report_cap_tokens"] = 321
    (tmp_path / ".claude" / "ctxshaper" / "config.json").write_text(json.dumps(cfg))
    install.init(tmp_path, {"m1", "m2"}, None)
    assert _config(tmp_path)["report_cap_tokens"] == 321


@pytest.mark.parametrize("preexisting", [False, True])
def test_uninstall_restores(tmp_path, preexisting):
    if preexisting:
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / "settings.json").write_text(json.dumps(
            {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "echo b"}]}]}}, indent=2) + "\n")
        (tmp_path / ".gitignore").write_text("node_modules/\n")
        (tmp_path / ".claude" / "agents").mkdir()
        (tmp_path / ".claude" / "agents" / "reviewer.md").write_text("mine\n")
    before = _snapshot(tmp_path)
    install.init(tmp_path, {"m1", "m2"}, None)
    install.uninstall(tmp_path)
    assert _snapshot(tmp_path) == before
    assert not (tmp_path / ".claude" / "ctxshaper").exists()


def test_uninstall_without_install(tmp_path):
    assert install.uninstall(tmp_path) is not None


def test_cli_init_disable_enable_uninstall(tmp_path):
    assert cli.main(["init", "--repo", str(tmp_path), "--no-profile", "--modules", "m1"]) == 0
    assert _config(tmp_path)["enabled"]["m2"] is False
    assert cli.main(["disable", "--repo", str(tmp_path), "m1"]) == 0
    assert _config(tmp_path)["enabled"]["m1"] is False
    assert cli.main(["enable", "--repo", str(tmp_path)]) == 0
    assert _config(tmp_path)["enabled"]["m1"] is True
    assert cli.main(["uninstall", "--repo", str(tmp_path)]) == 0
    assert not (tmp_path / ".claude" / "ctxshaper").exists()


def test_cli_init_with_profile_on_empty_root(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    root = tmp_path / "projects"
    root.mkdir()
    assert cli.main(["init", "--repo", str(repo), "--root", str(root)]) == 0
    assert _config(repo)["gp_startup_tokens"] is None


def test_templates_frontmatter():
    d = Path(install.__file__).parent / "templates" / "agents"
    bodies = set()
    for name, tools in AGENTS.items():
        text = (d / f"{name}.md").read_text()
        _, fm, body = text.split("---\n", 2)
        meta = dict(line.split(": ", 1) for line in fm.strip().splitlines())
        assert meta["name"] == name
        assert meta["model"] == "inherit"
        assert meta["tools"] == tools
        assert "\n" not in meta["description"]
        assert body.startswith(MANAGED_MARK + "\n")
        bodies.add(body[body.index("Report contract"):])
    assert len(bodies) == 1


def test_init_adding_module_enables_it(tmp_path):
    install.init(tmp_path, {"m1"}, None)
    assert _config(tmp_path)["enabled"] == {"m1": True, "m2": False}
    install.init(tmp_path, {"m1", "m2"}, None)
    assert _config(tmp_path)["enabled"] == {"m1": True, "m2": True}


def test_init_reenables_explicitly_requested_disabled_module(tmp_path):
    install.init(tmp_path, {"m1", "m2"}, None)
    install.set_enabled(tmp_path, {"m2"}, False)
    install.init(tmp_path, {"m1", "m2"}, None)
    assert _config(tmp_path)["enabled"]["m2"] is True


def test_non_ascii_settings_survive_init_and_uninstall(tmp_path):
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    original = '{\n  "note": "caf\u00e9 \u65e5\u672c",\n  "hooks": {}\n}\n'
    path.write_text(original, encoding="utf-8")
    install.init(tmp_path, {"m1", "m2"}, None)
    assert "caf\u00e9 \u65e5\u672c" in path.read_text(encoding="utf-8")
    install.uninstall(tmp_path)
    assert "caf\u00e9 \u65e5\u672c" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("bad", ['{"hooks": []}', '{"hooks": {"PreToolUse": {"a": 1}}}',
                                 '{"hooks": {"PreToolUse": "x"}}'])
def test_malformed_hooks_value_raises_and_writes_nothing(tmp_path, bad):
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text(bad)
    with pytest.raises(install.InstallError):
        install.init(tmp_path, {"m1", "m2"}, None)
    assert _snapshot(tmp_path) == {".claude/settings.json": bad.encode()}
