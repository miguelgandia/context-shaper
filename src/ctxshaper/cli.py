import argparse
import json
import os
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
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        raise
    return args.handler(args)
