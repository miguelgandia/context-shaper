"""Trial loop and ledger for the A/B harness (resumable, text-free ledger)."""
import json
import random
import shutil
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Callable, List, Tuple

from ctxshaper.bench.grade import grade as _grade
from ctxshaper.bench.runner import run_claude
from ctxshaper.bench.stats import Trial
from ctxshaper.bench.workload import Workload
from ctxshaper.bench.workspace import ARMS, prepare as _prepare


def trial_order(workload: Workload, arms: List[str], reps: int,
                seed: int) -> List[Tuple[str, str, int]]:
    order = [(t.id, a, r) for t in workload.tasks for a in arms for r in range(reps)]
    random.Random(seed).shuffle(order)
    return order


def _claude_version(executor) -> str:
    try:
        proc = executor(["claude", "--version"], capture_output=True, text=True, timeout=30)
        if proc.returncode == 0:
            return (proc.stdout or "").strip() or "unknown"
    except Exception:
        pass
    return "unknown"


def read_ledger(out: Path) -> List[Trial]:
    path = Path(out) / "ledger.jsonl"
    trials = []
    if not path.exists():
        return trials
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            d = json.loads(line)
            trials.append(Trial(task_id=d["task_id"], arm=d["arm"], rep=d["rep"],
                                cost_usd=d.get("cost_usd"), passed=d.get("passed"),
                                score=d.get("score"), error=d.get("error")))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return trials


def _resume_run_json(run_json: Path, workload_name: str, seed: int, model: str,
                     permission_mode: str, reps: int, arms: List[str]) -> None:
    """Refuse to mix settings in one output dir; let arms grow (ordered union)."""
    try:
        meta = json.loads(run_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("cannot read run.json in the output directory")
    if not isinstance(meta, dict):
        raise ValueError("run.json in the output directory is not an object")
    for field, value in (("workload", workload_name), ("seed", seed), ("model", model),
                         ("permission_mode", permission_mode), ("reps", reps)):
        if meta.get(field) != value:
            raise ValueError("%s differs from run.json (recorded %r, given %r); "
                             "use a new --out directory" % (field, meta.get(field), value))
    old = meta.get("arms")
    old = [a for a in old if isinstance(a, str)] if isinstance(old, list) else []
    union = list(dict.fromkeys(old + arms))
    if union != meta.get("arms"):
        meta["arms"] = union
        run_json.write_text(json.dumps(meta, indent=2))


def run_all(workload: Workload, arms: List[str], reps: int, out: Path, *, seed: int,
            model: str, permission_mode: str, timeout_s: int,
            run: Callable = run_claude, prepare: Callable = _prepare,
            grade: Callable = _grade, executor: Callable = subprocess.run) -> List[Trial]:
    arms = list(dict.fromkeys(arms))
    for a in arms:
        if a not in ARMS:
            raise ValueError(f"unknown arm: {a}")
    out = Path(out)
    run_json = out / "run.json"
    if run_json.exists():
        _resume_run_json(run_json, workload.name, seed, model, permission_mode, reps, arms)
    else:
        out.mkdir(parents=True, exist_ok=True)
        run_json.write_text(json.dumps({
            "workload": workload.name, "seed": seed, "model": model,
            "permission_mode": permission_mode, "arms": arms, "reps": reps,
            "claude_version": _claude_version(executor), "margin": workload.margin,
        }, indent=2))
    done = {(t.task_id, t.arm, t.rep) for t in read_ledger(out)}
    tasks = {t.id: t for t in workload.tasks}
    ledger_path = out / "ledger.jsonl"
    torn = False
    if ledger_path.exists() and ledger_path.stat().st_size > 0:
        with open(ledger_path, "rb") as fh:
            fh.seek(-1, 2)
            torn = fh.read(1) != b"\n"
    with open(ledger_path, "a") as ledger:
        if torn:
            ledger.write("\n")
            ledger.flush()
        for key in trial_order(workload, arms, reps, seed):
            if key in done:
                continue
            task_id, arm, rep = key
            task = tasks[task_id]
            root = tempfile.mkdtemp(prefix="ctxshaper-bench-")
            result = None
            try:
                clone = prepare(task, arm, root)
                result = run(task.prompt, clone, model=model,
                             permission_mode=permission_mode, timeout_s=timeout_s)
                if result.ok:
                    score, passed = grade(task, result.answer, clone)
                    trial = Trial(task_id, arm, rep, result.cost_usd, passed, score, None)
                else:
                    trial = Trial(task_id, arm, rep, result.cost_usd, None, None,
                                  result.error)
            except Exception as exc:
                cost = result.cost_usd if result is not None else None
                trial = Trial(task_id, arm, rep, cost, None, None,
                              "harness:" + type(exc).__name__)
            finally:
                shutil.rmtree(root, ignore_errors=True)
            row = asdict(trial)
            row["turns"] = result.turns if result is not None else None
            row["seconds"] = result.seconds if result is not None else None
            row["model_usage"] = result.model_usage if result is not None else {}
            ledger.write(json.dumps(row) + "\n")
            ledger.flush()
            done.add(key)
    return read_ledger(out)
