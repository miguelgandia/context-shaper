"""Turn a cost profile into per-module verdicts."""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from .profile import Profile

LEAN_TYPES = {"investigator", "test-runner", "implementer", "reviewer"}

MIN_MAIN_CONTEXTS = 10
M1_MIN_DELEGATIONS = 5
M1_MIN_MEDIAN_TOKENS = 15000
M1_MIN_LEVER = 0.01
M1_UPSIDE = (0.25, 0.60)
M2_MIN_REPORTS = 0.02
M2_REPORTS_UPSIDE = (0.30, 0.70)
M2_BRIEFS_UPSIDE = (0.10, 0.50)
M2_PROMPTS_UPSIDE = (0.0, 0.20)
_GENERAL = ("general-purpose", "(untyped)")


@dataclass
class Verdict:
    module: str
    applies: bool
    lever_share: float
    upside_low: float
    upside_high: float
    reason: str


def _median(p: Profile, types) -> float:
    values = [v for t in types for v in p.startup_tokens.get(t, [])]
    return statistics.median(values) if values else 0.0


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _m1(p: Profile) -> Verdict:
    total = sum(p.startup_wt.values())
    general = sum(p.startup_wt.get(t, 0.0) for t in _GENERAL)
    lever = p.shares.get("fixed.subagent_startup", 0.0) * (general / total if total else 0.0)
    delegations = sum(p.delegations.get(t, 0) for t in _GENERAL)
    median = _median(p, _GENERAL)
    lean = _median(p, LEAN_TYPES & set(p.startup_tokens))
    lean_note = f"; lean agents start at a median of {lean:,.0f} tokens" if lean else ""
    applies = (delegations >= M1_MIN_DELEGATIONS and median >= M1_MIN_MEDIAN_TOKENS
               and lever >= M1_MIN_LEVER)
    if applies:
        reason = (f"general-purpose agents start at a median of {median:,.0f} tokens "
                  f"over {delegations} delegations{lean_note}")
    elif delegations < M1_MIN_DELEGATIONS:
        reason = f"only {delegations} general-purpose delegations in the window"
    elif median < M1_MIN_MEDIAN_TOKENS:
        reason = (f"general-purpose agents already start lean "
                  f"(median {median:,.0f} tokens){lean_note}")
    else:
        reason = f"startup lever is only {_pct(lever)} of cost"
    return Verdict("M1", applies, lever, lever * M1_UPSIDE[0], lever * M1_UPSIDE[1], reason)


def _m2(p: Profile) -> Verdict:
    reports = p.shares.get("orchestration.reports", 0.0)
    briefs = p.shares.get("orchestration.briefs", 0.0)
    prompts = p.shares.get("orchestration.prompts", 0.0)
    parts = ((reports, M2_REPORTS_UPSIDE), (briefs, M2_BRIEFS_UPSIDE), (prompts, M2_PROMPTS_UPSIDE))
    low = sum(s * u[0] for s, u in parts)
    high = sum(s * u[1] for s, u in parts)
    applies = reports >= M2_MIN_REPORTS
    reason = (f"subagent reports are {_pct(reports)} of cost" if applies else
              f"subagent reports are only {_pct(reports)} of cost")
    return Verdict("M2", applies, reports + briefs + prompts, low, high, reason)


def recommend(p: Profile) -> list[Verdict]:
    if p.n_main < MIN_MAIN_CONTEXTS:
        reason = f"not enough sessions in the window ({p.n_main})"
        return [Verdict(m, False, 0.0, 0.0, 0.0, reason) for m in ("M1", "M2")]
    return [_m1(p), _m2(p)]
