from collections import Counter
from pathlib import Path

from ctxshaper.profile import (CPT, CPT_DEFAULT, WEIGHTS_MAIN, WEIGHTS_SUB, build_profile,
                               context_cost, presence_cost)
from ctxshaper.transcripts import Compaction, Context, Item, ToolCall, Turn


def turn(mid="m", inp=0, cw=0, cr=0, out=0):
    return Turn(mid, inp, cw, cr, out, None, None)


def ctx(kind="main", agent_type=None, turns=None, **kw):
    return Context(path=Path("x.jsonl"), kind=kind, session="s", parent=None,
                   agent_type=agent_type or ("main" if kind == "main" else "general-purpose"),
                   project_dir="p", turns=turns if turns is not None else [], **kw)


def call(turn_idx, name, **kw):
    base = dict(turn=turn_idx, name=name, input_chars=0, result_chars=0, subagent_type=None,
                prompt_chars=0, file_target=None, is_handback=False)
    base.update(kw)
    return ToolCall(**base)


def flat(n, **kw):
    return [turn("m%d" % i, **kw) for i in range(n)]


def test_context_cost_main_and_sub_weights():
    t = turn(inp=10, cw=100, cr=1000, out=20)
    assert context_cost(ctx("main", turns=[t])) == 410
    assert context_cost(ctx("sub", turns=[t])) == 335
    assert WEIGHTS_MAIN["cw"] == 2.0 and WEIGHTS_SUB["cw"] == 1.25
    assert CPT_DEFAULT == 2.2 and CPT["result:Grep"] == 2.0


def test_presence_cost():
    assert presence_cost(1000, 11, 2.0) == 2000 + 0.1 * 1000 * 10
    assert presence_cost(1000, 0, 2.0) == 0


def test_report_share_stops_at_compaction():
    c = ctx(turns=flat(10, cr=100), items=[Item(2, "user:subagent_message", 2200)],
            compactions=[Compaction(6, None, None, "auto")])
    p = build_profile([c], None)
    tokens = 2200 / 2.45
    # re-baseline method: a user item is present from its turn up to the compaction boundary (6 - 2)
    expected = presence_cost(tokens, 4, 2.0)
    assert abs(p.shares["orchestration.reports"] * p.total_wt - expected) < 1e-6


def test_agent_result_counts_as_report():
    c = ctx(turns=flat(5, cr=100), tools=[call(1, "Agent", result_chars=2200)])
    p = build_profile([c], None)
    assert abs(p.shares["orchestration.reports"] * p.total_wt - presence_cost(1000, 3, 2.0)) < 1e-6


def test_prompts_and_handback_use_output_weight():
    main = ctx(turns=flat(4, cr=100), tools=[call(1, "Agent", input_chars=2200)])
    sub = ctx("sub", turns=flat(3, cr=100), tools=[call(1, "SubagentHandback", input_chars=4400, is_handback=True)])
    p = build_profile([main, sub], None)
    total = p.total_wt
    assert abs(p.shares["orchestration.prompts"] * total - (5 * 1000 + presence_cost(1000, 2, 2.0))) < 1e-6
    assert abs(p.shares["orchestration.handback"] * total - 5 * 2000) < 1e-6
    assert p.handback_tokens == [2000]


def test_briefs_only_for_scratch_writes():
    c = ctx(turns=flat(4, cr=100), tools=[
        call(0, "Write", input_chars=2200, file_target="/tmp/brief.md"),
        call(0, "Write", input_chars=2200, file_target="/repo/src/a.py")])
    p = build_profile([c], None)
    assert abs(p.shares["orchestration.briefs"] * p.total_wt - (5000 + presence_cost(1000, 3, 2.0))) < 1e-6


def test_briefs_count_new_and_legacy_scratch_dirs():
    def briefs(target):
        c = ctx(turns=flat(4, cr=100), tools=[call(0, "Write", input_chars=2200, file_target=target)])
        p = build_profile([c], None)
        return p.shares["orchestration.briefs"] * p.total_wt

    expected = briefs("/tmp/brief.md")
    assert expected > 0
    assert briefs("/repo/.ctxshaper/scratch/report-a.md") == expected
    assert briefs("/repo/.claude/ctxshaper/scratch/report-b.md") == expected


