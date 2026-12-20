import argparse
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from ctxshaper import __version__

COMMANDS = {
    "doctor": "Report where context goes in your Claude Code sessions",
    "init": "Install the lean agents and settings",
    "disable": "Temporarily turn the shaping off",
    "enable": "Turn the shaping back on",
    "uninstall": "Remove everything ctxshaper installed",
    "bench": "A/B harness: plan, run and report controlled cost trials",
}


def _not_implemented(args: argparse.Namespace) -> int:
    print("not implemented", file=sys.stderr)
    return 2


def _git_root(start: Path) -> Path:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(start),
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return start
    top = out.stdout.strip()
    return Path(top) if out.returncode == 0 and top else start


def _doctor(args: argparse.Namespace) -> int:
    from ctxshaper import health, profile, recommend, report, transcripts

    cwd = Path.cwd()
    repo = Path(args.repo).resolve() if args.repo else _git_root(cwd)
    scope = "all projects" if args.all else repo.name
    root = Path(args.root) if args.root else transcripts.projects_root()
    paths = transcripts.discover(root, None if args.all else repo, args.days)
    if not paths:
        print("no transcripts found for " + scope)
        return 0
    contexts = transcripts.load(paths, root)
    prof = profile.build_profile(contexts, args.days)
    verdicts = recommend.recommend(prof)
    hl = health.check(repo, prof, os.environ)
    data = report.export(prof, verdicts, hl)
    if args.export:
        Path(args.export).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(report.render(prof, verdicts, hl, scope))
    return 0


def _repo_arg(args: argparse.Namespace) -> Path:
    return Path(args.repo).resolve() if args.repo else _git_root(Path.cwd())


def _parse_modules(text: str) -> set:
    names = {m.strip().lower() for m in text.split(",") if m.strip()}
    if "all" in names:
        return {"m1", "m2"}
    bad = names - {"m1", "m2"}
    if bad or not names:
        raise ValueError("modules must be m1, m2 or all")
    return names


def _measured_gp_startup(repo: Path, args: argparse.Namespace) -> Optional[int]:
    from ctxshaper import profile, recommend, report, transcripts

    root = Path(args.root) if args.root else transcripts.projects_root()
    paths = transcripts.discover(root, repo, args.days)
    if not paths:
        print("profile: no transcripts found for " + repo.name)
        return None
    prof = profile.build_profile(transcripts.load(paths, root), args.days)
    print("profile for " + repo.name + ":")
    for verdict in recommend.recommend(prof):
        print(report._module_line(verdict))
    values = prof.startup_tokens.get("general-purpose", [])
    return int(statistics.median(values)) if values else None


