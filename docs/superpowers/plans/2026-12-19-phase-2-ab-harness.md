# Phase 2: A/B Verifier Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `ctxshaper bench` command that runs the same tasks under different kit arms in fresh pinned clones with `claude -p`, grades them, and says whether an arm saves cost without losing quality (spec §8.2).

**Architecture:** A new package `src/ctxshaper/bench/` with one module per concern: workload file, pinned workspace, `claude -p` runner, grading, statistics, and the trial loop with a resumable JSONL ledger. The CLI gets `bench plan | run | report`. Every module that would spend money or touch the network takes an injectable executor so tests never call `claude` or the internet.

**Tech Stack:** Python ≥ 3.9, standard library only (`subprocess`, `json`, `random`, `statistics`, `tempfile`, `shutil`), pytest for tests.

**Spec:** `docs/superpowers/specs/2026-12-18-context-efficiency-design.md` (§8.2 A/B harness, §9 phase 2). Phase 2's exit criterion ("A0/A0' noise measured") needs a paid calibration run; this plan builds the harness and stops before any paid run. The calibration run is a separate step the maintainer starts by hand.

## Global Constraints

- Runtime: Python ≥ 3.9, standard library only. No Node requirement (spec §4).
- Never spend without consent: `bench run` refuses to start unless `--yes` is given; `bench plan` never calls `claude`.
- Tests never invoke `claude`, never touch the network; git fixtures are local repositories reached by `file://` URLs.
- Isolation: each trial in a **fresh clone**, not a worktree; the clone holds only the pinned SHA (spec §8.2 "Isolation").
- A0 runs on a checkout **without** the kit's project files (spec §8.2).
- Arms: `A0` stock; `A0p` identical replica of A0 (noise); `m1`; `m2`; `full` (m1+m2). Arm names are exactly these strings.
- Cost metric: `total_cost_usd` and `modelUsage` from `claude -p --output-format json`; never `usage` alone (it excludes subagents) (spec §8.2).
- Quality: question tasks graded by deterministic token F1; change tasks by hidden tests kept **outside** the clone until the run has finished (spec §8.2).
- Statistics: paired by task and repetition; bootstrap with a fixed, recorded seed; 95% intervals.
- Savings bar for an arm: the 95% CI lower bound of relative savings vs A0 exceeds 0.10 **and** exceeds the absolute A0/A0p relative difference (spec §8.2 "Savings bar").
- Non-inferiority: the 95% CI lower bound of (arm pass rate − A0 pass rate) is above −margin; margin is a required, pre-registered field of the workload file (spec §8.2 "Quality").
- The ledger stores no prompt text, answer text, transcript content or machine paths: only ids, arm, rep, numbers, grades and error kinds. Raw transcripts stay on the machine that ran them.
- Report wording never claims savings unless the bar passes, and always states the honest limit: "~20 tasks can't detect small quality losses (0 failures in 20 bounds risk only at 13.9%). A pass authorizes a larger run and the field pilot, not a public claim." (spec §8.2).
- Public repo: no personal names, machine paths or private project names in code, tests, fixtures or docs. English everywhere.
- Commits end with the trailers the controller gives; never push to `main`, never merge.

## Review Focus

1. A `claude -p` call that exits non-zero, times out, or prints non-JSON: the trial is recorded with an error kind, the run continues, and the report counts errors per arm. (Task 3, Task 6)
2. Re-running `bench run` on the same output directory: completed trials are skipped and never paid twice. (Task 6)
3. One arm of a pair errored: that pair is dropped from every comparison involving it, never imputed, and the report says how many pairs were used. (Task 5)
4. Hidden tests must not exist inside the clone while Claude works; they are copied in only for grading. (Task 2, Task 4)
5. A workload file with a missing margin, duplicate task id, unknown kind or a SHA that is not 40 hex characters is rejected before anything runs, with a message naming the task. (Task 1)

---

### Task 1: Workload file

**Files:**
- Create: `src/ctxshaper/bench/__init__.py` (empty), `src/ctxshaper/bench/workload.py`
- Create: `bench/workloads/README.md` (format reference, no real tasks)
- Test: `tests/bench/test_workload.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Task: id: str; repo: str; sha: str; kind: str; prompt: str; answer: Optional[str]; hidden_tests: Optional[str]; test_cmd: Optional[List[str]]`
- Produces: `@dataclass(frozen=True) class Workload: name: str; margin: float; tasks: List[Task]`
- Produces: `load_workload(path: Path) -> Workload`; raises `WorkloadError(ValueError)`.

Format: JSON `{"name": str, "margin": float, "tasks": [ ... ]}`. `kind` is `"question"` (requires `answer`) or `"change"` (requires `hidden_tests`, a directory path resolved relative to the workload file, and `test_cmd`, an argv list). `repo` is any git URL. `margin` in (0, 1).

