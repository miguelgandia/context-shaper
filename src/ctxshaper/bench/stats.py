"""Paired statistics and verdicts for the A/B harness (pure, no I/O)."""
import math
import random
from dataclasses import dataclass
from typing import Callable, List, Optional, Set, Tuple

NAN = float("nan")


@dataclass(frozen=True)
class Trial:
    task_id: str
    arm: str
    rep: int
    cost_usd: Optional[float]
    passed: Optional[bool]
    score: Optional[float]
    error: Optional[str]


def pairs(trials: List[Trial], arm: str, base: str = "A0") -> List[Tuple[Trial, Trial]]:
    """Return (base, arm) trial pairs matched on (task_id, rep), both error-free and costed."""
    base_by_key = {}
    arm_by_key = {}
    for t in trials:
        if t.error is not None or t.cost_usd is None:
            continue
        if t.arm == base:
            base_by_key.setdefault((t.task_id, t.rep), t)
        elif t.arm == arm:
            arm_by_key.setdefault((t.task_id, t.rep), t)
    return [(base_by_key[k], arm_by_key[k]) for k in sorted(base_by_key) if k in arm_by_key]


def relative_savings(prs) -> float:
    """1 - sum(arm cost) / sum(base cost); NaN when the base cost sum is 0."""
    base = sum(b.cost_usd for b, _ in prs)
    arm = sum(a.cost_usd for _, a in prs)
    if base == 0:
        return NAN
    return 1.0 - arm / base


def _pass_diff(prs) -> float:
    if not prs:
        return NAN
    total = sum(int(bool(a.passed)) - int(bool(b.passed)) for b, a in prs)
    return total / len(prs)


def bootstrap_ci(
    values: list,
    stat: Callable[[list], float],
    *,
    n: int = 10000,
    seed: int,
    level: float = 0.95,
) -> Tuple[float, float, float]:
    """Percentile bootstrap; returns (point, low, high). Resamples items of values."""
    point = stat(values)
    if not values:
        return (point, NAN, NAN)
    rng = random.Random(seed)
    size = len(values)
    stats = []
    for _ in range(n):
        sample = [values[rng.randrange(size)] for _ in range(size)]
        stats.append(stat(sample))
    if any(math.isnan(s) for s in stats):
        return (point, NAN, NAN)
    stats.sort()
    alpha = (1.0 - level) / 2.0
    lo = min(max(int(math.floor(alpha * n)), 0), n - 1)
    hi = min(max(int(math.ceil((1.0 - alpha) * n)) - 1, 0), n - 1)
    return (point, stats[lo], stats[hi])


@dataclass
class ArmVerdict:
    arm: str
    n_pairs: int
    dropped: int
    savings: Tuple[float, float, float]
    pass_diff: Tuple[float, float, float]
    noise: Optional[float]
    meets_savings_bar: bool
    non_inferior: bool


def _keys(trials: List[Trial], arm: str) -> Set[Tuple[str, int]]:
    return {(t.task_id, t.rep) for t in trials if t.arm == arm}


def _gt(a: float, b: float) -> bool:
    return not (math.isnan(a) or math.isnan(b)) and a > b


def verdict(trials: List[Trial], arm: str, *, margin: float, seed: int) -> ArmVerdict:
    prs = pairs(trials, arm)
    used = {(b.task_id, b.rep) for b, _ in prs}
    dropped = len((_keys(trials, arm) | _keys(trials, "A0")) - used)

    noise = None  # type: Optional[float]
    if any(t.arm == "A0p" for t in trials):
        noise = abs(relative_savings(pairs(trials, "A0p")))

    if len(prs) < 2:
        nan3 = (NAN, NAN, NAN)
        return ArmVerdict(arm, len(prs), dropped, nan3, nan3, noise, False, False)

    savings = bootstrap_ci(prs, relative_savings, seed=seed)
    diff = bootstrap_ci(prs, _pass_diff, seed=seed)
    # The bar needs a measured noise floor: without A0p trials noise is None and the bar cannot pass.
    meets = _gt(savings[1], 0.10) and noise is not None and _gt(savings[1], noise)
    non_inf = _gt(diff[1], -margin)
    return ArmVerdict(arm, len(prs), dropped, savings, diff, noise, meets, non_inf)
