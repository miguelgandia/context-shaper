"""Attribute weighted token cost to categories of context content."""
from __future__ import annotations

import bisect
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from .transcripts import Context, Turn

WEIGHTS_MAIN = {"in": 1.0, "cw": 2.0, "cr": 0.1, "out": 5.0}
WEIGHTS_SUB = {"in": 1.0, "cw": 1.25, "cr": 0.1, "out": 5.0}
CPT_DEFAULT = 2.2
CPT = {"user:subagent_message": 2.45, "user:skill_body": 2.6, "attach:invoked_skills": 2.6,
       "attach:skill_listing": 2.6, "result:Grep": 2.0}
REBUILD_MIN_EXCESS = 2000
SCRATCH_MARKERS = ("/tmp/", ".claude/jobs", "scratchpad", ".claude/plans", ".claude/ctxshaper/scratch", ".ctxshaper/scratch")
CATEGORIES = ("orchestration.reports", "orchestration.prompts", "orchestration.handback",
              "orchestration.briefs", "rebuilds", "fixed.subagent_startup", "files", "skills",
              "compaction.post")
_REPORT_ITEMS = ("user:subagent_message", "user:task_notification")
_SKILL_ITEMS = ("user:skill_body", "attach:invoked_skills", "attach:skill_listing")
_DELEGATION = ("Agent", "Task")


@dataclass
class Profile:
    total_wt: float
    wt_by_group: dict[str, float]
    n_main: int
    n_sub: int
    n_fork: int
    shares: dict[str, float]
    startup_tokens: dict[str, list[int]]
    startup_wt: dict[str, float]
    rebuild_wt: dict[str, float]
    delegations: Counter
    handback_tokens: list[int]
    bad_lines: int
    versions: Counter
    window_days: Optional[int]


def _weights(c: Context) -> dict[str, float]:
    return WEIGHTS_MAIN if c.kind == "main" else WEIGHTS_SUB


def _usage_cost(t: Turn, w: dict[str, float]) -> float:
    return t.inp * w["in"] + t.cw * w["cw"] + t.cr * w["cr"] + t.out * w["out"]


def context_cost(c: Context) -> float:
    w = _weights(c)
    return sum(_usage_cost(t, w) for t in c.turns)


def presence_cost(tokens: float, turns_present: int, cw_weight: float) -> float:
    if turns_present < 1:
        return 0.0
    return cw_weight * tokens + 0.1 * tokens * (turns_present - 1)


def _tokens(kind: str, chars: int) -> float:
    return chars / CPT.get(kind, CPT_DEFAULT)


def _ctx_size(t: Turn) -> int:
    return t.inp + t.cw + t.cr


def _is_scratch(path: Optional[str]) -> bool:
    return bool(path) and any(m in path for m in SCRATCH_MARKERS)


def _group(c: Context) -> str:
    if c.kind == "main":
        return "main"
    return "fork" if c.agent_type == "fork" else "sub"


def _rebuild_excess(c: Context) -> list[float]:
    bounds = sorted(b.turn for b in c.compactions)
    w = _weights(c)
    found = []
    prev_idx = None
    for i, t in enumerate(c.turns):
        if _ctx_size(t) == 0:
            continue
        pi, prev_idx = prev_idx, i
        if pi is None or any(pi < b <= i for b in bounds):
            continue
        new_tokens = max(0, _ctx_size(t) - _ctx_size(c.turns[pi]))
        excess = max(0, t.cw - new_tokens)
        if excess > REBUILD_MIN_EXCESS:
            found.append(excess * (w["cw"] - 0.1))
    return found


