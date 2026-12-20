# Harness calibration run (2026-12-19)

First paid run of `ctxshaper bench`. It measures the harness's noise floor (A0 vs its identical replica A0p), which is phase 2's exit criterion, and adds one `full` arm (M1 + M2) on the same tasks.

## Setup

- Workload: [`bench/workloads/click-8.1.7-calibration.json`](../bench/workloads/click-8.1.7-calibration.json), 10 short questions about `pallets/click` pinned to tag 8.1.7 (`874ca2bc`). Every gold answer was checked against the source at that commit. Each prompt asks Claude to research with a subagent and answer in at most five words.
- Claude Code 2.1.353, `claude -p`, model `sonnet`, permission mode `acceptEdits`, 2 repetitions, seed 0, margin 0.1.
- 60 trials, no errors. API-equivalent cost about $8.80 (subscription login, no API key).

## Results

| Arm | Trials | Mean cost per trial | Total | Passed |
|---|---|---|---|---|
| A0 | 20 | $0.147 | $2.93 | 16 |
| A0p | 20 | $0.145 | $2.91 | 15 |
| full | 20 | $0.146 | $2.93 | 18 |

- **Noise (A0p vs A0): 0.8%.** Two identical arms differ by under 1%, so the 10% savings bar, not noise, is the binding threshold for this kind of workload.
- **full vs A0: savings 0.1% (95% CI −2.4% to 2.8%).** No saving and no added cost.
- **Pass-rate difference: +10% (95% CI −10% to +30%).** Not non-inferior by the strict rule (the lower bound equals the margin), with 20 pairs.

## Why the kit did nothing here

In all 20 `full` trials Claude delegated to the built-in `Explore` agent, which M1 does not intercept, and the short answers never crossed M2's cap. No hook fired. This workload measures noise well and shows the kit adds no overhead, but it does not exercise the levers. Measuring savings needs the workload class the spec names: multi-subagent tasks with long reports and general-purpose delegations.

## Workload issues found

- `param-sources` expects `5`; answers written as `five` score 0 under token F1.
- `help-width` is ambiguous: click's text wrapper uses 78 columns, while `HelpFormatter`'s `max_width` default is 80.

Fix both before reusing this workload as a quality check.
