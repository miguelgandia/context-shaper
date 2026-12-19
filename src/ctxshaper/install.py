"""Install, toggle and remove the kit's committed files in a repository."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ctxshaper import hook as hook_module
from ctxshaper.health import KIT_MARK
from ctxshaper.hook import MANAGED_MARK

HOOK_CMD = 'python3 "$CLAUDE_PROJECT_DIR/.claude/ctxshaper/hook.py" {mode}'
AGENT_NAMES = ("investigator", "test-runner", "implementer", "reviewer")
MODULES = ("m1", "m2")
SCRATCH_IGNORE = ".claude/ctxshaper/scratch/"
DEFAULT_CAP = 500
NEXT_STEP = "next: commit these files; teammates get them with git pull"


class InstallError(Exception):
    pass


def _templates_dir() -> Path:
    return Path(__file__).resolve().parent / "templates" / "agents"


def _read_settings(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InstallError(f"{path} is not valid JSON; fix it first, nothing was written ({exc})")
    if not isinstance(data, dict):
        raise InstallError(f"{path} is not a JSON object; nothing was written")
    hooks = data.get("hooks")
    if hooks is not None and (
            not isinstance(hooks, dict) or not all(isinstance(v, list) for v in hooks.values())):
        raise InstallError(f"{path} has a malformed hooks section; fix it first, nothing was written")
    return data


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _is_kit_hook(hook: object) -> bool:
    return isinstance(hook, dict) and isinstance(hook.get("command"), str) and KIT_MARK in hook["command"]


def _strip_kit(entries: list) -> tuple:
    kept, removed = [], False
    for entry in entries:
        hooks = entry.get("hooks") if isinstance(entry, dict) else None
        if not isinstance(hooks, list) or not any(_is_kit_hook(h) for h in hooks):
            kept.append(entry)
            continue
        removed = True
        rest = [h for h in hooks if not _is_kit_hook(h)]
        if rest:
            kept.append({**entry, "hooks": rest})
    return kept, removed


def _entry(matcher: str, mode: str) -> dict:
    return {"matcher": matcher,
            "hooks": [{"type": "command", "command": HOOK_CMD.format(mode=mode), "timeout": 5}]}


def _merge_hooks(settings: dict, modules: set, lean: list) -> None:
    hooks = settings.get("hooks")
    if hooks is None:
        hooks = {}
        settings["hooks"] = hooks
    for event in list(hooks):
        hooks[event], removed = _strip_kit(hooks[event])
        if removed and not hooks[event]:
            del hooks[event]
    wanted = []
    if "m1" in modules:
        wanted.append(("PreToolUse", _entry("Agent|Task", "pre-agent")))
    if "m2" in modules:
        wanted.append(("PreToolUse", _entry("SubagentHandback", "pre-handback")))
        if lean:
            wanted.append(("SubagentStop", _entry("|".join(lean), "subagent-stop")))
    for event, entry in wanted:
        if not isinstance(hooks.get(event), list):
            hooks[event] = []
        hooks[event].append(entry)
    if not hooks:
        del settings["hooks"]


def _read_config(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def init(repo: Path, modules: set, gp_startup_tokens: Optional[int]) -> list:
    repo = Path(repo)
    claude = repo / ".claude"
    settings_path = claude / "settings.json"
    settings = _read_settings(settings_path)
    actions = []

    lean = []
    agents_dir = claude / "agents"
    for name in AGENT_NAMES:
        target = agents_dir / f"{name}.md"
        if target.exists() and MANAGED_MARK not in target.read_text(encoding="utf-8", errors="replace"):
            actions.append(f"skip .claude/agents/{name}.md (your own file; not touched)")
            continue
        agents_dir.mkdir(parents=True, exist_ok=True)
        target.write_text((_templates_dir() / f"{name}.md").read_text(encoding="utf-8"), encoding="utf-8")
        lean.append(name)
    actions.append("write .claude/agents/: " + ", ".join(lean) if lean else "write no agents")

    kit_dir = claude / "ctxshaper"
    kit_dir.mkdir(parents=True, exist_ok=True)
    (kit_dir / "hook.py").write_bytes(Path(hook_module.__file__).read_bytes())
    old = _read_config(kit_dir / "config.json")
    cap = old.get("report_cap_tokens", DEFAULT_CAP)
    gp = gp_startup_tokens if gp_startup_tokens is not None else old.get("gp_startup_tokens")
    _write_json(kit_dir / "config.json", {
        "version": 1,
        "enabled": {m: m in modules for m in MODULES},
        "report_cap_tokens": cap,
        "gp_startup_tokens": gp,
        "lean_agents": lean,
    })
    actions.append("write .claude/ctxshaper/hook.py and config.json")

    merged = settings if settings is not None else {}
    _merge_hooks(merged, modules, lean)
    if settings is not None or merged:
        _write_json(settings_path, merged)
    actions.append("merge hooks into .claude/settings.json")

    ignore = repo / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if SCRATCH_IGNORE not in text.splitlines():
        if text and not text.endswith("\n"):
            text += "\n"
        ignore.write_text(text + SCRATCH_IGNORE + "\n", encoding="utf-8")
        actions.append(f"add {SCRATCH_IGNORE} to .gitignore")

    files = [f".claude/agents/{n}.md" for n in lean]
    files += [".claude/ctxshaper/hook.py", ".claude/ctxshaper/config.json",
              ".claude/settings.json", ".gitignore"]
    actions.append("files to commit: " + ", ".join(files))
    actions.append(NEXT_STEP)
    return actions


def set_enabled(repo: Path, modules: set, on: bool) -> None:
    path = Path(repo) / ".claude" / "ctxshaper" / "config.json"
    if not path.exists():
        raise InstallError("ctxshaper is not installed here; run ctxshaper init first")
    config = _read_config(path)
    enabled = config.get("enabled") if isinstance(config.get("enabled"), dict) else {}
    for m in MODULES:
        enabled.setdefault(m, True)
    for m in modules:
        enabled[m] = on
    config["enabled"] = enabled
    _write_json(path, config)


def _rmdir_if_empty(path: Path) -> None:
    try:
        path.rmdir()
    except OSError:
        pass


def uninstall(repo: Path) -> list:
    repo = Path(repo)
    claude = repo / ".claude"
    actions = []

    settings_path = claude / "settings.json"
    settings = _read_settings(settings_path)
    if settings is not None:
        hooks = settings.get("hooks")
        changed = False
        if isinstance(hooks, dict):
            for event in list(hooks):
                hooks[event], removed = _strip_kit(hooks[event])
                changed = changed or removed
                if removed and not hooks[event]:
                    del hooks[event]
            if changed and not hooks:
                del settings["hooks"]
        if changed:
            if settings:
                _write_json(settings_path, settings)
                actions.append("remove kit hooks from .claude/settings.json")
            else:
                settings_path.unlink()
                actions.append("remove .claude/settings.json (it held only kit hooks)")

    for name in AGENT_NAMES:
        target = claude / "agents" / f"{name}.md"
        if target.exists() and MANAGED_MARK in target.read_text(encoding="utf-8", errors="replace"):
            target.unlink()
            actions.append(f"remove .claude/agents/{name}.md")
    _rmdir_if_empty(claude / "agents")

    kit_dir = claude / "ctxshaper"
    if kit_dir.exists():
        for p in sorted(kit_dir.rglob("*"), key=lambda q: len(q.parts), reverse=True):
            p.unlink() if p.is_file() or p.is_symlink() else _rmdir_if_empty(p)
        _rmdir_if_empty(kit_dir)
        actions.append("remove .claude/ctxshaper/")
    _rmdir_if_empty(claude)

    ignore = repo / ".gitignore"
    if ignore.exists():
        lines = ignore.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [ln for ln in lines if ln.strip() != SCRATCH_IGNORE]
        if len(kept) != len(lines):
            if "".join(kept).strip():
                ignore.write_text("".join(kept), encoding="utf-8")
            else:
                ignore.unlink()
            actions.append(f"remove {SCRATCH_IGNORE} from .gitignore")
    if not actions:
        actions.append("nothing to remove")
    return actions
