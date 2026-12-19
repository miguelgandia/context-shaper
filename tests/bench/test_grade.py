import subprocess

from ctxshaper.bench.grade import f1, grade
from ctxshaper.bench.workload import Task


def test_f1_exact_match_is_one():
    assert f1("red blue", "red blue") == 1.0


def test_f1_ignores_case_punctuation_articles():
    assert f1("The Answer!", "answer") == 1.0


def test_f1_partial():
    assert f1("red blue", "red green") == 0.5


def test_f1_empty_cases():
    assert f1("", "") == 1.0
    assert f1("the a", "") == 1.0
    assert f1("", "x") == 0.0
    assert f1("x", "") == 0.0


def qtask(answer):
    return Task(id="q", repo="r", sha="0" * 40, kind="question", prompt="p", answer=answer,
                hidden_tests=None, test_cmd=None)


def test_question_pass_threshold(tmp_path):
    assert grade(qtask("red green"), "red blue", tmp_path) == (0.5, True)
    score, ok = grade(qtask("w x y z"), "w q r s", tmp_path)
    assert score == 0.25 and ok is False


def ctask(tmp_path):
    hidden = tmp_path / "hidden"
    (hidden / "tests").mkdir(parents=True)
    (hidden / "tests" / "test_h.py").write_text("x")
    return Task(id="c", repo="r", sha="0" * 40, kind="change", prompt="p", answer=None,
                hidden_tests=str(hidden), test_cmd=["pytest", "-q"])


def make_clone(tmp_path):
    clone = tmp_path / "clone"
    clone.mkdir()
    return clone


def fake(code, calls=None):
    def run(argv, **kw):
        if calls is not None:
            calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, code, "", "")
    return run


def test_change_pass_and_fail_by_exit_code(tmp_path):
    t, clone = ctask(tmp_path), make_clone(tmp_path)
    calls = []
    assert grade(t, "", clone, executor=fake(0, calls), timeout_s=7) == (1.0, True)
    argv, kw = calls[0]
    assert argv == ["pytest", "-q"]
    assert kw["cwd"] == str(clone) and kw["timeout"] == 7
    assert kw["capture_output"] is True and kw["text"] is True
    assert not kw.get("shell")
    assert grade(t, "", clone, executor=fake(1)) == (0.0, False)


def test_change_installs_hidden_tests_before_running(tmp_path):
    t, clone = ctask(tmp_path), make_clone(tmp_path)
    seen = []

    def run(argv, **kw):
        seen.append((clone / "tests" / "test_h.py").exists())
        return subprocess.CompletedProcess(argv, 0, "", "")
    assert grade(t, "", clone, executor=run) == (1.0, True)
    assert seen == [True]


def test_change_timeout_is_fail(tmp_path):
    t, clone = ctask(tmp_path), make_clone(tmp_path)

    def run(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)
    assert grade(t, "", clone, executor=run) == (0.0, False)


def test_change_missing_runner_is_fail(tmp_path):
    t, clone = ctask(tmp_path), make_clone(tmp_path)

    def run(argv, **kw):
        raise FileNotFoundError("pytest")
    assert grade(t, "", clone, executor=run) == (0.0, False)
