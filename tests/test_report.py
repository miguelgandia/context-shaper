import json
from collections import Counter

from conftest import asst, write_session
from ctxshaper.cli import main
from ctxshaper.health import Health
from ctxshaper.profile import Profile
from ctxshaper.recommend import Verdict
from ctxshaper.report import export, render


def make_profile():
    return Profile(
        total_wt=1.84e9, wt_by_group={"main": 1.0e9, "sub": 0.8e9, "fork": 0.04e9},
        n_main=41, n_sub=612, n_fork=9,
        shares={"orchestration.reports": 0.041, "orchestration.prompts": 0.024,
                "orchestration.handback": 0.017, "orchestration.briefs": 0.03,
                "rebuilds": 0.109, "fixed.subagent_startup": 0.041, "files": 0.12,
                "skills": 0.052, "compaction.post": 0.048},
        startup_tokens={"general-purpose": [31000, 32600], "investigator": [8900],
                        "secret-agent": [5000]},
        startup_wt={}, rebuild_wt={"main": 0.062 * 1.84e9, "sub": 0.047 * 1.84e9},
        delegations=Counter({"general-purpose": 20, "secret-agent": 4, "(untyped)": 1}),
        handback_tokens=[], bad_lines=0, versions=Counter({"2.1.352": 5}), window_days=30)


def make_verdicts():
    return [Verdict("M1", True, 0.04, 0.01, 0.025, "general-purpose starts at 31.8K tokens here"),
            Verdict("M2", True, 0.1, 0.016, 0.052, "subagent reports are 4.1% of cost")]


def make_health():
    return Health(claude_version="2.1.352", installed={"m1": False, "m2": False},
                  disabled=set(), conflicts=[], retired=[])


def test_render_contains_sections():
    out = render(make_profile(), make_verdicts(), make_health(), "demo")
    assert "context cost profile — demo, last 30 days" in out
    assert "modules" in out and "health" in out
    assert "(est.)" in out
    assert "41 main sessions · 612 subagent contexts · 9 forks" in out
    assert out.index("files read") < out.index("cache rebuilds")
    assert "no conflicts" in out and "M1 off" in out


def test_export_has_no_paths_or_names():
    p = make_profile()
    p.startup_tokens["/home/someone/secret-project"] = [1]
    p.delegations["secret-project"] = 2
    blob = json.dumps(export(p, make_verdicts(), make_health()))
    for needle in ("/home", "secret-project", "secret-agent", "someone"):
        assert needle not in blob
    data = json.loads(blob)
    assert set(data) == {"schema", "kit_version", "window_days", "counts", "total_wt", "shares",
                         "startup_median", "rebuild_wt", "delegations", "verdicts",
                         "claude_version"}
    assert data["schema"] == "ctxshaper-profile/1"
    assert "other" in data["startup_median"] and "investigator" in data["startup_median"]
    assert data["delegations"] == {"general-purpose": 20, "other": 6, "(untyped)": 1}


def test_module_line_separates_verdict_from_reason():
    from ctxshaper.report import _module_line
    line = _module_line(Verdict("M2", False, 0.0, 0.0, 0.0, "not enough sessions"))
    assert "does not apply · not enough sessions" in line


def make_store(tmp_path):
    root = tmp_path / "projects"
    repo = tmp_path / "work" / "demo"
    repo.mkdir(parents=True)
    from ctxshaper.transcripts import project_dir_name
    lines = [asst("m%d" % i) for i in range(3)]
    write_session(root, project_dir_name(repo), "s1", lines)
    return root, repo


def test_doctor_cli_end_to_end(tmp_path, capsys):
    root, repo = make_store(tmp_path)
    assert main(["doctor", "--root", str(root), "--repo", str(repo), "--days", "3650"]) == 0
    assert "context cost profile" in capsys.readouterr().out


def test_doctor_cli_export_writes_file(tmp_path, capsys):
    root, repo = make_store(tmp_path)
    out = tmp_path / "out.json"
    assert main(["doctor", "--root", str(root), "--repo", str(repo), "--days", "3650",
                 "--export", str(out)]) == 0
    assert json.loads(out.read_text())["schema"] == "ctxshaper-profile/1"
    capsys.readouterr()
    assert main(["doctor", "--root", str(root), "--repo", str(repo), "--days", "3650",
                 "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["main"] == 1


def test_doctor_empty_store(tmp_path, capsys):
    assert main(["doctor", "--root", str(tmp_path / "none"), "--all"]) == 0
    assert "no transcripts found for all projects" in capsys.readouterr().out
