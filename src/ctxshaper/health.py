"""Report whether the kit is installed, disabled, in conflict or retired."""
from __future__ import annotations

import json
import re
import shutil
import statistics
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from .profile import Profile
from .recommend import LEAN_TYPES

KIT_MARK = ".claude/ctxshaper/hook.py"
MODULES = ("m1", "m2")
RETIREMENT_TABLE: dict[str, str] = {}
GP_RETIRE_BELOW_TOKENS = 12000
_AGENT_TOOLS = ("Agent", "Task", "SubagentHandback")
_M1_EVENTS = (("PreToolUse", "pre-agent"),)
_M2_EVENTS = (("PreToolUse", "pre-handback"), ("SubagentStop", "subagent-stop"))


@dataclass
class Health:
    claude_version: Optional[str]
    installed: dict[str, bool]
    disabled: set[str]
    conflicts: list[str]
    retired: list[str]
    notes: list[str] = field(default_factory=list)


def _version_key(text: str) -> Optional[tuple[int, ...]]:
    m = re.search(r"\d+(?:\.\d+)*", text or "")
    return tuple(int(x) for x in m.group(0).split(".")) if m else None


def _probe_claude() -> Optional[str]:
    exe = shutil.which("claude")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"\d+(?:\.\d+)+", out.stdout or "")
    return m.group(0) if m else None


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _entries(settings: dict, event: str) -> list[dict]:
    hooks = settings.get("hooks")
    items = hooks.get(event) if isinstance(hooks, dict) else None
    return [e for e in items if isinstance(e, dict)] if isinstance(items, list) else []


def _commands(entry: dict) -> list[str]:
    hooks = entry.get("hooks")
    if not isinstance(hooks, list):
        return []
    return [h["command"] for h in hooks
            if isinstance(h, dict) and isinstance(h.get("command"), str)]


def _is_kit(command: str) -> bool:
    return KIT_MARK in command


def _has_kit_entry(settings: dict, event: str, subcommand: str) -> bool:
    return any(_is_kit(c) and subcommand in c
               for e in _entries(settings, event) for c in _commands(e))


def _matched_tool(matcher: Any) -> Optional[str]:
    if matcher in (None, "", "*"):
        return _AGENT_TOOLS[0]
    if not isinstance(matcher, str):
        return None
    try:
        pattern = re.compile(matcher)
    except re.error:
        return None
    return next((t for t in _AGENT_TOOLS if pattern.fullmatch(t)), None)


def _conflicts(settings: dict, label: str) -> list[str]:
    found = []
    for e in _entries(settings, "PreToolUse"):
        foreign = [c for c in _commands(e) if not _is_kit(c)]
        tool = _matched_tool(e.get("matcher")) if foreign else None
        if tool:
            msg = f"another PreToolUse hook also matches {tool} ({label})"
            if msg not in found:
                found.append(msg)
    if any(not _is_kit(c) for e in _entries(settings, "SubagentStop") for c in _commands(e)):
        found.append(f"another SubagentStop hook is also registered ({label})")
    return found


def _disabled(config: dict, env: Mapping[str, str], local_env: Optional[Mapping[str, Any]] = None) -> set[str]:
    enabled = config.get("enabled")
    off = {m for m in MODULES if isinstance(enabled, dict) and enabled.get(m) is False}
    raw_value = env.get("CTXSHAPER_DISABLE")
    if raw_value is None and local_env:
        raw_value = local_env.get("CTXSHAPER_DISABLE")
    for raw in (raw_value if isinstance(raw_value, str) else "").split(","):
        value = raw.strip().lower()
        if value == "all":
            off.update(MODULES)
        elif value in MODULES:
            off.add(value)
    return off


def _claude_version(profile: Optional[Profile], probe: Callable[[], Optional[str]]) -> Optional[str]:
    keyed = [(k, v) for v in (profile.versions if profile else {}) if (k := _version_key(v))]
    if keyed:
        return max(keyed)[1]
    return probe()


def _retired(version: Optional[str], profile: Optional[Profile]) -> list[str]:
    out = []
    current = _version_key(version) if version else None
    for module, threshold in RETIREMENT_TABLE.items():
        need = _version_key(threshold)
        if current and need and current >= need:
            out.append(module)
    if profile and "m1" not in out and LEAN_TYPES & set(profile.startup_tokens):
        gp = profile.startup_tokens.get("general-purpose")
        if gp and statistics.median(gp) < GP_RETIRE_BELOW_TOKENS:
            out.append("m1")
    return out


def check(repo: Path, profile: Optional[Profile], env: Mapping[str, str], *,
          home: Optional[Path] = None,
          version_probe: Callable[[], Optional[str]] = _probe_claude) -> Health:
    home = Path.home() if home is None else home
    repo_settings = _read_json(repo / ".claude" / "settings.json")
    config_path = repo / ".claude" / "ctxshaper" / "config.json"
    config = _read_json(config_path)
    has_config = config_path.is_file()
    installed = {
        "m1": has_config and all(_has_kit_entry(repo_settings, ev, sub) for ev, sub in _M1_EVENTS),
        "m2": has_config and all(_has_kit_entry(repo_settings, ev, sub) for ev, sub in _M2_EVENTS),
    }
    conflicts: list[str] = []
    for label, path in (("~/.claude/settings.json", home / ".claude" / "settings.json"),
                        (".claude/settings.json", repo / ".claude" / "settings.json"),
                        (".claude/settings.local.json", repo / ".claude" / "settings.local.json")):
        conflicts += _conflicts(_read_json(path), label)
    local_env = _read_json(repo / ".claude" / "settings.local.json").get("env")
    version = _claude_version(profile, version_probe)
    notes = [] if version else ["Claude Code version unknown"]
    return Health(claude_version=version, installed=installed, disabled=_disabled(config, env, local_env if isinstance(local_env, dict) else None),
                  conflicts=conflicts, retired=_retired(version, profile), notes=notes)
