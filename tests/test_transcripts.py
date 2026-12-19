import os
import time
from pathlib import Path

from conftest import asst, compact, tool_result, user_text, write_session
from ctxshaper.transcripts import discover, load, parse, project_dir_name, projects_root


def test_project_dir_name():
    assert project_dir_name(Path("/home/a/my.repo")) == "-home-a-my-repo"


def test_projects_root_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert projects_root() == tmp_path / "projects"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert projects_root() == Path.home() / ".claude" / "projects"


def test_discover_filters_repo_and_worktrees(tmp_path):
    write_session(tmp_path, "-r-x", "s1", [asst("a")], subagents={"agent-1": (None, [asst("b")])})
    write_session(tmp_path, "-r-x--claude-worktrees-w1", "s2", [asst("c")])
    write_session(tmp_path, "-r-y", "s3", [asst("d")])
    found = discover(tmp_path, Path("/r/x"), None)
    assert sorted(p.name for p in found) == ["agent-1.jsonl", "s1.jsonl", "s2.jsonl"]
    assert len(discover(tmp_path, None, None)) == 4


def test_discover_days(tmp_path):
    old = write_session(tmp_path, "-r-x", "old", [asst("a")])
    write_session(tmp_path, "-r-x", "new", [asst("b")])
    now = time.time()
    os.utime(old, (now - 10 * 86400, now - 10 * 86400))
    assert [p.name for p in discover(tmp_path, None, 3, now=now)] == ["new.jsonl"]


def test_parse_dedups_by_message_id(tmp_path):
    first = {"input_tokens": 10, "cache_creation_input_tokens": 20,
             "cache_read_input_tokens": 30, "output_tokens": 40}
    p = write_session(tmp_path, "-r-x", "s", [
        asst("m1", first), asst("m1", {"input_tokens": 99}), asst("m2")])
    ctx = parse(p, "-r-x")
    assert [t.mid for t in ctx.turns] == ["m1", "m2"]
    t = ctx.turns[0]
    assert (t.inp, t.cw, t.cr, t.out) == (10, 20, 30, 40)
    assert ctx.kind == "main" and ctx.agent_type == "main" and ctx.session == "s"
    assert ctx.versions["2.0.0"] == 3


def test_parse_tool_result_sizes_and_targets(tmp_path):
    blocks = [
        {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/r/x/a.py"}},
        {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "sed -n 1,20p b.py"}},
        {"type": "tool_use", "id": "t3", "name": "Agent",
         "input": {"subagent_type": "Explore", "prompt": "p" * 300}},
        {"type": "tool_use", "id": "t4", "name": "SubagentHandback", "input": {"message": "hi"}},
        {"type": "text", "text": "hello"},
    ]
    p = write_session(tmp_path, "-r-x", "s", [
        asst("m1", blocks=blocks), tool_result("t1", "x" * 1000)])
    ctx = parse(p, "-r-x")
    by = {c.name: c for c in ctx.tools}
    assert by["Read"].result_chars == 1000 and by["Read"].file_target == "/r/x/a.py"
    assert by["Bash"].file_target == "b.py"
    assert by["Agent"].subagent_type == "Explore" and by["Agent"].prompt_chars == 300
    assert by["SubagentHandback"].is_handback and not by["Read"].is_handback
    assert any(i.kind == "asst_text" and i.chars == 5 for i in ctx.items)


def test_parse_classifies_user_items(tmp_path):
    p = write_session(tmp_path, "-r-x", "s", [
        user_text("<task-notification>done"),
        user_text("Base directory for this skill: /x"),
        user_text("This session is being continued from a previous one"),
        user_text("Another Claude session sent a message"),
        user_text("meta", isMeta=True),
        user_text("<bash-input>ls</bash-input>"),
        user_text("plain"),
        {"type": "attachment", "rendered": "abcd", "attachment": {"type": "skill_listing"}},
        compact(100, 10),
    ])
    ctx = parse(p, "-r-x")
    assert [i.kind for i in ctx.items] == [
        "user:task_notification", "user:skill_body", "user:compact_summary",
        "user:subagent_message", "user:meta_other", "user:local_cmd", "user:prompt",
        "attach:skill_listing"]
    assert (ctx.compactions[0].pre, ctx.compactions[0].post, ctx.compactions[0].trigger) == (100, 10, "auto")


