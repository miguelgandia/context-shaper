"""Run one `claude -p` trial and extract cost, usage, turns and the answer."""
import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


@dataclass
class RunResult:
    ok: bool
    error: Optional[str]
    cost_usd: Optional[float]
    model_usage: Dict[str, Any] = field(default_factory=dict)
    turns: Optional[int] = None
    answer: str = ""
    seconds: float = 0.0


def build_command(prompt: str, model: str, permission_mode: str) -> List[str]:
    return ["claude", "-p", prompt, "--output-format", "json",
            "--model", model, "--permission-mode", permission_mode]


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def run_claude(prompt: str, cwd: Path, *, model: str, permission_mode: str,
               timeout_s: int,
               executor: Callable[..., subprocess.CompletedProcess] = subprocess.run
               ) -> RunResult:
    env = dict(os.environ)
    env.pop("CTXSHAPER_DISABLE", None)
    cmd = build_command(prompt, model, permission_mode)
    start = time.monotonic()
    try:
        proc = executor(cmd, cwd=str(cwd), env=env, capture_output=True,
                        text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return RunResult(False, "timeout", None, {}, None, "",
                         time.monotonic() - start)
    seconds = time.monotonic() - start

    if proc.returncode != 0:
        return RunResult(False, "exit:%s" % proc.returncode, None, {}, None, "",
                         seconds)
    try:
        data = json.loads(proc.stdout)
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        return RunResult(False, "bad-json", None, {}, None, "", seconds)

    usage = data.get("modelUsage")
    usage = usage if isinstance(usage, dict) else {}
    turns = data.get("num_turns")
    turns = turns if _is_number(turns) and not isinstance(turns, float) else None
    answer = data.get("result")
    answer = answer if isinstance(answer, str) else ""
    cost = data.get("total_cost_usd")
    if not _is_number(cost):
        return RunResult(False, "no-cost", None, usage, turns, answer, seconds)
    return RunResult(True, None, float(cost), usage, turns, answer, seconds)
