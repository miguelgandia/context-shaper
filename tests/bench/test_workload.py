import json
from pathlib import Path

import pytest

from ctxshaper.bench.workload import Task, Workload, WorkloadError, load_workload

SHA = "a" * 40


def question(**kw):
    d = {"id": "q1", "repo": "https://example.invalid/repo.git", "sha": SHA,
         "kind": "question", "prompt": "What?", "answer": "this"}
    d.update(kw)
    return d


def change(**kw):
    d = {"id": "c1", "repo": "https://example.invalid/repo.git", "sha": SHA,
         "kind": "change", "prompt": "Fix.", "hidden_tests": "hidden/c1",
         "test_cmd": ["python", "-m", "pytest", "-q"]}
    d.update(kw)
    return d


def write(tmp_path, data):
    (tmp_path / "hidden" / "c1").mkdir(parents=True, exist_ok=True)
    p = tmp_path / "w.json"
    p.write_text(json.dumps(data))
    return p


def doc(tasks, **kw):
    d = {"name": "w", "margin": 0.1, "tasks": tasks}
    d.update(kw)
    return d


def test_loads_question_and_change_tasks(tmp_path):
    wl = load_workload(write(tmp_path, doc([question(), change()])))
    assert isinstance(wl, Workload)
    assert wl.name == "w" and wl.margin == 0.1
    q, c = wl.tasks
    assert isinstance(q, Task)
    assert (q.id, q.kind, q.answer, q.hidden_tests, q.test_cmd) == ("q1", "question", "this", None, None)
    assert c.answer is None
    assert Path(c.hidden_tests).is_absolute()
    assert Path(c.hidden_tests) == (tmp_path / "hidden" / "c1").resolve()
    assert c.test_cmd == ["python", "-m", "pytest", "-q"]


def test_rejects_missing_margin(tmp_path):
    d = doc([question()])
    del d["margin"]
    with pytest.raises(WorkloadError, match="margin"):
        load_workload(write(tmp_path, d))


@pytest.mark.parametrize("m", [0, 1, -0.1, 1.5, "0.1", True, None])
def test_rejects_bad_margin(tmp_path, m):
    with pytest.raises(WorkloadError, match="margin"):
        load_workload(write(tmp_path, doc([question()], margin=m)))


def test_rejects_duplicate_ids(tmp_path):
    with pytest.raises(WorkloadError, match="dup"):
        load_workload(write(tmp_path, doc([question(id="dup"), question(id="dup")])))


def test_rejects_unknown_kind(tmp_path):
    with pytest.raises(WorkloadError, match="weird1"):
        load_workload(write(tmp_path, doc([question(id="weird1", kind="essay")])))


def test_rejects_short_sha(tmp_path):
    with pytest.raises(WorkloadError, match="s1"):
        load_workload(write(tmp_path, doc([question(id="s1", sha="abc123")])))


def test_question_requires_answer(tmp_path):
    q = question(id="qa")
    del q["answer"]
    with pytest.raises(WorkloadError, match="qa"):
        load_workload(write(tmp_path, doc([q])))


def test_change_requires_hidden_tests_and_cmd(tmp_path):
    for key in ("hidden_tests", "test_cmd"):
        c = change(id="cx")
        del c[key]
        with pytest.raises(WorkloadError, match="cx"):
            load_workload(write(tmp_path, doc([c])))


def test_change_rejects_missing_hidden_tests_dir(tmp_path):
    with pytest.raises(WorkloadError, match="cmiss.*hidden_tests directory not found"):
        load_workload(write(tmp_path, doc([change(id="cmiss", hidden_tests="hidden/typo")])))


def test_sha_with_trailing_newline_rejected_and_case_normalised(tmp_path):
    with pytest.raises(WorkloadError, match="nl"):
        load_workload(write(tmp_path, doc([question(id="nl", sha=SHA + "\n")])))
    wl = load_workload(write(tmp_path, doc([question(sha="A" * 40)])))
    assert wl.tasks[0].sha == "a" * 40