def test_parse_skips_bad_lines(tmp_path):
    p = write_session(tmp_path, "-r-x", "s", ['{"type": "assist', {"type": "future-thing"}, asst("m1")])
    ctx = parse(p, "-r-x")
    assert ctx.bad_lines == 1 and len(ctx.turns) == 1


def test_parse_streams_large_file(tmp_path):
    p = write_session(tmp_path, "-r-x", "s", (asst("m%d" % i) for i in range(100_000)))
    start = time.time()
    ctx = parse(p, "-r-x")
    assert len(ctx.turns) == 100_000
    assert time.time() - start < 10


def test_subagent_meta_and_inherited_prefix(tmp_path):
    main = [asst("m1", ts="2026-01-01T00:00:01Z"), asst("m2", ts="2026-01-01T00:00:02Z"),
            asst("m3", ts="2026-01-01T00:00:03Z")]
    fork = [user_text("go"), asst("m1", ts="2026-01-01T00:00:01Z"), asst("m2", ts="2026-01-01T00:00:02Z"),
            user_text("task"),
            asst("n1", ts="2026-01-01T00:00:04Z",
                 blocks=[{"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": "/r/x/f"}}]),
            tool_result("t", "abc")]
    write_session(tmp_path, "-r-x", "s", main, subagents={
        "agent-f": ({"agentType": "fork"}, fork), "agent-q": (None, [asst("q1")])})
    ctxs = load(discover(tmp_path, None, None), tmp_path)
    by = {c.path.stem: c for c in ctxs}
    f = by["agent-f"]
    assert f.agent_type == "fork" and f.parent == "s" and f.kind == "sub"
    assert f.inherited_turns == 2 and [t.mid for t in f.turns] == ["n1"]
    assert f.tools[0].turn == 0 and f.tools[0].result_chars == 3
    assert f.items == []
    assert by["agent-q"].agent_type == "?"
    assert by["s"].inherited_turns == 0 and len(by["s"].turns) == 3
    assert by["s"].project_dir == "-r-x"


def test_file_target_quoted_sed_ranges(tmp_path):
    cmds = {"t1": "sed -n '1,20p' b.py", "t2": 'sed -n "5p" x.py', "t3": "sed -n 1,20p c.py"}
    blocks = [{"type": "tool_use", "id": k, "name": "Bash", "input": {"command": v}}
              for k, v in cmds.items()]
    p = write_session(tmp_path, "-r-x", "s", [asst("m1", blocks=blocks)])
    assert [c.file_target for c in parse(p, "-r-x").tools] == ["b.py", "x.py", "c.py"]


def test_file_target_quoted_sed_operands(tmp_path):
    cmds = ["sed -n 5p \"x.py\"", "sed -n '1,5p' \"e.py\"", "sed -n 1,20p 'b.py'", "sed 's/a/b/' f.py"]
    blocks = [{"type": "tool_use", "id": "t%d" % i, "name": "Bash", "input": {"command": c}}
              for i, c in enumerate(cmds)]
    p = write_session(tmp_path, "-r-x", "s", [asst("m1", blocks=blocks)])
    assert [c.file_target for c in parse(p, "-r-x").tools] == ["x.py", "e.py", "b.py", "f.py"]


def test_file_target_for_write_edit_and_notebook(tmp_path):
    def use(mid, tid, name, **inp):
        return asst(mid, blocks=[{"type": "tool_use", "id": tid, "name": name, "input": inp}])
    p = write_session(tmp_path, "-r-x", "s", [
        use("a", "t1", "Write", file_path="/tmp/brief.md", content="x"),
        use("b", "t2", "Edit", file_path="/r/e.py"),
        use("c", "t3", "MultiEdit", file_path="/r/m.py"),
        use("d", "t4", "NotebookEdit", notebook_path="/r/n.ipynb"),
    ])
    assert [c.file_target for c in parse(p, "-r-x").tools] == [
        "/tmp/brief.md", "/r/e.py", "/r/m.py", "/r/n.ipynb"]
