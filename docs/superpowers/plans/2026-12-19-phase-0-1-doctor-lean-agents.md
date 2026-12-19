# Context Shaper Phases 0–1 (`doctor`, lean agents, report contract) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a runnable `ctxshaper` command: `doctor` profiles a machine's local Claude Code transcripts (zero LLM), and `init` installs modules M1 (lean agents + deny-once hook) and M2 (report-size contract, block-once hooks) into a repository, with `disable` and `uninstall`.

**Architecture:** A stdlib-only Python package. `doctor` streams transcript JSONL files into per-context records, attributes weighted cost to categories with the re-baseline's presence-weighted method, and prints a profile, health checks and module recommendations. `init` copies one self-contained hook script, four agent templates and a config file into the target repo and merges marked hook entries into `.claude/settings.json`; teammates get everything through `git pull` and need only `python3`.

**Tech Stack:** Python ≥ 3.9, standard library only at runtime; `pytest` for tests (dev only); `pyproject.toml` with a `ctxshaper` console script; runnable as `uvx --from git+https://github.com/miguelgandia/context-shaper ctxshaper …` or `python3 -m ctxshaper` from a clone.

**Spec:** `docs/superpowers/specs/2026-12-18-context-efficiency-design.md` (v4), sections §2.1, §3, §4, §5.2, §6 (M0, M1, M2), §7, §9 phases 0–1, §13. Figures and example messages: `docs/OVERVIEW-2026-12-19.md` §4.1–4.3, §5.4. Method reference: the re-baseline's measurement scripts (kept private, outside this repository, because they contain local paths); `docs/baseline-2026-12-18.md` describes the same method. The executor is given their location separately.

## Global Constraints

