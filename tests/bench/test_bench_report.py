import math

from ctxshaper.bench.report import render_report
from ctxshaper.bench.stats import ArmVerdict

META = {"workload": "wl", "seed": 0, "margin": 0.1}
SENTENCE = ("~20 tasks can't detect small quality losses (0 failures in 20 bounds risk only at 13.9%). "
            "A pass authorizes a larger run and the field pilot, not a public claim.")


def v(arm="full", sav=True, ni=True, n=5, dropped=0, point=0.25):
    return ArmVerdict(arm=arm, n_pairs=n, dropped=dropped, savings=(point, 0.15, 0.35),
                      pass_diff=(0.0, -0.05, 0.05), noise=0.02, meets_savings_bar=sav, non_inferior=ni)


def test_report_contains_honest_limit():
    out = render_report([v()], {"A0": 0, "full": 0}, META)
    assert out.rstrip().endswith(SENTENCE)
    assert "No arm passed" not in out
    assert "meets savings bar: yes" in out and "non-inferior: yes" in out
    assert "25.0%" in out


def test_report_no_claim_when_nothing_passes():
    out = render_report([v(sav=False)], {}, META)
    assert out.splitlines()[0] == "No arm passed. No savings claim."
    assert "meets savings bar: no" in out
    assert out.rstrip().endswith(SENTENCE)


def test_report_lists_dropped_pairs_and_errors():
    nan = float("nan")
    bad = ArmVerdict("m1", 3, 2, (nan, nan, nan), (nan, nan, nan), None, False, False)
    out = render_report([bad], {"A0": 1, "m1": 2}, META)
    assert "pairs used: 3" in out and "dropped: 2" in out
    assert "n/a" in out and "nan" not in out.lower()
    assert "m1: 2" in out and "A0: 1" in out


def test_report_noise_missing_without_a0p():
    nov = ArmVerdict("full", 5, 0, (0.25, 0.15, 0.35), (0.0, -0.05, 0.05), None, False, True)
    out = render_report([nov], {}, META)
    assert "noise (A0p vs A0): n/a (no A0p trials; savings bar cannot pass)" in out
