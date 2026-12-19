"""Context Shaper hook: M1 deny-once for untyped delegations, M2 block-once for oversized reports.

Standalone on purpose: standard library only, copied alone into other repositories.
"""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

MANAGED_MARK = "<!-- managed by context-shaper -->"
DEFAULT_LEAN = ["investigator", "test-runner", "implementer", "reviewer"]
CHARS_PER_TOKEN = 2.2
ESCAPE = "needs full tools"


def _marker(state_dir, key):
    return Path(state_dir) / hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _seen(state_dir, key):
    return _marker(state_dir, key).exists()


def _record(state_dir, key):
    path = _marker(state_dir, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def _setting(config, key, default):
    value = config.get(key) if isinstance(config, dict) else None
    return default if value is None else value


def _enabled(config, env, module):
    disabled = {p.strip().lower() for p in str(env.get("CTXSHAPER_DISABLE", "")).split(",")}
    if "all" in disabled or module in disabled:
        return False
    flags = _setting(config, "enabled", {})
    if not isinstance(flags, dict):
        return True
    return flags.get(module, True) is not False


def _installed_agents(config, agents_dir):
    names = _setting(config, "lean_agents", DEFAULT_LEAN)
    if not isinstance(names, list):
        names = DEFAULT_LEAN
    found = []
    for name in names:
        try:
            text = (Path(agents_dir) / f"{name}.md").read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        if MANAGED_MARK in text:
            found.append(name)
    return found


def _startup_label(tokens):
    if isinstance(tokens, bool) or not isinstance(tokens, (int, float)) or tokens <= 0:
        return None
    return f"~{round(tokens / 1000)}K"


def _pre_agent(payload, env, state_dir, config, agents_dir):
    if payload.get("tool_name") not in ("Agent", "Task"):
        return None
    if not _enabled(config, env, "m1"):
        return None
    tool_input = payload.get("tool_input") or {}
    if (tool_input.get("subagent_type") or "general-purpose") != "general-purpose":
        return None
    prompt = tool_input.get("prompt") or ""
    if ESCAPE in f"{prompt}\n{tool_input.get('description') or ''}".lower():
        return None
    installed = _installed_agents(config, agents_dir)
    if not installed:
        return None
    key = f"{payload['session_id']}\0{prompt}"
    if _seen(state_dir, key):
        return None
    _record(state_dir, key)
    label = _startup_label(_setting(config, "gp_startup_tokens", None))
    head = (
        f"general-purpose starts at {label} tokens here."
        if label
        else "general-purpose subagents start much larger than lean ones."
    )
    listing = ", ".join(
        f"{n} (read-only)" if n == "investigator" else n for n in installed
    )
    reason = f'{head} Use a lean agent: {listing}. Add "needs full tools" to the prompt to bypass.'
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def _over_cap_reason(text, config, agent_id):
    cap = _setting(config, "report_cap_tokens", 500)
    if isinstance(cap, bool) or not isinstance(cap, (int, float)):
        cap = 500
    if len(text) / CHARS_PER_TOKEN <= cap:
        return None
    return (
        f"over {int(cap)} tokens: move details to "
        f".claude/ctxshaper/scratch/report-{agent_id[:8]}.md, return a summary and that path"
    )


def _report_guard(mode, payload, env, state_dir, config, agents_dir):
    if not _enabled(config, env, "m2"):
        return None
    agent_type = payload.get("agent_type")
    agent_id = payload.get("agent_id")
    if not agent_type or not agent_id:
        return None
    if agent_type not in _installed_agents(config, agents_dir):
        return None
    key = f"report\0{agent_id}"
    if mode == "pre-handback":
        if payload.get("tool_name") != "SubagentHandback":
            return None
        text = (payload.get("tool_input") or {}).get("message") or ""
    else:
        if payload.get("stop_hook_active"):
            return None
        text = payload.get("last_assistant_message") or ""
    if _seen(state_dir, key):
        return None
    reason = _over_cap_reason(text, config, str(agent_id))
    if reason is None:
        return None
    _record(state_dir, key)
    if mode == "pre-handback":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    return {"decision": "block", "reason": reason}


def run(mode, payload, env, state_dir, config, agents_dir):
    if not isinstance(payload, dict) or not payload.get("session_id"):
        return None
    if mode == "pre-agent":
        return _pre_agent(payload, env, state_dir, config, agents_dir)
    if mode in ("pre-handback", "subagent-stop"):
        return _report_guard(mode, payload, env, state_dir, config, agents_dir)
    return None


def _load_config(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def main():
    try:
        mode = sys.argv[1]
        payload = json.loads(sys.stdin.read())
        session = str(payload.get("session_id") or "")
        if not session or "/" in session or "\\" in session or session.startswith("."):
            return 0
        here = Path(__file__).resolve().parent
        state_dir = Path(tempfile.gettempdir()) / "ctxshaper" / session
        agents_dir = here.parent / "agents"
        out = run(mode, payload, os.environ, state_dir, _load_config(here / "config.json"), agents_dir)
        if out is not None:
            sys.stdout.write(json.dumps(out))
    except BaseException:
        return 0
    return 0


if __name__ == "__main__":
    main()
    sys.exit(0)