def build_profile(contexts: list[Context], window_days: Optional[int]) -> Profile:
    wt_by_group = {"main": 0.0, "sub": 0.0, "fork": 0.0}
    counts = {"main": 0, "sub": 0, "fork": 0}
    cat = dict.fromkeys(CATEGORIES, 0.0)
    startup_tokens: dict[str, list[int]] = {}
    startup_wt: dict[str, float] = {}
    rebuild_wt = {"main": 0.0, "sub": 0.0}
    delegations: Counter = Counter()
    handback_tokens: list[int] = []
    versions: Counter = Counter()
    bad_lines = 0

    for c in contexts:
        group = _group(c)
        counts[group] += 1
        wt_by_group[group] += context_cost(c)
        versions.update(c.versions)
        bad_lines += c.bad_lines
        n = len(c.turns)
        if not n:
            continue
        w = _weights(c)
        cw_w = w["cw"]
        bounds = sorted(b.turn for b in c.compactions)

        def end_of(t: int) -> int:
            k = bisect.bisect_right(bounds, t)
            return bounds[k] if k < len(bounds) else n

        t0 = c.turns[0]
        first = _ctx_size(t0)
        seg0 = bounds[0] if bounds else n
        if c.kind == "sub" and group != "fork" and not c.inherited_turns:
            wt = t0.inp + cw_w * t0.cw + 0.1 * t0.cr + 0.1 * first * max(0, seg0 - 1)
            cat["fixed.subagent_startup"] += wt
            startup_tokens.setdefault(c.agent_type, []).append(first)
            startup_wt[c.agent_type] = startup_wt.get(c.agent_type, 0.0) + wt

        for i, comp in enumerate(sorted(c.compactions, key=lambda x: x.turn)):
            nxt = bounds[i + 1] if i + 1 < len(bounds) else n
            cat["compaction.post"] += presence_cost(comp.post or 0, nxt - comp.turn, cw_w)

        for excess_wt in _rebuild_excess(c):
            rebuild_wt[c.kind] += excess_wt

        for tc in c.tools:
            present = end_of(tc.turn) - tc.turn - 1
            in_tokens = tc.input_chars / CPT_DEFAULT
            res_tokens = _tokens("result:" + tc.name, tc.result_chars)
            if tc.name in _DELEGATION:
                cat["orchestration.reports"] += presence_cost(res_tokens, present, cw_w)
                if c.kind == "main":
                    delegations[tc.subagent_type or "(untyped)"] += 1
            if tc.name in _DELEGATION or tc.name == "SendMessage":
                cat["orchestration.prompts"] += 5.0 * in_tokens + presence_cost(in_tokens, present, cw_w)
            if tc.is_handback:
                cat["orchestration.handback"] += 5.0 * in_tokens
                handback_tokens.append(round(in_tokens))
            if tc.name == "Write" and _is_scratch(tc.file_target):
                cat["orchestration.briefs"] += 5.0 * in_tokens + presence_cost(in_tokens, present, cw_w)
            if tc.name in ("Read", "Bash") and tc.file_target:
                cat["files"] += presence_cost(res_tokens, present, cw_w)

        for item in c.items:
            if item.turn <= 0 or item.turn >= n:
                continue
            tokens = _tokens(item.kind, item.chars)
            if item.kind in _REPORT_ITEMS:
                cat["orchestration.reports"] += presence_cost(
                    tokens, end_of(item.turn) - item.turn, cw_w)
            elif item.kind in _SKILL_ITEMS:
                cat["skills"] += presence_cost(tokens, end_of(item.turn) - item.turn, cw_w)

    cat["rebuilds"] = rebuild_wt["main"] + rebuild_wt["sub"]
    total = sum(wt_by_group.values())
    shares = {k: (v / total if total else 0.0) for k, v in cat.items()}
    return Profile(total_wt=total, wt_by_group=wt_by_group, n_main=counts["main"],
                   n_sub=counts["sub"], n_fork=counts["fork"], shares=shares,
                   startup_tokens=startup_tokens, startup_wt=startup_wt, rebuild_wt=rebuild_wt,
                   delegations=delegations, handback_tokens=handback_tokens, bad_lines=bad_lines,
                   versions=versions, window_days=window_days)
