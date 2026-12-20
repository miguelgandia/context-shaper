import json
import subprocess
from pathlib import Path

import pytest

from ctxshaper.bench.loop import read_ledger, run_all, trial_order
from ctxshaper.bench.runner import RunResult
from ctxshaper.bench.workload import Task, Workload


def mk_task(i):
    return Task(id=i, repo="r", sha="0" * 40, kind="question", prompt="SECRET-PROMPT",
                answer="a", hidden_tests=None, test_cmd=None)


WL = Workload(name="wl", margin=0.1, tasks=[mk_task("t1"), mk_task("t2")])


class Fakes:
    def __init__(self, run=None):
        self.calls = 0
        self.roots = []
        self._run = run

    def prepare(self, task, arm, root):
        self.roots.append(Path(root))
        clone = Path(root) / task.id / arm
        clone.mkdir(parents=True)
        return clone

    def run(self, prompt, cwd, **kw):
        self.calls += 1
        if self._run:
            return self._run(prompt, cwd, **kw)
        return RunResult(ok=True, error=None, cost_usd=0.5, model_usage={"m": {"x": 1}},
                         turns=3, answer="SECRET-ANSWER", seconds=1.5)

    def grade(self, task, answer, clone):
        return 1.0, True


def ex(cmd, **kw):
    return subprocess.CompletedProcess(cmd, 0, stdout="1.2.3\n", stderr="")


def go(out, fk, arms=("A0", "full"), reps=1, executor=ex):
    return run_all(WL, list(arms), reps, out, seed=1, model="m", permission_mode="p",
                   timeout_s=5, run=fk.run, prepare=fk.prepare, grade=fk.grade,
                   executor=executor)


def test_order_covers_every_trial_once():
    o = trial_order(WL, ["A0", "m1"], 2, 7)
    assert len(o) == 8 and len(set(o)) == 8
    assert {(t.id, a, r) for t in WL.tasks for a in ["A0", "m1"] for r in range(2)} == set(o)


def test_order_deterministic_for_seed():
    assert trial_order(WL, ["A0", "m1"], 3, 5) == trial_order(WL, ["A0", "m1"], 3, 5)


def test_ledger_written_per_trial(tmp_path):
    fk = Fakes()
    trials = go(tmp_path, fk)
    assert len(trials) == 4
    lines = (tmp_path / "ledger.jsonl").read_text().splitlines()
    assert len(lines) == 4
    d = json.loads(lines[0])
    assert d["turns"] == 3 and d["seconds"] == 1.5 and d["model_usage"] == {"m": {"x": 1}}
    assert d["cost_usd"] == 0.5 and d["passed"] is True and d["error"] is None
    run = json.loads((tmp_path / "run.json").read_text())
    assert run == {"workload": "wl", "seed": 1, "model": "m", "permission_mode": "p",
                   "arms": ["A0", "full"], "reps": 1, "claude_version": "1.2.3",
                   "margin": 0.1}
    assert len(read_ledger(tmp_path)) == 4


def test_resume_skips_completed_trials(tmp_path):
    go(tmp_path, Fakes())
    fk = Fakes()
    go(tmp_path, fk)
    assert fk.calls == 0
    assert len(read_ledger(tmp_path)) == 4


def test_resume_skips_errored_and_keeps_run_json(tmp_path):
    go(tmp_path, Fakes(run=lambda p, c, **k: RunResult(False, "timeout", None)))
    before = (tmp_path / "run.json").read_text()
    fk = Fakes()
    go(tmp_path, fk, executor=lambda *a, **k: 1 / 0)
    assert fk.calls == 0
    assert (tmp_path / "run.json").read_text() == before


def test_runner_error_recorded_and_loop_continues(tmp_path):
    fk = Fakes(run=lambda p, c, **k: RunResult(False, "exit:1", 0.2))
    trials = go(tmp_path, fk)
    assert len(trials) == 4
    assert all(t.error == "exit:1" and t.passed is None and t.score is None
               and t.cost_usd == 0.2 for t in trials)


def test_harness_exception_recorded(tmp_path):
    def boom(p, c, **k):
        raise RuntimeError("/secret/path")
    trials = go(tmp_path, Fakes(run=boom))
    assert all(t.error == "harness:RuntimeError" and t.cost_usd is None for t in trials)
    assert "/secret/path" not in (tmp_path / "ledger.jsonl").read_text()


def test_missing_binary_recorded_and_continues(tmp_path):
    def boom(p, c, **k):
        raise FileNotFoundError("claude")
    fk = Fakes(run=boom)
    trials = go(tmp_path, fk)
    assert fk.calls == 4
    assert {t.error for t in trials} == {"harness:FileNotFoundError"}