- [ ] **Step 1: Write the failing tests** — `test_loads_question_and_change_tasks` (two tasks round-trip; hidden_tests resolved to an absolute path next to the workload file), `test_rejects_missing_margin`, `test_rejects_duplicate_ids`, `test_rejects_unknown_kind`, `test_rejects_short_sha` (`"abc123"`), `test_question_requires_answer`, `test_change_requires_hidden_tests_and_cmd`. Every rejection asserts the error message contains the offending task id (or `"margin"`).
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench/test_workload.py -q` — expect failures (module missing).
- [ ] **Step 3: Implement** `load_workload` with the checks above.
- [ ] **Step 4: Run** the same command — expect all pass.
- [ ] **Step 5: Write** `bench/workloads/README.md`: the format with one illustrative example using obviously fake values (`"repo": "https://example.invalid/repo.git"`, SHA of 40 zeros) and a note that real workloads use SHA-pinned public repositories, including at least one documentation-heavy repository (spec §8.2 "Workloads").
- [ ] **Step 6: Commit.**

### Task 2: Pinned workspace and arms

**Files:**
- Create: `src/ctxshaper/bench/workspace.py`
- Test: `tests/bench/test_workspace.py`

**Interfaces:**
- Consumes: `Task` (Task 1); `ctxshaper.install.init(repo: Path, modules: set, gp_startup_tokens: Optional[int]) -> list`, called with `gp_startup_tokens=None`.
- Produces: `ARMS: Dict[str, frozenset]` = `{"A0": frozenset(), "A0p": frozenset(), "m1": frozenset({"m1"}), "m2": frozenset({"m2"}), "full": frozenset({"m1","m2"})}`
- Produces: `prepare(task: Task, arm: str, root: Path) -> Path` — creates `root/<task.id>/<arm>/repo` with `git init`, `git fetch --depth 1 <repo> <sha>`, `git checkout --detach FETCH_HEAD`; then, if the arm has modules, runs the kit's `init` for them and commits nothing. Returns the clone path. Raises `WorkspaceError` if the fetched HEAD is not `sha`.
- Produces: `install_hidden_tests(task: Task, clone: Path) -> None` — copies `task.hidden_tests` into `clone` (same relative layout) for grading only.

- [ ] **Step 1: Write the failing tests** using a fixture that builds a local repository with two commits and serves it as `file://...`: `test_clone_holds_only_pinned_sha` (`git rev-list --all` in the clone prints exactly one commit equal to the first commit's SHA), `test_a0_and_a0p_have_no_kit_files` (no `.claude/ctxshaper`, no `.claude/agents/investigator.md`), `test_full_arm_has_kit_with_both_modules` (`.claude/ctxshaper/config.json` has m1 and m2 enabled), `test_m1_arm_enables_only_m1`, `test_hidden_tests_absent_until_installed` (path absent after `prepare`, present after `install_hidden_tests`), `test_unknown_arm_raises`, `test_wrong_sha_raises`.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench/test_workspace.py -q` — expect failures.
- [ ] **Step 3: Implement** `prepare` and `install_hidden_tests` with `subprocess.run([...], check=True, capture_output=True)`; git runs with `-c protocol.file.allow=always` only in tests' fixture setup, not in product code.
- [ ] **Step 4: Run** — expect pass.
- [ ] **Step 5: Commit.**

### Task 3: `claude -p` runner

**Files:**
- Create: `src/ctxshaper/bench/runner.py`
- Test: `tests/bench/test_runner.py`

**Interfaces:**
- Produces: `@dataclass class RunResult: ok: bool; error: Optional[str]; cost_usd: Optional[float]; model_usage: Dict[str, Any]; turns: Optional[int]; answer: str; seconds: float`
- Produces: `build_command(prompt: str, model: str, permission_mode: str) -> List[str]` returning exactly `["claude", "-p", prompt, "--output-format", "json", "--model", model, "--permission-mode", permission_mode]`.
- Produces: `run_claude(prompt: str, cwd: Path, *, model: str, permission_mode: str, timeout_s: int, executor: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> RunResult`. Error kinds, exact strings: `"timeout"`, `"exit:<code>"`, `"bad-json"`, `"no-cost"` (JSON lacks `total_cost_usd`). `answer` is the JSON `result` field. The child environment is the parent's minus `CTXSHAPER_DISABLE` (so a developer's kill switch cannot silently turn an arm into A0).

