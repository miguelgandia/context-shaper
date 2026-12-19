import json
from pathlib import Path


def asst(mid, usage=None, blocks=None, ts="2026-01-01T00:00:00Z", version="2.0.0"):
    return {
        "type": "assistant",
        "timestamp": ts,
        "version": version,
        "uuid": "u-" + mid,
        "message": {
            "id": mid,
            "usage": usage or {"input_tokens": 1, "cache_creation_input_tokens": 2,
                               "cache_read_input_tokens": 3, "output_tokens": 4},
            "content": blocks or [],
        },
    }


def user_text(text, **extra):
    return {"type": "user", "message": {"content": text}, **extra}


def tool_result(tool_use_id, text):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tool_use_id, "content": text}]}}


def compact(pre, post):
    return {"type": "system", "subtype": "compact_boundary",
            "compactMetadata": {"preTokens": pre, "postTokens": post, "trigger": "auto"}}


def _write(path: Path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for line in lines:
            fh.write(line if isinstance(line, str) else json.dumps(line))
            fh.write("\n")


def write_session(tmp_path, dirname, session, lines, subagents=None):
    main = tmp_path / dirname / (session + ".jsonl")
    _write(main, lines)
    for agent_id, (meta, sub_lines) in (subagents or {}).items():
        sub = tmp_path / dirname / session / "subagents" / (agent_id + ".jsonl")
        _write(sub, sub_lines)
        if meta is not None:
            sub.with_suffix(".meta.json").write_text(json.dumps(meta))
    return main
