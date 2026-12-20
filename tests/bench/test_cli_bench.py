import json
import subprocess
from pathlib import Path

import pytest

from ctxshaper import cli
from ctxshaper.bench import loop
from ctxshaper.bench.runner import RunResult
from ctxshaper.bench.workload import load_workload

WL = """{"name": "wl", "margin": 0.1, "tasks": [
 {"id": "a", "repo": "r", "sha": "%s", "kind": "question", "prompt": "p", "answer": "x"},
 {"id": "b", "repo": "r", "sha": "%s", "kind": "question", "prompt": "p", "answer": "x"}]}""" % ("0" * 40, "1" * 40)


@pytest.fixture
def wl(tmp_path):
    p = tmp_path / "wl.json"
    p.write_text(WL)
    return p


def test_run_refuses_without_yes(wl, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(loop, "run_all", lambda *a, **k: pytest.fail("spent"))
    assert cli.main(["bench", "run", str(wl), "--out", str(tmp_path / "o")]) == 2
    assert "refusing to spend without --yes" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_plan_counts_trials(wl, capsys):
    assert cli.main(["bench", "plan", str(wl), "--reps", "2"]) == 0
    assert "12 trials" in capsys.readouterr().out


def test_plan_estimate_unknown_without_ledger(wl, capsys):
    cli.main(["bench", "plan", str(wl)])
    assert "estimated cost: unknown (run a calibration pair first)" in capsys.readouterr().out


def test_plan_estimate_from_ledger_is_labelled_est(wl, tmp_path, capsys):
    d = tmp_path / "cal"
    d.mkdir()
    rows = [{"task_id": "a", "arm": "A0", "rep": 0, "cost_usd": 1.0},
            {"task_id": "a", "arm": "A0p", "rep": 0, "cost_usd": 3.0},
            {"task_id": "b", "arm": "A0", "rep": 0, "cost_usd": None}]
    (d / "ledger.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    cli.main(["bench", "plan", str(wl), "--from-ledger", str(d)])
    assert "estimated cost: $12.00 (est.)" in capsys.readouterr().out  # mean 2.0 x 6


def test_plan_empty_ledger_is_unknown(wl, tmp_path, capsys):
    cli.main(["bench", "plan", str(wl), "--from-ledger", str(tmp_path)])
    assert "unknown (run a calibration pair first)" in capsys.readouterr().out


@pytest.mark.parametrize("sub", ["plan", "run"])
def test_unknown_arm_rejected(sub, wl, tmp_path, capsys):
    argv = ["bench", sub, str(wl), "--arms", "A0,bogus"]
    if sub == "run":
        argv += ["--out", str(tmp_path / "o"), "--yes"]
    assert cli.main(argv) == 2
    assert "bogus" in capsys.readouterr().err


def test_bad_workload_returns_1(tmp_path, capsys):
    p = tmp_path / "bad.json"
    p.write_text("{}")
    assert cli.main(["bench", "plan", str(p)]) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_run_happy_path_calls_run_all(wl, tmp_path, monkeypatch):
    seen = {}

    def fake(workload, arms, reps, out, **kw):
        seen.update(arms=arms, reps=reps, **kw)
        return []
    monkeypatch.setattr(loop, "run_all", fake)
    assert cli.main(["bench", "run", str(wl), "--out", str(tmp_path / "o"), "--yes"]) == 0
    assert seen["arms"] == ["A0", "A0p", "full"] and seen["timeout_s"] == 1800


def test_report_end_to_end(tmp_path, capsys):
    (tmp_path / "run.json").write_text(json.dumps(
        {"workload": "wl", "seed": 0, "arms": ["A0", "A0p", "full"], "margin": 0.1}))
    rows = []
    for rep in range(6):
        for arm, c in (("A0", 1.0), ("A0p", 1.0), ("full", 0.5)):
            rows.append({"task_id": "t%d" % rep, "arm": arm, "rep": 0, "cost_usd": c,
                         "passed": True, "score": 1.0, "error": None})
    (tmp_path / "ledger.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert cli.main(["bench", "report", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Arm full vs A0" in out
    assert "13.9%" in out


def test_report_missing_run_json(tmp_path, capsys):
    assert cli.main(["bench", "report", str(tmp_path)]) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_plan_counts_duplicate_arm_once(wl, capsys):
    assert cli.main(["bench", "plan", str(wl), "--arms", "A0,A0"]) == 0
    assert "2 trials" in capsys.readouterr().out


def test_run_dedupes_arms(wl, tmp_path, monkeypatch):
    seen = {}

    def fake(workload, arms, reps, out, **kw):
        seen["arms"] = arms
        return []
    monkeypatch.setattr(loop, "run_all", fake)
    assert cli.main(["bench", "run", str(wl), "--out", str(tmp_path / "o"),
                     "--arms", "A0,A0", "--yes"]) == 0
    assert seen["arms"] == ["A0"]


def test_run_refuses_changed_settings_on_resume(wl, tmp_path, capsys):
    out = tmp_path / "o"
    out.mkdir()
    (out / "run.json").write_text(json.dumps(
        {"workload": "wl", "seed": 0, "model": "haiku", "permission_mode": "default",
         "arms": ["A0"], "reps": 1, "claude_version": "x", "margin": 0.1}))
    assert cli.main(["bench", "run", str(wl), "--out", str(out), "--arms", "A0", "--yes"]) == 1
    assert capsys.readouterr().err.startswith("error: model differs from run.json")
    assert not (out / "ledger.jsonl").exists()


def _fake_run_all(wl_path, out, arms, model="sonnet"):
    cost = {"A0": 1.0, "A0p": 1.0, "full": 0.5}

    def run(prompt, cwd, **kw):
        arm = Path(cwd).name
        return RunResult(ok=True, error=None, cost_usd=cost[arm], model_usage={},
                         turns=1, answer="x", seconds=1.0)

    def prepare(task, arm, root):
        clone = Path(root) / arm
        clone.mkdir()
        return clone

    loop.run_all(load_workload(wl_path), arms, 1, out, seed=0, model=model,
                 permission_mode="default", timeout_s=5, run=run, prepare=prepare,
                 grade=lambda *a: (1.0, True),
                 executor=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "1.0\n", ""))


def test_report_covers_added_arm_and_prints_model(wl, tmp_path, capsys):
    out = tmp_path / "o"
    _fake_run_all(wl, out, ["A0", "A0p"])
    _fake_run_all(wl, out, ["full"])
    assert json.loads((out / "run.json").read_text())["arms"] == ["A0", "A0p", "full"]
    assert cli.main(["bench", "report", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Arm full vs A0" in text
    assert "model: sonnet, permission mode: default" in text
    assert "margin: 0.1\n" in text and "overrides" not in text


def _report_dir(tmp_path):
    (tmp_path / "run.json").write_text(json.dumps(
        {"workload": "wl", "seed": 0, "arms": ["A0", "full"], "margin": 0.1}))
    (tmp_path / "ledger.jsonl").write_text("")
    return tmp_path


@pytest.mark.parametrize("m", ["0", "1", "-0.2", "1.5", "nan"])
def test_report_margin_out_of_range(tmp_path, capsys, m):
    assert cli.main(["bench", "report", str(_report_dir(tmp_path)), "--margin", m]) == 2
    err = capsys.readouterr().err
    assert "--margin" in err


def test_report_margin_override_is_stated(tmp_path, capsys):
    assert cli.main(["bench", "report", str(_report_dir(tmp_path)), "--margin", "0.2"]) == 0
    assert "margin: 0.2 (overrides pre-registered 0.1)" in capsys.readouterr().out


def test_report_margin_same_as_registered(tmp_path, capsys):
    assert cli.main(["bench", "report", str(_report_dir(tmp_path)), "--margin", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "margin: 0.1\n" in out and "overrides" not in out
