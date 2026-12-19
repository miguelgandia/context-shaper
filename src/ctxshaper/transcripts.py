"""Discover and parse Claude Code JSONL transcripts into per-context records.

Only sizes are kept; message content is discarded as it is read.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, Optional

PARALLEL_THRESHOLD = 50
PROGRESS_EVERY = 200
WORKTREE_SEP = "--claude-worktrees-"
_PATH_TOOLS = {"Read": "file_path", "Write": "file_path", "Edit": "file_path",
               "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
_FILE_READERS = {"cat", "sed", "head", "tail"}
_SED_RANGE = re.compile(r"^[0-9,$]+p?$")


@dataclass
class Turn:
    mid: str
    inp: int
    cw: int
    cr: int
    out: int
    ts: Optional[str]
    version: Optional[str]


@dataclass
class ToolCall:
    turn: int
    name: str
    input_chars: int
    result_chars: int
    subagent_type: Optional[str]
    prompt_chars: int
    file_target: Optional[str]
    is_handback: bool


@dataclass
class Item:
    turn: int
    kind: str
    chars: int


@dataclass
class Compaction:
    turn: int
    pre: Optional[int]
    post: Optional[int]
    trigger: Optional[str]


@dataclass
class Context:
    path: Path
    kind: Literal["main", "sub"]
    session: str
    parent: Optional[str]
    agent_type: str
    project_dir: str
    turns: list[Turn] = field(default_factory=list)
    tools: list[ToolCall] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    compactions: list[Compaction] = field(default_factory=list)
    versions: Counter = field(default_factory=Counter)
    bad_lines: int = 0
    inherited_turns: int = 0
    first_ts: Optional[str] = None


def projects_root() -> Path:
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    base = Path(config) if config else Path.home() / ".claude"
    return base / "projects"


def project_dir_name(repo: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(repo))


def discover(root: Path, repo: Optional[Path], days: Optional[int],
             now: Optional[float] = None) -> list[Path]:
    if not root.is_dir():
        return []
    wanted = project_dir_name(repo) if repo is not None else None
    cutoff = None
    if days is not None:
        cutoff = (time.time() if now is None else now) - days * 86400
    found: list[Path] = []
    for pdir in sorted(root.iterdir()):
        if not pdir.is_dir():
            continue
        if wanted is not None and pdir.name != wanted and not pdir.name.startswith(wanted + WORKTREE_SEP):
            continue
        found.extend(pdir.glob("*.jsonl"))
        found.extend(pdir.glob("*/subagents/**/*.jsonl"))
    if cutoff is not None:
        found = [p for p in found if _mtime(p) >= cutoff]
    return sorted(found)


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _text_len(content: Any) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(b.get("text") or "") for b in content
                   if isinstance(b, dict) and b.get("type") == "text")
    return 0


def _file_target(name: str, inp: dict) -> Optional[str]:
    if name in _PATH_TOOLS:
        target = inp.get(_PATH_TOOLS[name])
        return target if isinstance(target, str) else None
    if name != "Bash" or not isinstance(inp.get("command"), str):
        return None
    first = re.split(r"\|\||&&|[|;\n]", inp["command"].strip(), maxsplit=1)[0].split()
    if not first or os.path.basename(first[0]) not in _FILE_READERS:
        return None
    prog = os.path.basename(first[0])
    script_seen = False
    for tok in first[1:]:
        if tok.startswith("-") or tok.isdigit():
            continue
        tok = tok.strip("'\"")
        if prog == "sed" and (not script_seen or _SED_RANGE.match(tok)):
            script_seen = True
            continue
        if not tok or tok[0] in "<>" or "$" in tok:
            return None
        return tok
    return None


def _user_kind(text: str, is_meta: bool) -> str:
    lead = text.lstrip()
    if lead.startswith("<task-notification"):
        return "user:task_notification"
    if "session is being continued" in text[:200]:
        return "user:compact_summary"
    if text.startswith("Another Claude session sent a message"):
        return "user:subagent_message"
    if text.startswith("Base directory for this skill"):
        return "user:skill_body"
    if is_meta:
        return "user:meta_other"
    if lead.startswith("<bash-") or lead.startswith("<local-command"):
        return "user:local_cmd"
    return "user:prompt"


def _rendered_len(rendered: Any) -> int:
    if isinstance(rendered, str):
        return len(rendered)
    total = 0
    for part in rendered if isinstance(rendered, list) else []:
        if isinstance(part, dict) and isinstance(part.get("content"), str):
            total += len(part["content"])
        else:
            total += len(json.dumps(part))
    return total


def _int(value: Any) -> int:
    return value if isinstance(value, int) else 0


def parse(path: Path, project_dir: str) -> Context:
    is_sub = "subagents" in path.parts
    agent_type = "main"
    parent = None
    if is_sub:
        parent = path.parts[path.parts.index("subagents") - 1]
        agent_type = "?"
        try:
            meta = json.loads(path.with_suffix(".meta.json").read_text())
            agent_type = str(meta.get("agentType") or "?")
        except (OSError, ValueError, AttributeError):
            pass
    ctx = Context(path=path, kind="sub" if is_sub else "main", session=path.stem,
                  parent=parent, agent_type=agent_type, project_dir=project_dir)
    seen: dict[str, int] = {}
    tool_index: dict[str, ToolCall] = {}
    try:
        fh = path.open("rb")
    except OSError:
        return ctx
    with fh:
        for raw in fh:
            if not raw.strip():
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                ctx.bad_lines += 1
                continue
            if not isinstance(d, dict):
                ctx.bad_lines += 1
                continue
            ts = d.get("timestamp")
            if ts and ctx.first_ts is None:
                ctx.first_ts = ts
            if d.get("version"):
                ctx.versions[d["version"]] += 1
            _consume(ctx, d, ts, seen, tool_index)
    return ctx


def _consume(ctx: Context, d: dict, ts: Any, seen: dict, tool_index: dict) -> None:
    kind = d.get("type")
    if kind == "assistant":
        msg = d.get("message") or {}
        mid = msg.get("id") or d.get("requestId") or d.get("uuid")
        if mid not in seen:
            usage = msg.get("usage") or {}
            seen[mid] = len(ctx.turns)
            ctx.turns.append(Turn(
                mid=str(mid), inp=_int(usage.get("input_tokens")),
                cw=_int(usage.get("cache_creation_input_tokens")),
                cr=_int(usage.get("cache_read_input_tokens")),
                out=_int(usage.get("output_tokens")), ts=ts, version=d.get("version")))
        turn = seen[mid]
        for block in msg.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                ctx.items.append(Item(turn, "asst_text", len(block.get("text") or "")))
            elif block.get("type") == "tool_use":
                _add_tool(ctx, block, turn, tool_index)
    elif kind == "user":
        content = (d.get("message") or {}).get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = " ".join(b.get("text") or "" for b in content
                            if isinstance(b, dict) and b.get("type") == "text")
        else:
            text = ""
        if text:
            ctx.items.append(Item(len(ctx.turns), _user_kind(text, bool(d.get("isMeta"))), len(text)))
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                call = tool_index.get(block.get("tool_use_id"))
                if call is not None:
                    call.result_chars += _text_len(block.get("content"))
    elif kind == "attachment" and d.get("rendered"):
        atype = (d.get("attachment") or {}).get("type")
        ctx.items.append(Item(len(ctx.turns), "attach:%s" % atype, _rendered_len(d["rendered"])))
    elif kind == "system" and d.get("subtype") == "compact_boundary":
        meta = d.get("compactMetadata") or {}
        ctx.compactions.append(Compaction(len(ctx.turns), meta.get("preTokens"),
                                          meta.get("postTokens"), meta.get("trigger")))


def _add_tool(ctx: Context, block: dict, turn: int, tool_index: dict) -> None:
    name = str(block.get("name") or "")
    inp = block.get("input")
    inp = inp if isinstance(inp, dict) else {}
    is_agent = name in ("Agent", "Task")
    call = ToolCall(
        turn=turn, name=name, input_chars=len(json.dumps(block.get("input"))), result_chars=0,
        subagent_type=inp.get("subagent_type") if is_agent else None,
        prompt_chars=len(str(inp.get("prompt", ""))) if is_agent else 0,
        file_target=_file_target(name, inp), is_handback=name == "SubagentHandback")
    ctx.tools.append(call)
    if block.get("id"):
        tool_index[block["id"]] = call


def _parse_job(args: tuple[Path, str]) -> Context:
    return parse(*args)


def _project_dir(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).parts[0]
    except (ValueError, IndexError):
        return path.parent.name


def load(paths: list[Path], root: Path, workers: Optional[int] = None) -> list[Context]:
    jobs = [(p, _project_dir(p, root)) for p in paths]
    total = len(jobs)
    contexts: list[Context] = []
    if total > PARALLEL_THRESHOLD:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for n, ctx in enumerate(pool.map(_parse_job, jobs, chunksize=8), 1):
                contexts.append(ctx)
                if n % PROGRESS_EVERY == 0:
                    print("parsed %d/%d files" % (n, total), file=sys.stderr)
    else:
        for n, job in enumerate(jobs, 1):
            contexts.append(_parse_job(job))
            if n % PROGRESS_EVERY == 0:
                print("parsed %d/%d files" % (n, total), file=sys.stderr)
    return _strip_inherited(contexts)


def _strip_inherited(contexts: list[Context]) -> list[Context]:
    order = sorted(contexts, key=lambda c: (c.kind != "main", c.agent_type == "fork", c.first_ts or ""))
    seen: set[str] = set()
    for ctx in order:
        k = 0
        while k < len(ctx.turns) and ctx.turns[k].mid in seen:
            k += 1
        seen.update(t.mid for t in ctx.turns)
        if not k:
            continue
        ctx.inherited_turns = k
        ctx.turns = ctx.turns[k:]
        ctx.tools = [replace(t, turn=t.turn - k) for t in ctx.tools if t.turn >= k]
        ctx.items = [replace(i, turn=i.turn - k) for i in ctx.items
                     if i.turn > k or (i.turn == k and i.kind == "asst_text")]
        ctx.compactions = [replace(c, turn=c.turn - k) for c in ctx.compactions if c.turn > k]
        ctx.first_ts = ctx.turns[0].ts if ctx.turns else ctx.first_ts
    return contexts
