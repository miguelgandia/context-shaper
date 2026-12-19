"""Deterministic grading: token F1 for questions, hidden tests for changes."""
import string
import subprocess
from collections import Counter
from pathlib import Path
from typing import List, Tuple

from ctxshaper.bench.workload import Task
from ctxshaper.bench.workspace import install_hidden_tests

_ARTICLES = frozenset({"a", "an", "the"})
_PUNCT = str.maketrans("", "", string.punctuation)


def _tokens(text: str) -> List[str]:
    return [t for t in (text or "").lower().translate(_PUNCT).split() if t not in _ARTICLES]


def f1(prediction: str, gold: str) -> float:
    p, g = _tokens(prediction), _tokens(gold)
    if not p and not g:
        return 1.0
    if not p or not g:
        return 0.0
    common = sum((Counter(p) & Counter(g)).values())
    if common == 0:
        return 0.0
    precision, recall = common / len(p), common / len(g)
    return 2 * precision * recall / (precision + recall)


def grade(task: Task, answer: str, clone: Path, *, executor=subprocess.run,
          timeout_s: int = 600) -> Tuple[float, bool]:
    if task.kind == "question":
        score = f1(answer, task.answer or "")
        return score, score >= 0.5
    install_hidden_tests(task, clone)
    try:
        r = executor(task.test_cmd, cwd=str(clone), capture_output=True, text=True,
                     timeout=timeout_s)
    except (subprocess.TimeoutExpired, OSError):
        return 0.0, False
    if r.returncode == 0:
        return 1.0, True
    return 0.0, False
