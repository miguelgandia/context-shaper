# A/B harness

`ctxshaper bench` measures whether the kit lowers the cost of Claude Code work without lowering quality. It implements the controlled-evidence part of the design (spec section 8.2). The field pilot remains the primary evidence; this harness is the controlled complement.

## What it answers, and what it cannot

It answers: on a fixed set of tasks, does an arm cost less than stock Claude Code (95% CI of relative savings), and is its pass rate non-inferior within a margin you fixed in advance?

It cannot answer how the kit behaves on your interactive work, and it cannot detect small quality losses. The honest limit: ~20 tasks can't detect small quality losses (0 failures in 20 bounds risk only at 13.9%). A pass authorizes a larger run and the field pilot, not a public claim.

## Arms

| Arm | Meaning |
|---|---|
| `A0` | stock Claude Code, on a checkout without the kit's project files |
| `A0p` | identical replica of A0; the difference A0 vs A0p is the noise floor |
| `m1` | lean agents only |
| `m2` | report contract only |
| `full` | m1 + m2 |

An arm passes only if the lower bound of its savings CI exceeds 10% and exceeds the A0/A0p noise, and it is non-inferior on pass rate. The noise floor must be measured: any savings verdict requires A0p trials in the run, and without them no arm can meet the savings bar (the report shows noise as n/a). Always include `A0p` in `--arms`. Reports list verdict blocks for every arm except A0 and A0p; A0p appears as the noise figure.

Non-inferiority is tested on pass rate only. The spec also asks for F1 on question tasks; that comparison is not implemented yet (`score` is in the ledger).

## Workload format

A workload is a JSON file that pins a set of SHA-pinned tasks (question tasks graded by token F1, change tasks graded by hidden tests) and a required pre-registered `margin`. It is validated before anything runs. The full format is defined in [bench/workloads/README.md](../bench/workloads/README.md).

## Isolation rules

- Every trial runs in a fresh clone (not a worktree), holding only the pinned SHA.
- A0 runs without the kit's project files; a repo that already ships `.claude/ctxshaper` is rejected.
- Hidden tests are copied into the clone only after Claude has finished, for grading.
- Auto memory is isolated because each trial runs in a fresh temporary path, so the project path (the memory key) is unique per trial.
- The ledger stores only ids, arm, rep, numbers, grades and error kinds. No prompts, answers, transcripts or machine paths.
- User-level `~/.claude` settings, plugins and hooks apply equally to every arm. Minimise them on the benchmark machine.
- The harness removes `CTXSHAPER_DISABLE` from the trial's process environment only. If it is set in the `env` block of a user-level `~/.claude/settings*.json`, it still reaches the hooks and silently turns kit arms into A0. Remove it there before a run.
- Each trial creates a new transcript directory under `~/.claude/projects/`, so `ctxshaper doctor --all` on the benchmark machine will include benchmark sessions.

## Running

1. Plan. Never calls `claude`:

   ```
   ctxshaper bench plan workload.json --arms A0,A0p,full --reps 1
   ```

   It prints `<N> trials` and a cost line. The cost is unknown until you have run a calibration pair.

2. Calibrate with a pair of arms:

   ```
   ctxshaper bench run workload.json --out calib --arms A0,A0p --yes
   ```

   Then plan again with `--from-ledger calib` to get `estimated cost: $X (est.)`, the mean cost per costed trial times the trial count. The spec's range is ~$100-300 per minimal run at Sonnet-class API prices (unverified); a calibration pair is ~$10-25.

3. Run. Without `--yes` the command refuses (`refusing to spend without --yes`, exit 2):

   ```
   ctxshaper bench run workload.json --out results --arms A0,A0p,full --reps 1 --seed 0 --yes
   ```

   Other options: `--model sonnet`, `--permission-mode default`, `--timeout 1800`. Billing goes to whatever login `claude` uses. Duplicate arms in `--arms` are counted and run once.

   Change tasks need a permission mode that lets `claude -p` edit files and run what the task needs without prompting (for example `acceptEdits`, plus any Bash access the task requires). Under `default` it cannot approve edits, so change tasks will likely fail in every arm and still cost money.

4. Report:

   ```
   ctxshaper bench report results [--margin M]
   ```

   The margin defaults to the one pre-registered in the workload and recorded in `run.json`; the seed, model and permission mode come from `run.json` and are printed in the header. `--margin M` must be in (0, 1); when it differs from the recorded margin the report says so (`margin: M (overrides pre-registered P)`). When no arm passes, the first line is `No arm passed. No savings claim.`

## Resuming and retrying

Runs append to `<out>/ledger.jsonl`; `run.json` is written on the first run. Re-running on the same output directory skips every (task, arm, rep) that already has a ledger line, so completed trials are not paid twice.

Settings cannot change within one `--out` directory. On resume, the workload name, `--seed`, `--model`, `--permission-mode` and `--reps` must match `run.json`, or `bench run` stops with `error: <field> differs from run.json ...` (exit 1) before spending anything. To change any of them, use a new `--out` directory. Arms can be added: resuming with new arms runs only their trials and records the ordered union of old and new arms in `run.json`, and the report covers all of them.

A trial's ledger line is written only after the trial finishes (including grading). If a run is interrupted (for example with Ctrl-C) during a trial, that trial has no ledger line and runs again on resume, so it may be paid twice.

Errored trials are not retried automatically: delete their ledger lines to retry them. A pair where either arm errored is dropped from comparisons (never imputed), and the report states pairs used and dropped, and errors per arm.