- [ ] **Step 1: Write the failing tests** with a fake executor: `test_builds_exact_command`, `test_parses_cost_usage_turns_and_answer` (fake stdout `{"total_cost_usd": 0.0123, "modelUsage": {"m": {"inputTokens": 5}}, "num_turns": 3, "result": "hi"}`), `test_timeout_recorded` (executor raises `subprocess.TimeoutExpired`), `test_nonzero_exit_recorded` (`exit:2`), `test_non_json_recorded`, `test_missing_cost_recorded`, `test_kill_switch_removed_from_env` (executor receives `env` without `CTXSHAPER_DISABLE` while the test sets it).
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench/test_runner.py -q` — expect failures.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — expect pass.
- [ ] **Step 5: Commit.**

### Task 4: Grading

**Files:**
- Create: `src/ctxshaper/bench/grade.py`
- Test: `tests/bench/test_grade.py`

**Interfaces:**
- Consumes: `Task` (Task 1), `install_hidden_tests` (Task 2).
- Produces: `f1(prediction: str, gold: str) -> float` — SQuAD-style: lowercase, strip punctuation, drop articles `a an the`, split on whitespace, token-multiset overlap; both empty → 1.0, one empty → 0.0.
- Produces: `grade(task: Task, answer: str, clone: Path, *, executor=subprocess.run, timeout_s: int = 600) -> Tuple[float, bool]` — question: `(f1, f1 >= 0.5)`; change: installs hidden tests, runs `task.test_cmd` in the clone, returns `(1.0, True)` on exit 0 else `(0.0, False)`; a test-command timeout counts as fail.

- [ ] **Step 1: Write the failing tests** — `test_f1_exact_match_is_one`, `test_f1_ignores_case_punctuation_articles` (`"The Answer!"` vs `"answer"` → 1.0), `test_f1_partial` (`"red blue"` vs `"red green"` → 0.5), `test_f1_empty_cases`, `test_question_pass_threshold`, `test_change_pass_and_fail_by_exit_code` (fake executor), `test_change_installs_hidden_tests_before_running` (executor asserts the file exists in the clone), `test_change_timeout_is_fail`.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench/test_grade.py -q` — expect failures.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — expect pass.
- [ ] **Step 5: Commit.**

### Task 5: Statistics and verdicts

**Files:**
- Create: `src/ctxshaper/bench/stats.py`
- Test: `tests/bench/test_stats.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Trial: task_id: str; arm: str; rep: int; cost_usd: Optional[float]; passed: Optional[bool]; score: Optional[float]; error: Optional[str]`
- Produces: `pairs(trials: List[Trial], arm: str, base: str = "A0") -> List[Tuple[Trial, Trial]]` — matched on `(task_id, rep)`, both error-free.
- Produces: `bootstrap_ci(values: List[float], stat: Callable[[List[float]], float], *, n: int = 10000, seed: int, level: float = 0.95) -> Tuple[float, float, float]` → `(point, low, high)`; percentile method; resamples pairs, not trials.
- Produces: `relative_savings(pairs) -> float` = `1 - sum(arm cost) / sum(base cost)` (ratio of sums, resampled by pair).
- Produces: `@dataclass class ArmVerdict: arm: str; n_pairs: int; dropped: int; savings: Tuple[float,float,float]; pass_diff: Tuple[float,float,float]; noise: Optional[float]; meets_savings_bar: bool; non_inferior: bool`
- Produces: `verdict(trials, arm, *, margin: float, seed: int) -> ArmVerdict` — `noise` is `abs(relative_savings(pairs(trials, "A0p")))` when A0p trials exist, else `None`; `meets_savings_bar` is `savings.low > 0.10 and (noise is None or savings.low > noise)`; `non_inferior` is `pass_diff.low > -margin`. With fewer than 2 pairs both flags are `False`.

