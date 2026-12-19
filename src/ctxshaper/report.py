"""Render the doctor report and its anonymized aggregate export."""
from __future__ import annotations

import statistics
from typing import Iterable

from . import __version__
from .health import Health
from .profile import Profile
from .recommend import LEAN_TYPES, Verdict

SCHEMA = "ctxshaper-profile/1"
BUILTIN_TYPES = {"general-purpose", "Explore", "Plan", "fork"} | LEAN_TYPES
EXPORT_TYPES = BUILTIN_TYPES | {"(untyped)"}
OTHER = "other"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _kilo(tokens: float) -> str:
    return f"{tokens / 1000:.1f}K"


def _wt(x: float) -> str:
    for unit, size in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if x >= size:
            return f"{x / size:.2f}{unit}"
    return f"{x:.0f}"


def _group(types: Iterable[str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for t in types:
        groups.setdefault(t if t in BUILTIN_TYPES else OTHER, []).append(t)
    return groups


def _startup_median(p: Profile, names: list[str]) -> float:
    values = [v for n in names for v in p.startup_tokens.get(n, [])]
    return statistics.median(values) if values else 0.0


def _line(label: str, share: float, detail: str = "") -> str:
    text = f"  {label:<32}{_pct(share):>6}"
    return f"{text}   {detail}" if detail else text


def _startup_detail(p: Profile) -> str:
    parts = []
    for t in sorted(p.startup_tokens):
        if t in ("general-purpose",) or t in LEAN_TYPES:
            parts.append(f"{t} median {_kilo(_startup_median(p, [t]))}")
    return " · ".join(parts)


def _module_line(v: Verdict) -> str:
    status = "applies" if v.applies else "does not apply"
    text = f"  {v.module} {_NAMES[v.module]:<18}{status:<15}"
    if not v.applies:
        text += "· "
    if v.applies:
        text += f"upside {v.upside_low * 100:.1f}–{_pct(v.upside_high)} (est.)"
        if v.module == "M1":
            text += f"   {v.reason}"
    else:
        text += v.reason
    return text.rstrip()


_NAMES = {"M1": "lean agents", "M2": "report contract"}


def _module_state(h: Health, key: str) -> str:
    if key in h.disabled:
        return "disabled"
    return "on" if h.installed.get(key) else "off"


def _health_line(h: Health, p: Profile) -> str:
    parts = [f"Claude Code {h.claude_version or 'unknown'}",
             f"M1 {_module_state(h, 'm1')}", f"M2 {_module_state(h, 'm2')}"]
    parts.append("no conflicts" if not h.conflicts else f"{len(h.conflicts)} conflict(s)")
    parts.append("retired: " + (", ".join(h.retired) if h.retired else "none"))
    parts.append(f"{p.bad_lines} unreadable lines")
    return "  " + " · ".join(parts)


def render(p: Profile, verdicts: list[Verdict], h: Health, scope: str) -> str:
    s = p.shares
    days = p.window_days if p.window_days is not None else "all"
    window = f"last {days} days" if p.window_days is not None else "all time"
    rows = [
        ("orchestration text in parent",
         sum(s.get(k, 0.0) for k in ("orchestration.reports", "orchestration.briefs",
                                     "orchestration.prompts", "orchestration.handback")),
         "reports {} · briefs {} · prompts {} · handback {}".format(
             *(f"{s.get(k, 0.0) * 100:.1f}" for k in ("orchestration.reports", "orchestration.briefs",
                                                      "orchestration.prompts",
                                                      "orchestration.handback")))),
        ("cache rebuilds", s.get("rebuilds", 0.0),
         "main {:.1f} · subagents {:.1f}".format(
             *(100 * p.rebuild_wt.get(k, 0.0) / p.total_wt if p.total_wt else 0.0
               for k in ("main", "sub")))),
        ("files read", s.get("files", 0.0), ""),
        ("subagent startup", s.get("fixed.subagent_startup", 0.0), _startup_detail(p)),
        ("skill text", s.get("skills", 0.0), ""),
        ("after compaction", s.get("compaction.post", 0.0), ""),
    ]
    rows.sort(key=lambda r: -r[1])
    lines = [f"context cost profile — {scope}, {window}",
             f"  {p.n_main} main sessions · {p.n_sub} subagent contexts · {p.n_fork} forks"
             f" · {_wt(p.total_wt)} wt"]
    lines += [_line(*r) for r in rows]
    lines.append("  (shares overlap slightly; sibling re-reads and unused skills are not measured yet)")
    lines.append("modules")
    lines += [_module_line(v) for v in verdicts]
    lines.append("health")
    lines.append(_health_line(h, p))
    lines += [f"  {c}" for c in h.conflicts]
    lines += [f"  {n}" for n in h.notes]
    return "\n".join(lines)


def _grouped_counts(counter) -> dict[str, int]:
    out: dict[str, int] = {}
    for t, n in counter.items():
        key = t if t in EXPORT_TYPES else OTHER
        out[key] = out.get(key, 0) + n
    return out


def export(p: Profile, verdicts: list[Verdict], h: Health) -> dict:
    medians = {key: round(_startup_median(p, names))
               for key, names in _group(p.startup_tokens).items()}
    return {
        "schema": SCHEMA,
        "kit_version": __version__,
        "window_days": p.window_days,
        "counts": {"main": p.n_main, "sub": p.n_sub, "fork": p.n_fork},
        "total_wt": round(p.total_wt),
        "shares": {k: round(v, 4) for k, v in p.shares.items()},
        "startup_median": medians,
        "rebuild_wt": {k: round(v) for k, v in p.rebuild_wt.items()},
        "delegations": _grouped_counts(p.delegations),
        "verdicts": [{"module": v.module, "applies": v.applies,
                      "lever_share": round(v.lever_share, 4),
                      "upside_low": round(v.upside_low, 4),
                      "upside_high": round(v.upside_high, 4)} for v in verdicts],
        "claude_version": h.claude_version,
    }
