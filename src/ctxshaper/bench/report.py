import math
from typing import Dict, List, Optional, Tuple

from ctxshaper.bench.stats import ArmVerdict

HONEST_LIMIT = ("~20 tasks can't detect small quality losses (0 failures in 20 bounds risk only at 13.9%). "
                "A pass authorizes a larger run and the field pilot, not a public claim.")


def _num(x: Optional[float]) -> bool:
    return x is not None and not math.isnan(x)


def _pct(x: Optional[float]) -> str:
    return "%.1f%%" % (x * 100) if _num(x) else "n/a"


def _ci(t: Tuple[float, float, float]) -> str:
    return "%s (95%% CI %s to %s)" % (_pct(t[0]), _pct(t[1]), _pct(t[2]))


def _yn(b: bool) -> str:
    return "yes" if b else "no"


def _margin_line(registered, used) -> Optional[str]:
    reg = registered if isinstance(registered, (int, float)) and _num(registered) else None
    if used is None or (reg is not None and used == reg):
        return "margin: %g" % reg if reg is not None else None
    if reg is None:
        return "margin: %g" % used
    return "margin: %g (overrides pre-registered %g)" % (used, reg)


def render_report(verdicts: List[ArmVerdict], errors: Dict[str, int], run_meta: dict,
                  margin: Optional[float] = None) -> str:
    """margin: the margin actually used; run_meta["margin"] is the pre-registered one."""
    lines: List[str] = []
    if not any(v.meets_savings_bar and v.non_inferior for v in verdicts):
        lines.append("No arm passed. No savings claim.")
        lines.append("")
    head = "Workload: %s" % run_meta.get("workload", "unknown")
    if run_meta.get("seed") is not None:
        head += " (seed %s)" % run_meta["seed"]
    lines.append(head)
    lines.append("model: %s, permission mode: %s, claude: %s" % (
        run_meta.get("model", "unknown"), run_meta.get("permission_mode", "unknown"),
        run_meta.get("claude_version", "unknown")))
    mline = _margin_line(run_meta.get("margin"), margin)
    if mline:
        lines.append(mline)
    for v in verdicts:
        lines.append("")
        lines.append("Arm %s vs A0" % v.arm)
        lines.append("  pairs used: %d, dropped: %d" % (v.n_pairs, v.dropped))
        lines.append("  savings: " + _ci(v.savings))
        lines.append("  pass-rate difference: " + _ci(v.pass_diff))
        noise = _pct(v.noise) if v.noise is not None else "n/a (no A0p trials; savings bar cannot pass)"
        lines.append("  noise (A0p vs A0): " + noise)
        lines.append("  meets savings bar: " + _yn(v.meets_savings_bar))
        lines.append("  non-inferior: " + _yn(v.non_inferior))
    lines.append("")
    lines.append("Errors per arm:")
    if errors:
        for arm in sorted(errors):
            lines.append("  %s: %d" % (arm, errors[arm]))
    else:
        lines.append("  none recorded")
    lines.append("")
    lines.append(HONEST_LIMIT)
    return "\n".join(lines) + "\n"
