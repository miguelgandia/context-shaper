"""Pinned, isolated clones for each trial and the kit arms applied to them."""
import shutil
import subprocess
from pathlib import Path
from typing import Dict

from ctxshaper.bench.workload import Task
from ctxshaper.install import init

ARMS: Dict[str, frozenset] = {
    "A0": frozenset(),
    "A0p": frozenset(),
    "m1": frozenset({"m1"}),
    "m2": frozenset({"m2"}),
    "full": frozenset({"m1", "m2"}),
}


class WorkspaceError(RuntimeError):
    pass


def _git(clone: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=str(clone), check=True,
                           capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        raise WorkspaceError(f"git {args[0]} failed: {(e.stderr or '').strip()}") from e
    except OSError as e:
        raise WorkspaceError(f"git unavailable: {e}") from e
    return r.stdout.strip()


def prepare(task: Task, arm: str, root: Path) -> Path:
    if arm not in ARMS:
        raise WorkspaceError(f"unknown arm: {arm}")
    clone = Path(root) / task.id / arm / "repo"
    clone.mkdir(parents=True, exist_ok=True)
    _git(clone, "init", "-q")
    _git(clone, "fetch", "-q", "--depth", "1", task.repo, task.sha)
    _git(clone, "checkout", "-q", "--detach", "FETCH_HEAD")
    head = _git(clone, "rev-parse", "HEAD")
    if head.lower() != task.sha.lower():
        raise WorkspaceError(f"HEAD {head} does not match pinned sha {task.sha}")
    if (clone / ".claude" / "ctxshaper").exists():
        raise WorkspaceError("pinned checkout already contains .claude/ctxshaper; A0 would not be stock")
    modules = ARMS[arm]
    if modules:
        init(clone, set(modules), None)
    return clone


def install_hidden_tests(task: Task, clone: Path) -> None:
    if not task.hidden_tests:
        return
    shutil.copytree(task.hidden_tests, str(clone), dirs_exist_ok=True)
