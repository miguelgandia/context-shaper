# Phase 1 live verification (2026-12-19)

This is one small live check that the M1 and M2 hooks behave as designed inside a real Claude Code session. It is **not** a savings measurement: it says nothing about how many tokens the kit saves. That is the job of the A/B harness, which has not been run yet.

## Method

Install the kit into a throwaway git repository with `ctxshaper init --no-profile`, then drive Claude Code non-interactively (`claude -p`) with prompts built to trigger each hook once. Watch what the hook did and what Claude did next.

## Environment

- Claude Code 2.1.353, run as `claude -p`
- Small model (`haiku`)
- A throwaway git repository containing nothing but the installed kit
- Runs a–d and the first follow-ups used a repository that happened to sit inside the Claude Code config directory (`~/.claude`); see the note under the results
- Eleven runs in total; API-equivalent cost about $0.15 (run on a subscription login, no API key)

## Results

| # | Scenario | Observed | Verdict |
|---|---|---|---|
| a | Prompt explicitly asks for a general-purpose agent | The M1 `PreToolUse` deny fired and Claude saw the reason. Claude retried with the escape marker ("needs full tools") and the call passed | Deny-once: PASS. Routing to a lean agent: not observed (the user asked for general-purpose) |
| a2 | Neutral "delegate to a subagent" (read task) | Claude picked the built-in `Explore` itself; the hook allowed it | PASS (no false deny) |
| a3 | Neutral "delegate this change" (edit task) | Claude picked the kit's `implementer` directly; no deny needed | PASS: lean agents get chosen once installed |
| b | Lean investigator asked for a 600+ word report in its reply | Claude fanned out to four investigators. One over-cap `SubagentHandback` was denied once with the reason, and the agent re-delivered a short summary. Its write of the report file was denied | Handback block-once: PASS. Report file: FAIL |
| c | Same, with exactly one investigator | `SubagentStop` blocked once and the subagent continued. Its report-file write was denied as "a sensitive file". The second stop was allowed (never blocked twice), so the long report still reached the parent | SubagentStop block-once: PASS. Report file: FAIL |
| d | `CTXSHAPER_DISABLE=all`, explicit general-purpose request | No deny; general-purpose ran | PASS |

In run a3, the subagent's own Bash and Write calls were then denied by `-p` background permissions. That is unrelated to the kit.

**Confound in runs b and c.** Those runs used a repository inside `~/.claude`, where Claude Code treats every file as sensitive: a control run showed that even a plain `notes/t3.md` write was refused there. Repeated in a repository outside `~/.claude`, a direct write to `.claude/ctxshaper/scratch/` was still refused as sensitive, while `.ctxshaper/scratch/` and `notes/` were allowed. So the root cause below holds, and runs b and c overstate nothing about the hooks themselves.

| # | Scenario (after the fix, repository outside `~/.claude`) | Observed | Verdict |
|---|---|---|---|
| e | Exactly one investigator asked for a 600+ word report in its reply | `SubagentStop` blocked once; the investigator wrote a 375-word report to `.ctxshaper/scratch/report-<id>.md` and returned a short summary with that path | Report contract: PASS |

## The FAIL and its fix

**Root cause.** The report contract told subagents to write full findings to `.claude/ctxshaper/scratch/`. Claude Code treats files under `.claude/` as sensitive and refused those writes (the auto-mode classifier in run b, a "sensitive file" denial in run c). The detail could not be saved, and after the single block the long report reached the parent anyway, which defeats the contract.

**Fix (ruling R17).** The scratch directory moved to the repo-root `.ctxshaper/scratch/`, which `init` adds to `.gitignore` and `uninstall` removes again. The hook's reason text and all four agent templates use the new path; `doctor` still recognizes the old path so older transcripts are counted. The kit's own files (agents, hook, settings entries) stay under `.claude/`. The fix is covered by unit tests and was re-run live (run e above): the report file is written and the parent receives only the summary and the path.

## Observation: the escape hatch

The M1 deny reason names the escape hatch. When the user explicitly asks for a general-purpose agent, Claude uses it (run a). That is acceptable: it honours the user's request, and the hook only denies once. It does mean M1 steers Claude's own choices, not an explicit user request.

## Limits

One run per scenario, a small model, a trivial repository, and non-interactive mode. Nothing here measures token or cost impact, and behaviour on other Claude Code versions or models is untested.