- [ ] **Step 1: Write the failing tests** — `test_pairs_drop_errored_and_unmatched` (and `dropped` counted in the verdict), `test_bootstrap_is_deterministic_for_seed`, `test_bootstrap_ci_brackets_point`, `test_relative_savings_ratio_of_sums` (base 1.0, 3.0; arm 0.5, 1.5 → 0.5), `test_clear_saving_meets_bar` (20 pairs, arm costs 60% of base with small jitter → `meets_savings_bar`), `test_noise_above_savings_fails_bar` (A0p differs from A0 by 40% while arm saves 30%), `test_quality_drop_fails_non_inferiority` (arm fails 6/20 where A0 passes 20/20, margin 0.1), `test_too_few_pairs_never_passes`.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench/test_stats.py -q` — expect failures.
- [ ] **Step 3: Implement** with `random.Random(seed)`.
- [ ] **Step 4: Run** — expect pass.
- [ ] **Step 5: Commit.**

### Task 6: Trial loop and ledger

**Files:**
- Create: `src/ctxshaper/bench/loop.py`
- Test: `tests/bench/test_loop.py`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces: `trial_order(workload: Workload, arms: List[str], reps: int, seed: int) -> List[Tuple[str, str, int]]` — every `(task_id, arm, rep)` exactly once, shuffled with `random.Random(seed)` so arm order does not follow time of day.
- Produces: `run_all(workload, arms, reps, out: Path, *, seed: int, model: str, permission_mode: str, timeout_s: int, run=run_claude, prepare=prepare, grade=grade) -> List[Trial]` — appends one JSON line per finished trial to `out/ledger.jsonl` (fields: the `Trial` fields plus `turns`, `seconds`, `model_usage`); writes `out/run.json` once (`{"workload": name, "seed", "model", "permission_mode", "arms", "reps", "claude_version"}`); skips trials already in the ledger; prepares each trial in a fresh temporary root and deletes it afterwards; a crash in one trial is recorded as `error: "harness:<ExceptionName>"` and the loop continues.
- Produces: `read_ledger(out: Path) -> List[Trial]`.

- [ ] **Step 1: Write the failing tests** with fake `run`, `prepare`, `grade`: `test_order_covers_every_trial_once`, `test_order_deterministic_for_seed`, `test_ledger_written_per_trial`, `test_resume_skips_completed_trials` (second call with the same `out` calls `run` zero times), `test_runner_error_recorded_and_loop_continues`, `test_harness_exception_recorded`, `test_ledger_holds_no_text` (fake answer `"SECRET-ANSWER"` and prompt `"SECRET-PROMPT"` never appear in `ledger.jsonl` or `run.json`), `test_temp_workspace_removed`.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench/test_loop.py -q` — expect failures.
- [ ] **Step 3: Implement**; `claude_version` comes from `claude --version` through the same injectable executor and is `"unknown"` on failure.
- [ ] **Step 4: Run** — expect pass.
- [ ] **Step 5: Commit.**

### Task 7: CLI, report and docs

**Files:**
- Modify: `src/ctxshaper/cli.py` (add the `bench` subcommand group)
- Create: `src/ctxshaper/bench/report.py`
- Create: `docs/harness.md`
- Modify: `README.md` (one short "Measuring with the harness" section linking `docs/harness.md`)
- Test: `tests/bench/test_cli_bench.py`, `tests/bench/test_bench_report.py` (test basenames must not repeat those in `tests/`)

**Interfaces:**
- Consumes: Tasks 1, 5, 6.
- Produces CLI:
  - `ctxshaper bench plan WORKLOAD [--arms A0,A0p,full] [--reps 1]` — prints the number of trials and, only if `--from-ledger DIR` is given, `estimated cost: $X (est.)` = mean `cost_usd` in that ledger × trials; otherwise `estimated cost: unknown (run a calibration pair first)`. Never calls `claude`.
  - `ctxshaper bench run WORKLOAD --out DIR [--arms ...] [--reps 1] [--seed 0] [--model sonnet] [--permission-mode default] [--timeout 1800] --yes` — exits 2 with `refusing to spend without --yes` when `--yes` is missing.
  - `ctxshaper bench report DIR [--margin M]` — margin defaults to the one recorded via the workload in `run.json` (add `"margin"` to `run.json` in this task).
- Produces: `render_report(verdicts: List[ArmVerdict], errors: Dict[str, int], run_meta: dict) -> str` — one block per arm: pairs used and dropped, savings point and 95% CI as percentages, pass-rate difference CI, noise, and the two flags as `meets savings bar: yes/no` and `non-inferior: yes/no`; then errors per arm; then the honest-limit sentence from Global Constraints verbatim. When no arm passes both flags the first line is `No arm passed. No savings claim.`

- [ ] **Step 1: Write the failing tests** — `test_run_refuses_without_yes`, `test_plan_counts_trials` (2 tasks × 3 arms × 2 reps → `12 trials`), `test_plan_estimate_unknown_without_ledger`, `test_plan_estimate_from_ledger_is_labelled_est`, `test_report_contains_honest_limit`, `test_report_no_claim_when_nothing_passes`, `test_report_lists_dropped_pairs_and_errors`, `test_unknown_arm_rejected`.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/bench -q` — expect failures.
- [ ] **Step 3: Implement** the CLI and report.
- [ ] **Step 4: Write** `docs/harness.md`: what the harness answers and what it cannot; arms; workload format (link to `bench/workloads/README.md`); isolation rules; how to run a calibration pair (`--arms A0,A0p`) before a full run; cost is unknown until calibrated and the spec's range is `~$100–300 per minimal run at Sonnet-class API prices (unverified)`; billing goes to whatever login `claude` uses; user-level `~/.claude` settings, plugins and hooks apply equally to every arm and should be minimised on the benchmark machine; the honest limit.
- [ ] **Step 5: Run** `uv run --with pytest pytest -q` and `uv run --python 3.9 --with pytest pytest -q` — expect all pass.
- [ ] **Step 6: Commit.**
