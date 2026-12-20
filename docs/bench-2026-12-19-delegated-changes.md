# Harness run: delegated code changes (2026-12-19)

Second paid run of `ctxshaper bench`, on the workload class the spec names for M1 and M2: changes that Claude makes through subagents.

## Setup

- Workload: [`bench/workloads/click-8.1.7-delegated-changes.json`](../bench/workloads/click-8.1.7-delegated-changes.json), 5 small additive changes to `pallets/click` pinned to tag 8.1.7 (`874ca2bc`). Each prompt asks Claude to have one subagent investigate and a different subagent make the change, without editing files itself.
- Grading: hidden checks in [`bench/workloads/hidden/`](../bench/workloads/hidden/), copied into the clone only after Claude finishes. Before the run, every check was confirmed to fail on the pinned source and to pass with a reference implementation.
- Claude Code 2.1.353, `claude -p`, model `sonnet`, permission mode `acceptEdits`, arms A0, A0p and full (M1 + M2), 2 repetitions, seed 0, margin 0.1.
- 30 trials, no errors. API-equivalent cost about $10.30 (subscription login, no API key).

## Results

| Arm | Trials | Mean cost per trial | Total | Passed |
|---|---|---|---|---|
| A0 | 10 | $0.364 | $3.64 | 10 |
| A0p | 10 | $0.368 | $3.68 | 10 |
| full | 10 | $0.295 | $2.95 | 10 |

- **Noise (A0p vs A0): 1.1%.**
- **full vs A0: savings 19.1% (95% CI 14.3% to 23.4%).** Meets the savings bar (lower bound above 10% and above noise).
- **Pass-rate difference: 0% (95% CI 0% to 0%).** Every trial in every arm passed; non-inferior at margin 0.1.
- Cheaper in 9 of 10 pairs. The exception: `export-param-source`, repetition 0, where full cost 1% more.
- Independent recheck: the bootstrap reproduces 14.2%–23.3% with other seeds, and resampling whole tasks instead of pairs gives 14.1%–23.5%. `total_cost_usd` equals the sum of `modelUsage` costs in every trial. Arms were interleaved in time (mean run position A0 12.8, A0p 12.6, full 10.8), so cache warm-up does not favour one arm.

## What the kit did

- Without the kit, Claude delegated to `general-purpose` and `Explore` in all 20 A0/A0p trials.
- With the kit, it chose the lean `investigator` and `implementer` itself in all 10 trials. M1 never had to deny a call: the installed agents were enough to change the choice.
- M2 blocked an over-cap report (via `SubagentStop`) at least once in 6 of the 9 `full` trials whose transcripts could be matched, 12 blocks in all. A0 and A0p transcripts show no hook events and no lean agents.

## Limits

Ten pairs on five small tasks in one repository, one model, non-interactive mode, and prompts that explicitly ask for subagents. The 95% interval reflects variation across these tasks only. Per the spec, a pass authorizes a larger run and the field pilot, not a public savings claim: ~20 tasks can't detect small quality losses (0 failures in 20 bounds risk only at 13.9%).