def test_files_and_skills():
    c = ctx(turns=flat(5, cr=100), tools=[call(1, "Read", result_chars=2200, file_target="/a"),
                                         call(1, "Bash", result_chars=2200)],
            items=[Item(1, "user:skill_body", 2600)])
    p = build_profile([c], None)
    assert abs(p.shares["files"] * p.total_wt - presence_cost(1000, 3, 2.0)) < 1e-6
    assert abs(p.shares["skills"] * p.total_wt - presence_cost(1000, 4, 2.0)) < 1e-6


def test_compaction_post_presence():
    c = ctx(turns=flat(10, cr=100), compactions=[Compaction(4, 90000, 5000, "auto")])
    p = build_profile([c], None)
    assert abs(p.shares["compaction.post"] * p.total_wt - presence_cost(5000, 6, 2.0)) < 1e-6


def test_rebuild_detected_only_above_2000():
    big = ctx(turns=[turn("a", cr=50000), turn("b", cw=52000, cr=0)])
    # ctx 50k -> 52k: delta 2000, excess 50000
    p = build_profile([big], None)
    assert p.rebuild_wt["main"] == 50000 * 1.9 and p.rebuild_wt["sub"] == 0
    small = ctx("sub", turns=[turn("a", cr=50000), turn("b", cw=2500, cr=49000)])
    # ctx 50000 -> 51500: delta 1500, excess 1000
    assert build_profile([small], None).rebuild_wt == {"main": 0.0, "sub": 0.0}
    mid = ctx("sub", turns=[turn("a", cr=50000), turn("b", cw=4000, cr=47500)])
    # delta 1500, excess 2500
    assert build_profile([mid], None).rebuild_wt["sub"] == 2500 * 1.15


def test_rebuild_not_counted_across_compaction():
    c = ctx(turns=[turn("a", cr=50000), turn("b", cw=52000)], compactions=[Compaction(1, None, None, "auto")])
    assert build_profile([c], None).rebuild_wt["main"] == 0


def test_startup_tokens_by_type_excludes_inherited_and_fork():
    gp = ctx("sub", "general-purpose", [turn("g", cw=33000)] + flat(2, cr=33000))
    inv = ctx("sub", "investigator", [turn("i", cw=8700)])
    fork = ctx("sub", "fork", [turn("f", cw=9000)])
    inh = ctx("sub", "Explore", [turn("e", cw=7000)], inherited_turns=3)
    p = build_profile([gp, inv, fork, inh], None)
    assert p.startup_tokens == {"general-purpose": [33000], "investigator": [8700]}
    assert p.startup_wt["investigator"] == 1.25 * 8700
    assert p.startup_wt["general-purpose"] == 1.25 * 33000 + 0.1 * 33000 * 2
    assert p.n_sub == 3 and p.n_fork == 1 and p.n_main == 0
    assert set(p.wt_by_group) == {"main", "sub", "fork"}


def test_delegations_count_untyped():
    c = ctx(turns=flat(3), tools=[call(0, "Agent", subagent_type=None),
                                 call(1, "Agent", subagent_type="general-purpose"),
                                 call(2, "Task", subagent_type="Explore")])
    sub = ctx("sub", turns=flat(2), tools=[call(0, "Agent", subagent_type="Explore")])
    p = build_profile([c, sub], 30)
    assert p.delegations == Counter({"(untyped)": 1, "general-purpose": 1, "Explore": 1})
    assert p.window_days == 30


def test_shares_sum_reasonable_and_metadata():
    c = ctx(turns=flat(6, inp=5, cw=1000, cr=20000, out=500), bad_lines=2, versions=Counter({"1.0": 3}),
            tools=[call(1, "Agent", input_chars=500, result_chars=900, subagent_type="x"),
                   call(2, "Read", result_chars=4000, file_target="/f")],
            items=[Item(1, "user:subagent_message", 900), Item(2, "attach:skill_listing", 2000)])
    sub = ctx("sub", turns=flat(3, cw=3000, cr=5000, out=200), versions=Counter({"1.0": 1}), bad_lines=1)
    p = build_profile([c, sub], None)
    assert all(0 <= v <= 1 for v in p.shares.values())
    assert sum(p.shares.values()) <= 1.2
    assert p.bad_lines == 3 and p.versions == Counter({"1.0": 4})
    assert abs(p.total_wt - sum(p.wt_by_group.values())) < 1e-9


def test_empty_input():
    p = build_profile([], None)
    assert p.total_wt == 0 and all(v == 0 for v in p.shares.values())
