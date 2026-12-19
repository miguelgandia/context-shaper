import argparse
import sys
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ctxshaper", description="Context-efficiency kit for Claude Code teams")
    parser.add_argument("--version", action="version", version="ctxshaper " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in COMMANDS.items():
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(handler=_not_implemented)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        raise
    return args.handler(args)