- Runtime: Python ≥ 3.9, standard library only. No Node requirement (spec §4).
- `doctor` makes no network calls and no LLM calls; reads only; never writes outside the path given to `--export`.
- Export is aggregate-only: no file paths, project names, prompts, commands or message text (spec §6 M0, anti-goal "leaking transcripts").
- Hooks: local, LLM-free, fail silent (any exception → exit 0, no output), `timeout: 5` (spec §12 "Hook latency").
- Hooks never chatter: the only text they emit is a one-line deny/block reason at a decision point (spec §5.2 rule 2).
- One denial per delegation (M1); one block per subagent (M2). Never twice (spec §6 M1, M2).
- Install is merge-only: never overwrite settings, agents or hooks the kit did not write; uninstall removes exactly what it added (spec §7).
- Kill switch: team-wide in committed `.claude/ctxshaper/config.json`; per developer via env `CTXSHAPER_DISABLE` (`all` or comma list `m1,m2`), which always wins — settable in `settings.local.json` `env` (spec §13 designer's calls).
- Cost weights (from the re-baseline): input 1.0, cache write 2.0 for main contexts and 1.25 for subagents, cache read 0.1, output 5.0. Unit: weighted tokens ("wt").
- Chars-per-token: 2.2 default; `user:subagent_message` 2.45; `user:skill_body` and skill attachments 2.6; Grep results 2.0 (re-baseline calibration).
- Estimates are always labelled `(est.)`; measured figures never are.
- Lean agents inherit the parent's model (`model: inherit`) (spec §13).
- Public repo: no personal names, machine paths or private project names in code, tests, fixtures or docs. Test fixtures are synthetic.
- English for all code, output strings and docs.

## Review Focus

1. **A large transcript store** (thousands of files, several GB): `doctor` must stream line by line, never load a whole file, and finish in reasonable time; a progress line goes to stderr. Test: Task 2 `test_parse_streams_large_file` (100k-line synthetic file parses with bounded memory via a generator source).
2. **Malformed or truncated JSONL lines and unknown record types** (Claude Code changes its transcript format often): skip the line, count it, keep going. Test: Task 2 `test_parse_skips_bad_lines`.
3. **A repo whose `.claude/settings.json` already has other hooks (including other `PreToolUse` entries), or does not exist, or is invalid JSON**: `init` must merge, create, or refuse (invalid JSON → abort without writing, explain). Test: Task 8 `test_init_refuses_invalid_settings`, `test_init_preserves_foreign_hooks`.
4. **Hook input missing fields, empty stdin, or a non-Agent tool reaching the hook**: allow silently. Test: Task 7 `test_hook_fail_silent`.
5. **Existing user agents named `investigator`, `test-runner`, `implementer` or `reviewer`**: never overwrite; skip that agent and say so. Test: Task 8 `test_init_skips_foreign_agent`.

---

## File Structure

```
pyproject.toml                         package metadata, console script, pytest config
src/ctxshaper/__init__.py              __version__
src/ctxshaper/__main__.py              python -m ctxshaper → cli.main()
src/ctxshaper/cli.py                   argparse: doctor | init | disable | enable | uninstall
src/ctxshaper/transcripts.py           discover transcript files, parse JSONL → Context records
src/ctxshaper/profile.py               cost attribution → Profile (shares per category, subagent startup stats)
src/ctxshaper/recommend.py             Profile → per-module verdicts + upside ranges (est.)
src/ctxshaper/health.py                Claude Code version, installed modules, hook conflicts, kill switch, retirement
src/ctxshaper/report.py                render text report; build anonymized export dict
src/ctxshaper/hook.py                  standalone hook script (stdlib only); copied into repos by init
src/ctxshaper/install.py               init / disable / enable / uninstall
src/ctxshaper/templates/agents/*.md    investigator, test-runner, implementer, reviewer
tests/conftest.py                      synthetic transcript builders
tests/test_transcripts.py
tests/test_profile.py
tests/test_recommend.py
tests/test_health.py
tests/test_report.py
tests/test_hook_m1.py
tests/test_hook_m2.py
tests/test_install.py
tests/test_cli.py
```

---

### Task 1: Package skeleton and CLI entry

**Files:**
- Create: `pyproject.toml`, `src/ctxshaper/__init__.py`, `src/ctxshaper/__main__.py`, `src/ctxshaper/cli.py`, `tests/test_cli.py`
- Modify: `.gitignore` (add `__pycache__/`, `.pytest_cache/`, `*.egg-info/`, `.venv/`, `dist/`)

**Interfaces:**
- Produces: `ctxshaper.__version__ = "0.1.0"`; `cli.main(argv: list[str] | None = None) -> int` with subcommands `doctor`, `init`, `disable`, `enable`, `uninstall` (handlers wired in later tasks; until then each prints `not implemented` to stderr and returns 2).

- [ ] **Step 1: Write the failing tests**

```python
def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert "0.1.0" in capsys.readouterr().out

def test_unknown_command_exits_nonzero():
    with pytest.raises(SystemExit) as e:
        main(["nope"])
    assert e.value.code == 2

def test_python_m_runs():
    r = subprocess.run([sys.executable, "-m", "ctxshaper", "--version"], capture_output=True, text=True)
    assert r.returncode == 0 and "0.1.0" in r.stdout
```

- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_cli.py -v` — Expected: FAIL (module not found).
- [ ] **Step 3: Implement** `pyproject.toml` (setuptools, `src` layout, `requires-python = ">=3.9"`, `dependencies = []`, `[project.scripts] ctxshaper = "ctxshaper.cli:main"`, package data `templates/agents/*.md`, `[tool.pytest.ini_options] pythonpath = ["src"]`), `__init__`, `__main__` (`raise SystemExit(main())`), and `cli.main` with argparse subparsers.
- [ ] **Step 4: Run** the same command — Expected: 3 passed.
- [ ] **Step 5: Commit** `git commit -m "Add the ctxshaper package skeleton and CLI"`

---

### Task 2: Transcript discovery and parsing

**Files:**
- Create: `src/ctxshaper/transcripts.py`, `tests/conftest.py`, `tests/test_transcripts.py`

**Interfaces:**
- Produces:
  - `projects_root() -> Path`: `$CLAUDE_CONFIG_DIR/projects` if the env var is set, else `~/.claude/projects`.
  - `project_dir_name(repo: Path) -> str`: Claude Code's encoding of an absolute path: every character not in `[A-Za-z0-9]` becomes `-`.
  - `discover(root: Path, repo: Path | None, days: int | None, now: float | None = None) -> list[Path]`: main transcripts `root/<dir>/*.jsonl` and subagent transcripts `root/<dir>/<session>/subagents/**/*.jsonl`. With `repo`, only `<dir>` equal to `project_dir_name(repo)` or starting with `project_dir_name(repo) + "--claude-worktrees-"`. With `days`, only files whose mtime is within `days`.
  - `@dataclass Turn`: `mid: str, inp: int, cw: int, cr: int, out: int, ts: str | None, version: str | None`
  - `@dataclass ToolCall`: `turn: int, name: str, input_chars: int, result_chars: int, subagent_type: str | None, prompt_chars: int, file_target: str | None, is_handback: bool`
  - `@dataclass Item`: `turn: int, kind: str, chars: int` — `kind` values as in the re-baseline extractor: `user:prompt`, `user:subagent_message`, `user:task_notification`, `user:skill_body`, `user:compact_summary`, `user:meta_other`, `user:local_cmd`, `asst_text`, `attach:<type>`.
  - `@dataclass Compaction`: `turn: int, pre: int | None, post: int | None, trigger: str | None`
  - `@dataclass Context`: `path: Path, kind: Literal["main","sub"], session: str, parent: str | None, agent_type: str, project_dir: str, turns: list[Turn], tools: list[ToolCall], items: list[Item], compactions: list[Compaction], versions: Counter[str], bad_lines: int, inherited_turns: int = 0`. `agent_type` is `"main"` for main contexts, else `meta.agentType` from the sibling `<file>.meta.json`, else `"?"`.
  - `parse(path: Path, project_dir: str) -> Context`
  - `load(paths: list[Path], root: Path, workers: int | None = None) -> list[Context]`: parses (in a `ProcessPoolExecutor` when `len(paths) > 50`), then removes inherited prefixes: sort contexts with main first, non-fork before fork, then by first timestamp; walk turns, and for each context drop the leading run of turns whose `mid` was already seen in an earlier context, storing the count in `inherited_turns` and shifting `turn` indexes of tools, items and compactions (same logic as the re-baseline). Writes `parsed N/M files` progress to stderr every 200 files.

Parsing rules (as in the re-baseline extractor, content discarded, only sizes kept): an `assistant` line contributes one `Turn` per new `message.id` (fallback `requestId`, then `uuid`) with usage fields `input_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `output_tokens`; its `text` blocks add `asst_text` items; its `tool_use` blocks add `ToolCall`s (`file_target` = `file_path` for Read, or the file argument of a leading `cat|sed|head|tail` Bash command; `is_handback` when name is `SubagentHandback`). A `user` line classifies its text into an `Item` by these prefixes: `<task-notification` → task_notification, `session is being continued` (first 200 chars) → compact_summary, `Another Claude session sent a message` → subagent_message, `Base directory for this skill` → skill_body, `isMeta` → meta_other, `<bash-`/`<local-command` → local_cmd, else prompt, and adds `tool_result` sizes to the matching `ToolCall` by `tool_use_id`. `attachment` lines with `rendered` add `attach:<attachment.type>` items. `system` lines with `subtype == "compact_boundary"` add a `Compaction` from `compactMetadata`. Unknown types are ignored. Lines that fail `json.loads` increment `bad_lines`.

- [ ] **Step 1: Write the failing tests.** `conftest.py` provides `write_session(tmp_path, dirname, session, lines, subagents={agent_id: (meta, lines)})` and line builders `asst(mid, usage, blocks)`, `user_text(text)`, `tool_result(tool_use_id, text)`, `compact(pre, post)`.

```python
def test_project_dir_name():
    assert project_dir_name(Path("/home/a/my.repo")) == "-home-a-my-repo"

def test_discover_filters_repo_and_worktrees(tmp_path): ...
    # dirs: -r-x, -r-x--claude-worktrees-w1, -r-y → repo /r/x finds the first two only

def test_parse_dedups_by_message_id(tmp_path):
    # two assistant lines with the same message.id and one with a new id → 2 turns, usage from the first line of each id

def test_parse_tool_result_sizes_and_targets(tmp_path):
    # Read file_path=/r/x/a.py result 1000 chars → ToolCall(name="Read", result_chars=1000, file_target="/r/x/a.py")
    # Bash "sed -n 1,20p b.py" → file_target "b.py"; Agent with subagent_type "Explore", prompt 300 chars → prompt_chars 300

def test_parse_classifies_user_items(tmp_path):
    # "<task-notification>…" → user:task_notification; "Base directory for this skill…" → user:skill_body

def test_parse_skips_bad_lines(tmp_path):
    # a truncated JSON line and a {"type":"future-thing"} line → bad_lines == 1, no exception

def test_parse_streams_large_file(tmp_path):
    # 100_000 small assistant lines → 100_000 turns; parse must iterate the file handle (assert via a file of that size, runtime < 10 s)

def test_subagent_meta_and_inherited_prefix(tmp_path):
    # main has mids m1,m2,m3; a fork subagent (meta agentType "fork") starts with m1,m2 then n1 → inherited_turns 2, turns == [n1]
```

- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_transcripts.py -v` — Expected: FAIL (import error).
- [ ] **Step 3: Implement** the interfaces above in `transcripts.py`.
- [ ] **Step 4: Run** — Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Parse Claude Code transcripts into per-context records"`

---

### Task 3: Cost attribution (profile)

**Files:**
- Create: `src/ctxshaper/profile.py`, `tests/test_profile.py`

**Interfaces:**
- Consumes: `Context`, `Turn`, `ToolCall`, `Item` from Task 2.
- Produces:
  - `WEIGHTS_MAIN = {"in": 1.0, "cw": 2.0, "cr": 0.1, "out": 5.0}`, `WEIGHTS_SUB = {"in": 1.0, "cw": 1.25, "cr": 0.1, "out": 5.0}`
  - `CPT_DEFAULT = 2.2`, `CPT = {"user:subagent_message": 2.45, "user:skill_body": 2.6, "attach:invoked_skills": 2.6, "attach:skill_listing": 2.6, "result:Grep": 2.0}`
  - `context_cost(c: Context) -> float` — Σ over turns of usage × weights.
  - `presence_cost(tokens: float, turns_present: int, cw_weight: float) -> float` = `cw_weight*tokens + 0.1*tokens*(turns_present-1)` when `turns_present >= 1`, else 0.
  - `@dataclass Profile`: `total_wt: float, wt_by_group: dict[str, float]` (groups `main`, `sub`, `fork`), `n_main: int, n_sub: int, n_fork: int, shares: dict[str, float]` (category → fraction of `total_wt`), `startup_tokens: dict[str, list[int]]` (agent type → first-turn context sizes of non-inherited subagent contexts), `rebuild_wt: dict[str, float]` (`main`, `sub`), `delegations: Counter[str]` (subagent_type or `"(untyped)"` → Agent/Task calls in main contexts), `handback_tokens: list[int]`, `bad_lines: int, versions: Counter[str], window_days: int | None`.
  - `build_profile(contexts: list[Context], window_days: int | None) -> Profile`

Categories (keys of `shares`; each one's wt follows the re-baseline):
- `orchestration.reports` — `user:subagent_message` + `user:task_notification` items and Agent/Task tool results, presence-weighted over the turns until the next compaction boundary (or end).
- `orchestration.prompts` — Agent/Task/SendMessage tool inputs: output weight 5 × tokens, plus presence.
- `orchestration.handback` — `SubagentHandback` inputs in subagents: output weight × tokens.
- `orchestration.briefs` — `Write` inputs whose `file_target` lies in a scratch location (`/tmp/`, `.claude/jobs`, `scratchpad`, `.claude/plans`, `.claude/ctxshaper/scratch`): output weight plus presence.
- `rebuilds` — for each turn after the first in a segment (no compaction between it and the previous non-zero turn): `excess = cw − max(0, ctx(t) − ctx(prev))`; when `excess > 2000`, add `excess × (cw_weight − 0.1)`; split into `rebuild_wt["main"|"sub"]`.
- `fixed.subagent_startup` — for non-inherited subagent contexts: first-turn `in + cw_weight*cw + 0.1*cr + 0.1*ctx(t0)*(segment_len−1)`; record `ctx(t0)` in `startup_tokens[agent_type]`.
- `files` — Read and Bash file-view results, presence-weighted.
- `skills` — `user:skill_body`, `attach:invoked_skills`, `attach:skill_listing`, presence-weighted.
- `compaction.post` — each compaction's `post` tokens, presence-weighted until the next boundary.

Shares may overlap slightly as in the baseline; the report says so. Lever 3 (cross-context re-reads) and M5 (unused skills/MCP) are not computed in this phase.

- [ ] **Step 1: Write the failing tests** (synthetic contexts built directly as dataclasses, numbers chosen so the expected values are exact):

```python
def test_context_cost_main_and_sub_weights():
    # main turn in=10 cw=100 cr=1000 out=20 → 10 + 200 + 100 + 100 = 410
    # same turn in a sub → 10 + 125 + 100 + 100 = 335

def test_presence_cost():
    assert presence_cost(1000, 11, 2.0) == 2000 + 0.1*1000*10
    assert presence_cost(1000, 0, 2.0) == 0

def test_report_share_stops_at_compaction():
    # 2200-char subagent_message at turn 2 of a 10-turn main with a compaction at turn 6
    # → tokens 2200/2.45, present 6−2−1 … assert wt equals presence_cost(tokens, 3, 2.0)

def test_rebuild_detected_only_above_2000():
    # prev ctx 50k, next turn cw 52k with ctx 51k → excess 51k → counted; excess 1500 → not counted

def test_startup_tokens_by_type_excludes_inherited():
    # general-purpose sub first ctx 33000, investigator 8700, fork (inherited) ignored
    # → startup_tokens == {"general-purpose": [33000], "investigator": [8700]}

def test_delegations_count_untyped():
    # main Agent calls: subagent_type None, "general-purpose", "Explore" → {"(untyped)":1,"general-purpose":1,"Explore":1}

def test_shares_sum_reasonable():
    # every share in [0, 1]; sum ≤ 1.2
```

- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_profile.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `profile.py`.
- [ ] **Step 4: Run** — Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Attribute weighted cost to orchestration, rebuilds, startup, files and skills"`

---

### Task 4: Module recommendations

**Files:**
- Create: `src/ctxshaper/recommend.py`, `tests/test_recommend.py`

**Interfaces:**
- Consumes: `Profile` from Task 3.
- Produces:
  - `@dataclass Verdict`: `module: str, applies: bool, lever_share: float, upside_low: float, upside_high: float, reason: str`
  - `LEAN_TYPES = {"investigator", "test-runner", "implementer", "reviewer"}`
  - `recommend(p: Profile) -> list[Verdict]` for `M1` and `M2` only.

Rules (thresholds are designer's calls, constants at module top):
- M1 lever = `shares["fixed.subagent_startup"]` × (wt of general-purpose and untyped startups ÷ all startup wt). Applies when general-purpose + untyped delegations ≥ 5 in the window, the general-purpose startup median is ≥ 15,000 tokens, and the lever ≥ 1%. Upside = lever × 25%…60% (OVERVIEW §4.2). Reason names the measured general-purpose median and, when lean agents have data, their median.
- M2 lever = `orchestration.reports` + `orchestration.briefs` + `orchestration.prompts`. Applies when `orchestration.reports` ≥ 2%. Upside = reports × 30–70% + briefs × 10–50% + prompts × 0–20% (OVERVIEW §4.3).
- Too little data (fewer than 10 main contexts): `applies=False`, reason `not enough sessions in the window (N)`.

- [ ] **Step 1: Write the failing tests:** `test_m1_applies_with_heavy_general_purpose` (6 untyped delegations, median 33,000, lever 4.5% → applies, upside 1.125%–2.7%); `test_m1_off_when_lean_already` (median 9,000 → not applies); `test_m2_upside_formula` (reports 4.6%, briefs 3.8%, prompts 2.1% → low 1.76%, high 5.54%); `test_not_enough_sessions`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "Recommend M1 and M2 from the local profile"`

---

### Task 5: Health checks

**Files:**
- Create: `src/ctxshaper/health.py`, `tests/test_health.py`

**Interfaces:**
- Consumes: `Profile.versions`, `Profile.startup_tokens`.
- Produces:
  - `@dataclass Health`: `claude_version: str | None, installed: dict[str, bool]` (`m1`, `m2`), `disabled: set[str]`, `conflicts: list[str]`, `retired: list[str]`, `notes: list[str]`
  - `check(repo: Path, profile: Profile | None, env: Mapping[str, str]) -> Health`
  - `RETIREMENT_TABLE: dict[str, str]` — module → minimum Claude Code version at which it retires natively; empty in this release.

Rules: `claude_version` = highest version in `profile.versions` (fallback: `claude --version` output, if the binary exists, with a 3 s timeout; else `None`). `installed` from `.claude/ctxshaper/config.json` plus presence of the kit's hook entries in `.claude/settings.json`. `disabled` = config `enabled: false` modules ∪ `CTXSHAPER_DISABLE` values (`all` → both). `conflicts` lists, by settings file (`~/.claude/settings.json`, `.claude/settings.json`, `.claude/settings.local.json`) and event, any non-kit hook on `PreToolUse` whose matcher matches `Agent`, `Task` or `SubagentHandback` (regex match, or `*`/empty), and any non-kit `SubagentStop` hook — wording: `another PreToolUse hook also matches Agent (.claude/settings.json)`. `retired`: modules whose version threshold is met, plus `m1` when lean evidence exists and the general-purpose startup median has dropped below 12,000 tokens. Paths in `conflicts` are relative names only, never absolute.

- [ ] **Step 1: Write the failing tests:** `test_detects_installed_and_disabled_by_env`, `test_conflict_with_foreign_agent_hook`, `test_no_conflict_from_own_entries`, `test_m1_retired_on_small_gp_startup`, `test_missing_settings_is_fine`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "Add doctor health checks"`

---

### Task 6: Report rendering, anonymized export, `doctor` command

**Files:**
- Create: `src/ctxshaper/report.py`, `tests/test_report.py`
- Modify: `src/ctxshaper/cli.py` (wire `doctor`)

**Interfaces:**
- Consumes: `Profile`, `list[Verdict]`, `Health`.
- Produces:
  - `render(p: Profile, verdicts: list[Verdict], h: Health, scope: str) -> str`
  - `export(p: Profile, verdicts: list[Verdict], h: Health) -> dict` — keys: `schema` (`"ctxshaper-profile/1"`), `kit_version`, `window_days`, `counts` (`main`, `sub`, `fork`), `total_wt`, `shares`, `startup_median` (agent type → int, only for the built-in types `general-purpose`, `Explore`, `Plan`, `fork` and `LEAN_TYPES`; other custom types grouped as `other`), `rebuild_wt`, `delegations` (same type grouping), `verdicts`, `claude_version`. Nothing else.
  - CLI: `ctxshaper doctor [--all] [--repo PATH] [--days N (default 30)] [--root PATH] [--export FILE] [--json]`. Default scope is the git repo containing the cwd (`git rev-parse --show-toplevel`; fall back to cwd). `--json` prints the export dict instead of text.

Text layout (figures are the profile's; categories sorted by share; `(est.)` only on upside ranges):

```
context cost profile — <repo name | all projects>, last 30 days
  41 main sessions · 612 subagent contexts · 9 forks · 1.84B wt
  orchestration text in parent     11.2%   reports 4.1 · briefs 3.0 · prompts 2.4 · handback 1.7
  cache rebuilds                   10.9%   main 6.2 · subagents 4.7
  files read                       12.0%
  subagent startup                  4.1%   general-purpose median 31.8K · investigator 8.9K
  skill text                        5.2%
  after compaction                  4.8%
  (shares overlap slightly; sibling re-reads and unused skills are not measured yet)
modules
  M1 lean agents      applies   upside 1.0–2.5% (est.)   general-purpose starts at 31.8K tokens here
  M2 report contract  applies   upside 1.6–5.2% (est.)
health
  Claude Code 2.1.352 · M1 off · M2 off · no conflicts · retired: none · 0 unreadable lines
```

- [ ] **Step 1: Write the failing tests:**

```python
def test_render_contains_sections(sample_profile, sample_verdicts, sample_health):
    out = render(...)
    assert "context cost profile" in out and "modules" in out and "health" in out
    assert "(est.)" in out

def test_export_has_no_paths_or_names(tmp_path, ...):
    # contexts built under /home/someone/secret-project with a custom agent "secret-agent"
    blob = json.dumps(export(...))
    for needle in ("/home", "secret-project", "secret-agent", "someone"):
        assert needle not in blob

def test_doctor_cli_end_to_end(tmp_path, monkeypatch):
    # synthetic root with one repo dir; main(["doctor","--root",root,"--repo",repo,"--days","3650"]) == 0; output has "context cost profile"

def test_doctor_cli_export_writes_file(tmp_path): ...

def test_doctor_empty_store(tmp_path):
    # no transcripts → exit 0, prints "no transcripts found for <scope>"
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Run on real data (manual).** `python3 -m ctxshaper doctor --all --days 60` from a clone. Expected: finishes; shares are within a few points of `docs/baseline-2026-12-18.md` for the overlapping window. Record runtime and file count in the PR description, not in the repo.
- [ ] **Step 6: Commit** `git commit -m "Add the doctor command: profile, modules, health, anonymized export"`

---

### Task 7: Hook script — M1 deny-once and M2 block-once

**Files:**
- Create: `src/ctxshaper/hook.py`, `tests/test_hook_m1.py`, `tests/test_hook_m2.py`

**Interfaces:**
- Self-contained: imports only the standard library; must run when copied alone to `<repo>/.claude/ctxshaper/hook.py`. Reads config from `Path(__file__).parent / "config.json"`.
- Invocation: `python3 hook.py <mode>` with JSON on stdin; modes `pre-agent`, `pre-handback`, `subagent-stop`. Testable entry: `run(mode: str, payload: dict, env: Mapping[str,str], state_dir: Path, config: dict, agents_dir: Path) -> dict | None` (returns the JSON to print, or `None` to allow silently). `main()` wraps it: any exception → exit 0, no output.
- State: `state_dir = Path(tempfile.gettempdir()) / "ctxshaper" / <session_id>`; files are markers named by a SHA-256 prefix (16 hex) of the key.
- Config keys: `{"version": 1, "enabled": {"m1": true, "m2": true}, "report_cap_tokens": 500, "gp_startup_tokens": <int|null>, "lean_agents": ["investigator","test-runner","implementer","reviewer"]}`.

M1 `pre-agent` (matcher `Agent|Task`): allow when m1 is disabled (config or `CTXSHAPER_DISABLE`), when `tool_input.subagent_type` is anything other than empty/missing/`general-purpose`, when `prompt` or `description` contains `needs full tools` (case-insensitive), when none of the lean agents exist as kit-managed files in `agents_dir`, or when this delegation was already denied (key = `session_id` + `prompt`). Otherwise record the key and return:

```json
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
  "permissionDecisionReason": "<reason>"}}
```

Reason (one line): with `gp_startup_tokens` set: `general-purpose starts at ~33K tokens here. Use a lean agent: investigator (read-only), test-runner, implementer, reviewer. Add "needs full tools" to the prompt to bypass.` (the number formatted from config); without it, the same sentence starting `general-purpose subagents start much larger than lean ones.` Only installed lean agents are listed.

M2 applies only when `agent_type` (common input) is one of the installed lean agents and m2 is enabled. Size = `len(text) / 2.2` tokens.
- `pre-handback` (matcher `SubagentHandback`): text = `tool_input.message`. Over the cap and no marker for `agent_id` → record marker, deny with reason `over <cap> tokens: move details to .claude/ctxshaper/scratch/report-<agent_id[:8]>.md, return a summary and that path`.
- `subagent-stop` (matcher = lean agent names joined by `|`): text = `last_assistant_message`. Allow when `stop_hook_active` is true, or a marker for `agent_id` exists (from either mode). Over the cap → record marker, return `{"decision": "block", "reason": <same reason>}`.

- [ ] **Step 1: Write the failing tests**

```python
# test_hook_m1.py
def test_denies_untyped_once(tmp_path):   # first call → deny with "investigator"; same prompt again → None
def test_denies_general_purpose(tmp_path)
def test_allows_typed_and_fork(tmp_path):  # "Explore", "fork", "investigator" → None
def test_escape_marker(tmp_path):          # "Needs Full Tools" in prompt → None
def test_disabled_by_env(tmp_path):        # CTXSHAPER_DISABLE="m1" → None; "all" → None
def test_no_lean_agents_installed(tmp_path)
def test_reason_uses_measured_startup(tmp_path):  # gp_startup_tokens 33000 → "~33K tokens"
def test_hook_fail_silent(tmp_path):
    r = subprocess.run([sys.executable, HOOK, "pre-agent"], input="not json", capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""

# test_hook_m2.py
def test_handback_over_cap_denied_once(tmp_path)   # 1200 chars (>500 tokens? 1200/2.2=545) → deny; second → None
def test_handback_under_cap_allowed(tmp_path)      # 1000 chars → None
def test_stop_blocks_once(tmp_path)                # 2000 chars → block; stop_hook_active True → None
def test_stop_skips_after_handback_block(tmp_path) # marker from pre-handback → stop allows
def test_non_lean_agent_ignored(tmp_path)          # agent_type "Explore" → None
def test_main_session_ignored(tmp_path)            # no agent_type → None
```

- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_hook_m1.py tests/test_hook_m2.py -v` — FAIL.
- [ ] **Step 3: Implement** `hook.py`.
- [ ] **Step 4: Run** — PASS. Also `python3 -I src/ctxshaper/hook.py pre-agent < /dev/null` → exit 0, no output.
- [ ] **Step 5: Commit** `git commit -m "Add the M1 deny-once and M2 block-once hook script"`

---

### Task 8: Agent templates and `init` / `disable` / `enable` / `uninstall`

**Files:**
- Create: `src/ctxshaper/templates/agents/investigator.md`, `test-runner.md`, `implementer.md`, `reviewer.md`, `src/ctxshaper/install.py`, `tests/test_install.py`
- Modify: `src/ctxshaper/cli.py` (wire the four commands)

**Interfaces:**
- Consumes: `hook.py` file (package resource), `doctor` pipeline (Tasks 2–4) for the optional measured `gp_startup_tokens`.
- Produces:
  - `MANAGED_MARK = "<!-- managed by context-shaper -->"` (first body line of every template)
  - `HOOK_CMD = 'python3 "$CLAUDE_PROJECT_DIR/.claude/ctxshaper/hook.py" {mode}'`
  - `init(repo: Path, modules: set[str], gp_startup_tokens: int | None) -> list[str]` (returns human-readable actions)
  - `set_enabled(repo: Path, modules: set[str], on: bool) -> None`
  - `uninstall(repo: Path) -> list[str]`
  - CLI: `ctxshaper init [--repo PATH] [--modules m1,m2] [--no-profile]`, `ctxshaper disable|enable [m1|m2|all]`, `ctxshaper uninstall`. `init` runs the profile for the repo unless `--no-profile`, prints the two verdicts, and installs the requested modules (default: both) — installing is explicit, never inferred.

Templates — frontmatter `name`, `description` (one line; this is what Claude reads to pick), `tools`, `model: inherit`; body = `MANAGED_MARK`, the role in 2–4 lines, then the report contract:

| Agent | tools | Role |
|---|---|---|
| investigator | Read, Grep, Glob, Write | Read-only research; Write only under `.claude/ctxshaper/scratch/` |
| test-runner | Bash, Read, Grep, Glob, Write | Run tests/builds, diagnose failures, no source edits |
| implementer | Read, Edit, Write, Bash, Grep, Glob | Make a scoped code change |
| reviewer | Read, Grep, Glob, Bash, Write | Review a diff; no edits outside scratch |

Report contract text (identical in all four): write full findings to `.claude/ctxshaper/scratch/report-<short task slug>.md`; return to the parent only a summary of at most 300 words with: outcome, key facts the parent must act on, the report path; never paste file contents or long logs into the return.

`init` actions, in order, each idempotent:
1. Abort without writing if `.claude/settings.json` exists and is not valid JSON.
2. Write each template to `.claude/agents/<name>.md` unless a file exists without `MANAGED_MARK` (skip + note); overwrite kit-managed ones.
3. Copy `hook.py` to `.claude/ctxshaper/hook.py`; write `.claude/ctxshaper/config.json` (preserve existing `enabled` and `report_cap_tokens`; set `lean_agents` to the agents actually written).
4. Merge into `.claude/settings.json` `hooks`: `PreToolUse` `Agent|Task` → `pre-agent` (if m1); `PreToolUse` `SubagentHandback` → `pre-handback` and `SubagentStop` `<lean names>` → `subagent-stop` (if m2); each `{"type": "command", "command": HOOK_CMD, "timeout": 5}`. A kit entry is recognised by its command containing `.claude/ctxshaper/hook.py`; existing kit entries are replaced, all others kept in place. Write with 2-space indent, trailing newline, key order preserved.
5. Append `.claude/ctxshaper/scratch/` to `.gitignore` if absent.
6. Print the files to commit and the next step: `commit these files; teammates get them with git pull`.

`uninstall` removes kit entries from `settings.json` (and empty containers it leaves), kit-managed agent files, `.claude/ctxshaper/`, and the `.gitignore` line.

- [ ] **Step 1: Write the failing tests:** `test_init_fresh_repo` (files exist, settings has 3 kit entries, gitignore line), `test_init_idempotent` (run twice → identical bytes), `test_init_preserves_foreign_hooks` (existing Bash hook and another `Agent` hook kept, order kept), `test_init_refuses_invalid_settings` (nothing written, non-zero CLI exit), `test_init_skips_foreign_agent` (user's own `reviewer.md` untouched, `lean_agents` lacks `reviewer`, SubagentStop matcher lacks it), `test_init_only_m1` (no handback/stop entries), `test_disable_enable_roundtrip`, `test_uninstall_restores` (settings and gitignore byte-identical to before `init`), `test_templates_frontmatter` (each parses: `name` matches filename, `model: inherit`, `tools` as in the table, body starts with `MANAGED_MARK`).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "Add lean agent templates and init, disable, enable, uninstall"`

---

### Task 9: Live verification of the [verify] items, docs, PR

**Files:**
- Modify: `README.md` (status callout: phases 0–1 built, unverified in the harness; real install/usage commands replacing "planned"), `docs/superpowers/specs/2026-12-18-context-efficiency-design.md` §13 (record verification results), `CONTRIBUTING.md` (how to run tests)
- Create: `docs/verification-2026-12-19-phase-1.md`

- [ ] **Step 1: Full test run.** `uv run --with pytest pytest -q` — Expected: all pass. Also run on the oldest supported interpreter: `uv run --python 3.9 --with pytest pytest -q`.
- [ ] **Step 2: Live check in a throwaway repo (spends a small amount of subscription usage; owner runs it or approves it).** In a temp git repo: `python3 -m ctxshaper init --no-profile`, then in an interactive Claude Code session ask for a general-purpose delegation (e.g. "use a general-purpose agent to list the files here"). Record: (a) the deny reason reaches Claude and it retries with a lean agent; (b) the second untyped request in the same prompt is allowed; (c) a lean agent asked for a long report is blocked once and returns a short summary + path, in both auto mode (`SubagentHandback`) and default mode (`SubagentStop`); (d) `CTXSHAPER_DISABLE=all` silences both.
- [ ] **Step 3: Write** the results (pass/fail per item, Claude Code version, no transcript content) to `docs/verification-2026-12-19-phase-1.md`; update spec §13 marking the M1/M2 [verify] items with the outcome.
- [ ] **Step 4: Update README and CONTRIBUTING**; grep the whole repo for personal names, absolute home paths and private project names: `git grep -nE "/Users/|/home/[a-z]" -- . ':!tests'` — Expected: no matches.
- [ ] **Step 5: Commit, push the branch, open a PR** to `main` (do not merge): `git push -u origin feat/doctor-and-lean-agents`, `gh pr create`.

---

## Designer's calls in this plan (for the owner's review)

- Python, stdlib only; hooks call `python3`. **Windows teammates** may only have `py`/`python`: not handled in this phase; decided before team rollout (open question already pending).
- Hook script is copied into each repo (committed) so teammates need no package install.
- Lean agent names are unprefixed (`investigator`, …) for readability; collisions with a user's own agents are skipped, never overwritten.
- Lean agents get `Write` so they can honour the report contract; the prompt limits writes to the scratch dir for the read-only roles.
- M2 caps only the kit's lean agents (the contract is theirs), on both report paths: `SubagentHandback` (auto mode) and `SubagentStop` (other modes). In the baseline, 579 reports went through `SubagentHandback` against 40 Agent results.
- Cap 500 tokens, measured as characters ÷ 2.2; the agent prompt asks for ≤ 300 words so most reports never hit the hook.
- `doctor` thresholds (M1: ≥ 5 general-purpose delegations, median ≥ 15K, lever ≥ 1%; M2: reports ≥ 2%; ≥ 10 sessions) are first guesses, tuned by field data.
- Not in this phase: sibling re-reads (M3), unused skills/MCP (M5), session-start health check and self-retirement hook, installer without Python, plugin packaging.
