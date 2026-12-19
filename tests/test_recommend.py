from collections import Counter

import pytest

from ctxshaper.profile import Profile
from ctxshaper.recommend import recommend


def make_profile(n_main=20, shares=None, startup_tokens=None, startup_wt=None, delegations=None):
    return Profile(
        total_wt=1e6, wt_by_group={"main": 1e6, "sub": 0.0, "fork": 0.0},
        n_main=n_main, n_sub=10, n_fork=0, shares=shares or {},
        startup_tokens=startup_tokens or {}, startup_wt=startup_wt or {},
        rebuild_wt={"main": 0.0, "sub": 0.0}, delegations=Counter(delegations or {}),
        handback_tokens=[], bad_lines=0, versions=Counter(), window_days=30)


def by_module(verdicts):
    return {v.module: v for v in verdicts}


def heavy_gp(median):
    return make_profile(
        shares={"fixed.subagent_startup": 0.045},
        startup_tokens={"general-purpose": [median - 1000, median, median + 1000] * 2},
        startup_wt={"general-purpose": 1000.0},
        delegations={"(untyped)": 6})


def test_m1_applies_with_heavy_general_purpose():
    m1 = by_module(recommend(heavy_gp(33000)))["M1"]
    assert m1.applies
    assert m1.lever_share == pytest.approx(0.045)
    assert m1.upside_low == pytest.approx(0.01125)
    assert m1.upside_high == pytest.approx(0.027)
    assert "33,000" in m1.reason


def test_m1_off_when_lean_already():
    m1 = by_module(recommend(heavy_gp(9000)))["M1"]
    assert not m1.applies


def test_m1_fraction_and_lean_median():
    p = make_profile(
        shares={"fixed.subagent_startup": 0.04},
        startup_tokens={"general-purpose": [30000] * 5, "investigator": [8000, 10000]},
        startup_wt={"general-purpose": 300.0, "investigator": 100.0},
        delegations={"general-purpose": 5})
    m1 = by_module(recommend(p))["M1"]
    assert m1.applies
    assert m1.lever_share == pytest.approx(0.03)
    assert "9,000" in m1.reason


def test_m1_off_with_few_delegations():
    p = heavy_gp(33000)
    p.delegations = Counter({"(untyped)": 4})
    assert not by_module(recommend(p))["M1"].applies


def test_m2_upside_formula():
    p = make_profile(shares={"orchestration.reports": 0.046, "orchestration.briefs": 0.038,
                             "orchestration.prompts": 0.021})
    m2 = by_module(recommend(p))["M2"]
    assert m2.applies
    assert m2.lever_share == pytest.approx(0.105)
    assert m2.upside_low == pytest.approx(0.0176)
    assert m2.upside_high == pytest.approx(0.0554)


def test_m2_off_below_threshold():
    p = make_profile(shares={"orchestration.reports": 0.015, "orchestration.briefs": 0.05})
    assert not by_module(recommend(p))["M2"].applies


def test_not_enough_sessions():
    p = heavy_gp(33000)
    p.n_main = 9
    for v in recommend(p):
        assert not v.applies
        assert v.reason == "not enough sessions in the window (9)"