def test_grade_exception_keeps_cost(tmp_path):
    fk = Fakes()
    fk.grade = lambda *a, **k: (_ for _ in ()).throw(ValueError("x"))
    trials = go(tmp_path, fk)
    assert all(t.error == "harness:ValueError" and t.cost_usd == 0.5 for t in trials)


def test_ledger_holds_no_text(tmp_path):
    go(tmp_path, Fakes())
    for name in ("ledger.jsonl", "run.json"):
        text = (tmp_path / name).read_text()
        assert "SECRET-ANSWER" not in text and "SECRET-PROMPT" not in text


def test_temp_workspace_removed(tmp_path):
    fk = Fakes()
    go(tmp_path, fk)
    assert fk.roots and all(not r.exists() for r in fk.roots)


def test_unknown_arm_rejected_before_work(tmp_path):
    fk = Fakes()
    with pytest.raises(ValueError):
        go(tmp_path, fk, arms=("A0", "nope"))
    assert fk.calls == 0 and not (tmp_path / "ledger.jsonl").exists()


def test_version_unknown_on_failure(tmp_path):
    go(tmp_path, Fakes(), executor=lambda *a, **k: 1 / 0)
    assert json.loads((tmp_path / "run.json").read_text())["claude_version"] == "unknown"


def test_read_ledger_skips_bad_lines(tmp_path):
    go(tmp_path, Fakes(), arms=("A0",))
    with open(tmp_path / "ledger.jsonl", "a") as f:
        f.write("\n{not json\n")
    assert len(read_ledger(tmp_path)) == 2


def test_torn_last_line_does_not_swallow_next_trial(tmp_path):
    go(tmp_path, Fakes(), arms=("A0",))
    path = tmp_path / "ledger.jsonl"
    lines = path.read_text().splitlines()
    path.write_text(lines[0] + "\n" + lines[1][:20])  # torn, no newline
    fk = Fakes()
    go(tmp_path, fk, arms=("A0",))
    assert fk.calls == 1
    assert len(read_ledger(tmp_path)) == 2
    fk2 = Fakes()
    go(tmp_path, fk2, arms=("A0",))
    assert fk2.calls == 0


def test_duplicate_arms_run_once(tmp_path):
    fk = Fakes()
    trials = go(tmp_path, fk, arms=("A0", "A0"))
    assert fk.calls == 2 and len(trials) == 2
    assert json.loads((tmp_path / "run.json").read_text())["arms"] == ["A0"]


@pytest.mark.parametrize("field,kw", [
    ("model", {"model": "other"}),
    ("permission_mode", {"permission_mode": "other"}),
    ("seed", {"seed": 2}),
    ("reps", {"reps": 2}),
])
def test_resume_refuses_changed_settings(tmp_path, field, kw):
    go(tmp_path, Fakes(), arms=("A0",))
    before = (tmp_path / "run.json").read_text()
    fk = Fakes()
    args = dict(seed=1, model="m", permission_mode="p", timeout_s=5,
                run=fk.run, prepare=fk.prepare, grade=fk.grade, executor=ex)
    reps = kw.pop("reps", 1)
    args.update(kw)
    with pytest.raises(ValueError, match="^" + field):
        run_all(WL, ["A0", "full"], reps, tmp_path, **args)
    assert fk.calls == 0
    assert (tmp_path / "run.json").read_text() == before


def test_resume_refuses_other_workload(tmp_path):
    go(tmp_path, Fakes(), arms=("A0",))
    other = Workload(name="other", margin=0.1, tasks=WL.tasks)
    fk = Fakes()
    with pytest.raises(ValueError, match="^workload"):
        run_all(other, ["A0"], 1, tmp_path, seed=1, model="m", permission_mode="p",
                timeout_s=5, run=fk.run, prepare=fk.prepare, grade=fk.grade, executor=ex)
    assert fk.calls == 0


def test_resume_adds_arms_as_ordered_union(tmp_path):
    go(tmp_path, Fakes(), arms=("A0", "A0p"))
    before = json.loads((tmp_path / "run.json").read_text())
    fk = Fakes()
    go(tmp_path, fk, arms=("full", "A0"), executor=lambda *a, **k: 1 / 0)
    assert fk.calls == 2  # only the new arm's trials
    after = json.loads((tmp_path / "run.json").read_text())
    assert after["arms"] == ["A0", "A0p", "full"]
    assert dict(after, arms=None) == dict(before, arms=None)
    assert after["claude_version"] == "1.2.3" and after["margin"] == 0.1
