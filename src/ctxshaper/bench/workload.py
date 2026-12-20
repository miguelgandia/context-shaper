"""Workload file: tasks, pinned repositories and the pre-registered margin."""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
KINDS = ("question", "change")


class WorkloadError(ValueError):
    pass


@dataclass(frozen=True)
class Task:
    id: str
    repo: str
    sha: str
    kind: str
    prompt: str
    answer: Optional[str]
    hidden_tests: Optional[str]
    test_cmd: Optional[List[str]]


@dataclass(frozen=True)
class Workload:
    name: str
    margin: float
    tasks: List[Task]


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _parse_task(raw, index: int, base: Path) -> Task:
    if not isinstance(raw, dict):
        raise WorkloadError("task #%d: must be an object" % index)
    tid = raw.get("id")
    if not _nonempty_str(tid):
        raise WorkloadError("task #%d: missing or empty id" % index)
    for field in ("repo", "prompt"):
        if not _nonempty_str(raw.get(field)):
            raise WorkloadError("task %s: missing or empty %s" % (tid, field))
    sha = raw.get("sha")
    if not isinstance(sha, str) or not _SHA_RE.fullmatch(sha):
        raise WorkloadError("task %s: sha must be 40 hex characters" % tid)
    kind = raw.get("kind")
    if kind not in KINDS:
        raise WorkloadError("task %s: unknown kind %r (expected question or change)" % (tid, kind))
    answer = hidden = cmd = None
    if kind == "question":
        answer = raw.get("answer")
        if not _nonempty_str(answer):
            raise WorkloadError("task %s: question tasks require answer" % tid)
    else:
        h = raw.get("hidden_tests")
        if not _nonempty_str(h):
            raise WorkloadError("task %s: change tasks require hidden_tests" % tid)
        cmd = raw.get("test_cmd")
        if (not isinstance(cmd, list) or not cmd
                or not all(_nonempty_str(a) for a in cmd)):
            raise WorkloadError("task %s: change tasks require test_cmd (argv list)" % tid)
        hidden = str((base / h).resolve())
        if not Path(hidden).is_dir():
            raise WorkloadError("task %s: hidden_tests directory not found" % tid)
        cmd = list(cmd)
    return Task(id=tid, repo=raw["repo"], sha=sha.lower(), kind=kind, prompt=raw["prompt"],
                answer=answer, hidden_tests=hidden, test_cmd=cmd)


def load_workload(path: Path) -> Workload:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkloadError("cannot read workload %s: %s" % (path.name, exc))
    if not isinstance(data, dict):
        raise WorkloadError("workload must be a JSON object")
    margin = data.get("margin")
    if (isinstance(margin, bool) or not isinstance(margin, (int, float))
            or not 0 < margin < 1):
        raise WorkloadError("margin is required and must be a number in (0, 1)")
    name = data.get("name")
    if not _nonempty_str(name):
        raise WorkloadError("name is required")
    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise WorkloadError("tasks must be a non-empty list")
    base = path.resolve().parent
    tasks = []
    seen = set()
    for i, raw in enumerate(raw_tasks):
        task = _parse_task(raw, i, base)
        if task.id in seen:
            raise WorkloadError("duplicate task id %s" % task.id)
        seen.add(task.id)
        tasks.append(task)
    return Workload(name=name, margin=float(margin), tasks=tasks)
