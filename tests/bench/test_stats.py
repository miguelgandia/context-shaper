import math
import random

from ctxshaper.bench.stats import (
    Trial,
    bootstrap_ci,
    pairs,
    relative_savings,
    verdict,
)


def T(task, arm, rep=0, cost=1.0, passed=True, error=None):
    return Trial(task, arm, rep, cost, passed, None, error)


def build(n, factor, arm="full", fail_arm=0, seed=1, jitter=0.02, extra=None):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        base = 1.0 + rng.random()
        out.append(T("t%d" % i, "A0", cost=base))
        c = base * factor * (1 + rng.uniform(-jitter, jitter))
        out.append(T("t%d" % i, arm, cost=c, passed=i >= fail_arm))
        if extra:
            out.append(T("t%d" % i, "A0p", cost=base * extra))
    return out


def test_pairs_drop_errored_and_unmatched():
    trials = [
        T("a", "A0"), T("a", "full"),
        T("b", "A0"), T("b", "full", error="timeout"),
        T("c", "A0"),
        T("d", "full"),
    ]
    ps = pairs(trials, "full")
    assert [(b.task_id, x.arm) for b, x in ps] == [("a", "full")]
    assert ps[0][0].arm == "A0"
    v = verdict(trials, "full", margin=0.1, seed=1)
    assert v.n_pairs == 1
    assert v.dropped == 3


def test_bootstrap_is_deterministic_for_seed():
    vals = [1.0, 2.0, 3.0, 4.0, 10.0]
    mean = lambda v: sum(v) / len(v)
    a = bootstrap_ci(vals, mean, n=500, seed=7)
    assert a == bootstrap_ci(vals, mean, n=500, seed=7)
    assert a != bootstrap_ci(vals, mean, n=500, seed=8)


def test_bootstrap_ci_brackets_point():
    vals = [float(i) for i in range(20)]
    p, lo, hi = bootstrap_ci(vals, lambda v: sum(v) / len(v), n=1000, seed=3)
    assert lo <= p <= hi


def test_relative_savings_ratio_of_sums():
    ps = [(T("a", "A0", cost=1.0), T("a", "m1", cost=0.5)),
          (T("b", "A0", cost=3.0), T("b", "m1", cost=1.5))]
    assert relative_savings(ps) == 0.5
    assert math.isnan(relative_savings([(T("a", "A0", cost=0.0), T("a", "m1", cost=0.0))]))


def test_clear_saving_meets_bar():
    v = verdict(build(20, 0.6, extra=1.01), "full", margin=0.1, seed=5)
    assert v.n_pairs == 20 and v.dropped == 0
    assert abs(v.noise - 0.01) < 1e-9
    assert v.meets_savings_bar
    assert v.non_inferior


def test_clear_saving_without_a0p_does_not_meet_bar():
    v = verdict(build(20, 0.6), "full", margin=0.1, seed=5)
    assert v.noise is None
    assert not v.meets_savings_bar
    assert v.non_inferior


def test_noise_above_savings_fails_bar():
    v = verdict(build(20, 0.7, extra=1.4), "full", margin=0.1, seed=5)
    assert abs(v.noise - 0.4) < 1e-9
    assert not v.meets_savings_bar


def test_quality_drop_fails_non_inferiority():
    v = verdict(build(20, 0.6, fail_arm=6), "full", margin=0.1, seed=5)
    assert v.pass_diff[0] == -0.3
    assert not v.non_inferior


def test_passed_none_counts_as_failure():
    trials = []
    for i in range(10):
        trials.append(T("t%d" % i, "A0"))
        trials.append(T("t%d" % i, "full", passed=None))
    v = verdict(trials, "full", margin=0.1, seed=1)
    assert v.pass_diff[0] == -1.0
    assert not v.non_inferior


def test_too_few_pairs_never_passes():
    v = verdict(build(1, 0.1), "full", margin=0.5, seed=1)
    assert v.n_pairs == 1
    assert not v.meets_savings_bar and not v.non_inferior
    assert all(math.isnan(x) for x in v.savings + v.pass_diff)
    v0 = verdict([], "full", margin=0.5, seed=1)
    assert not v0.meets_savings_bar and not v0.non_inferior


def test_nan_costs_do_not_raise():
    trials = [T("a", "A0", cost=0.0), T("a", "full", cost=0.0),
              T("b", "A0", cost=0.0), T("b", "full", cost=0.0)]
    v = verdict(trials, "full", margin=0.1, seed=1)
    assert not v.meets_savings_bar


def test_uncosted_trial_pair_is_dropped_not_zero_costed():
    trials = []
    for i in range(10):
        trials.append(T("t%d" % i, "A0", cost=1.0))
        trials.append(T("t%d" % i, "full", cost=1.0))
    trials.append(T("x", "A0", cost=1.0))
    trials.append(T("x", "full", cost=None))
    ps = pairs(trials, "full")
    assert len(ps) == 10
    assert all(a.cost_usd is not None for _, a in ps)
    assert relative_savings(ps) == 0.0
    v = verdict(trials, "full", margin=0.1, seed=1)
    assert v.n_pairs == 10 and v.dropped == 1
    assert v.savings[0] == 0.0
    assert not v.meets_savings_bar