def _init(args: argparse.Namespace) -> int:
    from ctxshaper import install

    repo = _repo_arg(args)
    try:
        modules = _parse_modules(args.modules)
        gp = None if args.no_profile else _measured_gp_startup(repo, args)
        for line in install.init(repo, modules, gp):
            print(line)
    except (install.InstallError, ValueError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1
    return 0


def _toggle(args: argparse.Namespace) -> int:
    from ctxshaper import install

    try:
        install.set_enabled(_repo_arg(args), _parse_modules(args.modules), args.command == "enable")
    except (install.InstallError, ValueError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1
    print(f"{args.command}d {args.modules}")
    return 0


def _uninstall(args: argparse.Namespace) -> int:
    from ctxshaper import install

    try:
        for line in install.uninstall(_repo_arg(args)):
            print(line)
    except install.InstallError as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1
    return 0


def _bench_arms(text: str) -> List[str]:
    from ctxshaper.bench.workspace import ARMS

    arms = list(dict.fromkeys(a.strip() for a in text.split(",") if a.strip()))
    for a in arms:
        if a not in ARMS:
            raise ValueError("unknown arm: %s (choose from %s)" % (a, ", ".join(ARMS)))
    if not arms:
        raise ValueError("no arms given")
    return arms


def _bench_load(args: argparse.Namespace):
    from ctxshaper.bench.workload import load_workload

    try:
        arms = _bench_arms(args.arms)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return None, None, 2
    try:
        return load_workload(Path(args.workload)), arms, 0
    except (ValueError, OSError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return None, None, 1


def _bench_plan(args: argparse.Namespace) -> int:
    from ctxshaper.bench import loop

    workload, arms, rc = _bench_load(args)
    if rc:
        return rc
    n = len(workload.tasks) * len(arms) * args.reps
    print("%d trials" % n)
    costs = []
    if args.from_ledger:
        costs = [t.cost_usd for t in loop.read_ledger(Path(args.from_ledger))
                 if isinstance(t.cost_usd, (int, float)) and not isinstance(t.cost_usd, bool)]
    if costs:
        print("estimated cost: $%.2f (est.)" % (sum(costs) / len(costs) * n))
    else:
        print("estimated cost: unknown (run a calibration pair first)")
    return 0


def _bench_run(args: argparse.Namespace) -> int:
    from ctxshaper.bench import loop

    if not args.yes:
        print("refusing to spend without --yes", file=sys.stderr)
        return 2
    workload, arms, rc = _bench_load(args)
    if rc:
        return rc
    try:
        trials = loop.run_all(workload, arms, args.reps, Path(args.out), seed=args.seed, model=args.model,
                              permission_mode=args.permission_mode, timeout_s=args.timeout)
    except (ValueError, OSError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1
    print("ledger holds %d trials: %s" % (len(trials), Path(args.out) / "ledger.jsonl"))
    return 0


def _bench_report(args: argparse.Namespace) -> int:
    from ctxshaper.bench import loop, report, stats

    out = Path(args.dir)
    if args.margin is not None and not 0 < args.margin < 1:
        print("--margin must be a number in (0, 1)", file=sys.stderr)
        return 2
    try:
        meta = json.loads((out / "run.json").read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("run.json is not an object")
    except (OSError, ValueError) as exc:
        print("error: cannot read run.json: " + str(exc), file=sys.stderr)
        return 1
    margin = args.margin if args.margin is not None else meta.get("margin")
    if not isinstance(margin, (int, float)):
        print("error: no margin in run.json; pass --margin", file=sys.stderr)
        return 1
    seed = meta.get("seed", 0)
    trials = loop.read_ledger(out)
    errors = {}
    for t in trials:
        if t.error:
            errors[t.arm] = errors.get(t.arm, 0) + 1
    verdicts = [stats.verdict(trials, a, margin=margin, seed=seed)
                for a in meta.get("arms", []) if a not in ("A0", "A0p")]
    print(report.render_report(verdicts, errors, meta, margin=margin), end="")
    return 0


def _add_bench(p: argparse.ArgumentParser) -> None:
    sub = p.add_subparsers(dest="bench_command", required=True)
    for name, handler, text in (("plan", _bench_plan, "count trials and estimate cost (never calls claude)"),
                                ("run", _bench_run, "run the trials (spends money; needs --yes)"),
                                ("report", _bench_report, "verdicts from a finished or partial run")):
        q = sub.add_parser(name, help=text)
        q.set_defaults(handler=handler)
        if name == "report":
            q.add_argument("dir", help="run output directory")
            q.add_argument("--margin", type=float, help="non-inferiority margin (default: from run.json)")
            continue
        q.add_argument("workload", help="workload JSON file")
        q.add_argument("--arms", default="A0,A0p,full", help="comma-separated arms (default A0,A0p,full)")
        q.add_argument("--reps", type=int, default=1, help="repetitions per task and arm (default 1)")
        if name == "plan":
            q.add_argument("--from-ledger", metavar="DIR", help="calibration run dir to estimate cost from")
        else:
            q.add_argument("--out", required=True, help="output directory (ledger.jsonl, run.json)")
            q.add_argument("--seed", type=int, default=0)
            q.add_argument("--model", default="sonnet")
            q.add_argument("--permission-mode", default="default")
            q.add_argument("--timeout", type=int, default=1800, help="seconds per trial (default 1800)")
            q.add_argument("--yes", action="store_true", help="confirm that this run spends money")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ctxshaper", description="Context-efficiency kit for Claude Code teams")
    parser.add_argument("--version", action="version", version="ctxshaper " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in COMMANDS.items():
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(handler=_not_implemented)
        if name == "doctor":
            p.set_defaults(handler=_doctor)
            p.add_argument("--all", action="store_true", help="all projects, not just this repo")
            p.add_argument("--repo", help="repository path (default: git root of the cwd)")
            p.add_argument("--days", type=int, default=30, help="window in days (default 30)")
            p.add_argument("--root", help="transcripts root (default: Claude projects dir)")
            p.add_argument("--export", metavar="FILE", help="write the anonymized profile as JSON")
            p.add_argument("--json", action="store_true", help="print the export instead of text")
        elif name == "init":
            p.set_defaults(handler=_init)
            p.add_argument("--repo", help="repository path (default: git root of the cwd)")
            p.add_argument("--modules", default="m1,m2", help="modules to install (default m1,m2)")
            p.add_argument("--no-profile", action="store_true", help="skip the profile run")
            p.add_argument("--days", type=int, default=30, help="profile window in days (default 30)")
            p.add_argument("--root", help="transcripts root (default: Claude projects dir)")
        elif name in ("disable", "enable"):
            p.set_defaults(handler=_toggle)
            p.add_argument("modules", nargs="?", default="all", help="m1, m2 or all (default all)")
            p.add_argument("--repo", help="repository path (default: git root of the cwd)")
        elif name == "uninstall":
            p.set_defaults(handler=_uninstall)
            p.add_argument("--repo", help="repository path (default: git root of the cwd)")
        elif name == "bench":
            _add_bench(p)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        raise
    return args.handler(args)
