import json
import subprocess
from pathlib import Path

from ctxshaper.bench.runner import build_command, run_claude


class FakeExecutor:
    def __init__(self, stdout="", returncode=0, raises=None):
        self.stdout = stdout
        self.returncode = returncode
        self.raises = raises
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(cmd, self.returncode, self.stdout, "")


def _run(ex, tmp_path):
    return run_claude("q?", tmp_path, model="m", permission_mode="plan",
                      timeout_s=7, executor=ex)


def test_builds_exact_command(tmp_path):
    expected = ["claude", "-p", "q?", "--output-format", "json", "--model", "m",
                "--permission-mode", "plan"]
    assert build_command("q?", "m", "plan") == expected
    ex = FakeExecutor(json.dumps({"total_cost_usd": 0.1, "result": "x"}))
    _run(ex, tmp_path)
    cmd, kw = ex.calls[0]
    assert cmd == expected
    assert kw["cwd"] == str(tmp_path)
    assert kw["capture_output"] is True and kw["text"] is True
    assert kw["timeout"] == 7
    assert not kw.get("shell")


def test_parses_cost_usage_turns_and_answer(tmp_path):
    out = {"total_cost_usd": 0.0123, "modelUsage": {"m": {"inputTokens": 5}},
           "num_turns": 3, "result": "hi"}
    r = _run(FakeExecutor(json.dumps(out)), tmp_path)
    assert r.ok and r.error is None
    assert r.cost_usd == 0.0123
    assert r.model_usage == {"m": {"inputTokens": 5}}
    assert r.turns == 3
    assert r.answer == "hi"
    assert r.seconds >= 0


def test_timeout_recorded(tmp_path):
    r = _run(FakeExecutor(raises=subprocess.TimeoutExpired("claude", 7)), tmp_path)
    assert not r.ok and r.error == "timeout"
    assert r.cost_usd is None and r.turns is None
    assert r.model_usage == {} and r.answer == ""
    assert r.seconds >= 0


def test_nonzero_exit_recorded(tmp_path):
    r = _run(FakeExecutor("boom", returncode=2), tmp_path)
    assert not r.ok and r.error == "exit:2"
    assert r.cost_usd is None


def test_non_json_recorded(tmp_path):
    for out in ("not json", "[1, 2]"):
        r = _run(FakeExecutor(out), tmp_path)
        assert not r.ok and r.error == "bad-json"


def test_missing_cost_recorded(tmp_path):
    out = {"num_turns": 2, "result": "a", "modelUsage": {"m": {}}}
    r = _run(FakeExecutor(json.dumps(out)), tmp_path)
    assert not r.ok and r.error == "no-cost"
    assert r.cost_usd is None
    assert r.turns == 2 and r.answer == "a" and r.model_usage == {"m": {}}


def test_kill_switch_removed_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXSHAPER_DISABLE", "1")
    monkeypatch.setenv("KEEP_ME", "yes")
    ex = FakeExecutor(json.dumps({"total_cost_usd": 0.1, "result": "x"}))
    _run(ex, tmp_path)
    env = ex.calls[0][1]["env"]
    assert "CTXSHAPER_DISABLE" not in env
    assert env["KEEP_ME"] == "yes"
    import os
    assert os.environ["CTXSHAPER_DISABLE"] == "1"
