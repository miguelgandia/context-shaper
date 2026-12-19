import json
import subprocess
from pathlib import Path

import pytest

from ctxshaper.bench.workload import Task
from ctxshaper.bench.workspace import ARMS, WorkspaceError, install_hidden_tests, prepare


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", *args],
                          cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()


def make_repo(tmp_path, kit=False):
    src = tmp_path / "origin"
    src.mkdir()
    git(src, "init", "-q")
    git(src, "config", "uploadpack.allowAnySHA1InWant", "true")
    (src / "a.txt").write_text("one\n")
    if kit:
        (src / ".claude" / "ctxshaper").mkdir(parents=True)
        (src / ".claude" / "ctxshaper" / "x").write_text("x")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "first")
    first = git(src, "rev-parse", "HEAD")
    (src / "a.txt").write_text("two\n")
    git(src, "commit", "-qam", "second")
    return "file://" + str(src), first


def task(url, sha, hidden=None):
    return Task(id="t1", repo=url, sha=sha, kind="question", prompt="p", answer="a",
                hidden_tests=hidden, test_cmd=None)


@pytest.fixture
def fx(tmp_path):
    url, first = make_repo(tmp_path)
    return url, first, tmp_path / "root"


def test_clone_holds_only_pinned_sha(fx):
    url, first, root = fx
    clone = prepare(task(url, first), "A0", root)
    assert clone == root / "t1" / "A0" / "repo"
    assert git(clone, "rev-list", "--all").split() == [first]
    assert git(clone, "rev-parse", "HEAD") == first


@pytest.mark.parametrize("arm", ["A0", "A0p"])
def test_a0_and_a0p_have_no_kit_files(fx, arm):
    url, first, root = fx
    clone = prepare(task(url, first), arm, root)
    assert not (clone / ".claude" / "ctxshaper").exists()
    assert not (clone / ".claude" / "agents" / "investigator.md").exists()


def enabled(clone):
    return json.loads((clone / ".claude" / "ctxshaper" / "config.json").read_text())["enabled"]


def test_full_arm_has_kit_with_both_modules(fx):
    url, first, root = fx
    en = enabled(prepare(task(url, first), "full", root))
    assert en["m1"] is True and en["m2"] is True


def test_m1_arm_enables_only_m1(fx):
    url, first, root = fx
    en = enabled(prepare(task(url, first), "m1", root))
    assert en["m1"] is True and not en.get("m2")


def test_arms_table():
    assert set(ARMS) == {"A0", "A0p", "m1", "m2", "full"}
    assert ARMS["full"] == frozenset({"m1", "m2"})


def test_hidden_tests_absent_until_installed(fx, tmp_path):
    url, first, root = fx
    hidden = tmp_path / "hidden"
    (hidden / "tests").mkdir(parents=True)
    (hidden / "tests" / "test_h.py").write_text("def test_h(): pass\n")
    t = task(url, first, str(hidden))
    clone = prepare(t, "A0", root)
    assert not (clone / "tests" / "test_h.py").exists()
    install_hidden_tests(t, clone)
    assert (clone / "tests" / "test_h.py").read_text() == "def test_h(): pass\n"


def test_unknown_arm_raises(fx):
    url, first, root = fx
    with pytest.raises(WorkspaceError):
        prepare(task(url, first), "bogus", root)
    assert not root.exists()


def test_wrong_sha_raises(fx):
    url, _, root = fx
    with pytest.raises(WorkspaceError):
        prepare(task(url, "b" * 40), "A0", root)


def test_checkout_with_kit_raises(tmp_path):
    (tmp_path / "k").mkdir()
    url, sha = make_repo(tmp_path / "k", kit=True)
    with pytest.raises(WorkspaceError):
        prepare(task(url, sha), "A0", tmp_path / "root")
