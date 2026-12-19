# Context Shaper — Context-Efficiency Kit for Claude Code Teams — Design v4

| | |
|---|---|
| Status | Draft v4, for review. Nothing has been built. Supersedes v3 (`2026-12-18-living-memory-design.md`). |
| Date | 2026-12-18 |
| Name | **Context Shaper** (decided 2026-12-19). CLI/package `ctxshaper`; repository `context-shaper`. License open. |
| Inputs | v3 design; external review kit (not included in this repository); verification of that review (`docs/review-analysis-2026-12-18.md`); token re-baseline (`docs/baseline-2026-12-18.md`) |

---

## 0. What changed from v3, and why

v3 bet that the largest avoidable cost was **re-reading documents**, and built a "living memory" around it. Two pieces of evidence killed that bet:

1. **The re-baseline** (current clients only, ≥ 2.1.319) shows cross-context re-reads are **≤ 5.9%** of cost and identical same-context re-reads **0.05%**. The large buckets are elsewhere: orchestration text (13.0%), cache rebuilds after idle gaps (12.0%), fixed overhead (8.5%, with general-purpose subagents starting at ~33K tokens vs ~8.7K for a restricted custom agent) and skill text (5.7%).
2. **The external review**, independently verified (35 of 42 findings confirmed, none wrong), showed v3's first build item was already shipped and then removed natively (Read dedup: added in 2.1.86, removed in 2.1.317), and that several mechanisms v3 relied on don't work as assumed (§11).

v4 keeps v3's principles (native first, zero maintenance, push don't pull, verifier before claims) and re-targets the **measured** levers. Team memory survives only as an optional, later module whose value is knowledge sharing, not token savings.

---

## 1. Intent

A team of developers, all on Claude Code, on different computers, wants to **spend less on context without losing quality and without anyone having to remember to do anything.** The kit installs once into a repository and then:

- makes subagents start small and report back small;
- shares heavy context between sibling subagents through the prompt cache instead of re-reading it;
- avoids paying full cache rebuilds on stale, oversized contexts;
- surfaces fixed overhead nobody uses;
- measures every machine so each team sees its own profile;
- **switches off any part that Claude Code starts doing natively.**

Origin requirement unchanged: people forget manual steps, so nobody should have to remember maintenance. **One install; zero maintenance; at most one guided, one-time step per developer.**

---

## 2. Evidence

### 2.1 Where cost goes (re-baseline)

One heavy user, 119 main sessions, 2,135 subagent contexts, all on Claude Code ≥ 2.1.319. Cost-weighted shares (cache read 0.1, cache write 1.25–2, output 5). Full method and limits: `docs/baseline-2026-12-18.md`.

| Rank | Lever | Share of cost | Native coverage today |
|---|---|---|---|
| 1 | Orchestration text kept in the parent (subagent reports 4.6%, brief files 3.8%, Agent prompts) | 13.0% | None |
| 2 | Cache rebuilds after idle gaps (main sessions resumed after > 1 h: 6.8%; subagents idle 5–60 min: 3.8%) | 12.0% | TTLs only (1 h main, 5 min subagents) |
| 3 | Files re-read across contexts (siblings 3.7%, parent 1.2%, earlier sessions 1.0%) | ≤ 5.9% | Forks inherit parent reads, but forks are 0.8% of subagents |
| 4 | Fixed overhead of general-purpose subagents | ~4.5% | Tool deferral helped main sessions only |
| 5 | Skill text (body 2.7%, re-injection after compaction 1.8%, listing 1.0%) | 5.7% | Re-injection is native behaviour |
| 6 | Post-compaction baseline (overlaps 5) | 5.0% | Native compaction |
| 7 | Paging through the same file | 1.7% | None |
| — | Same-context identical re-reads | 0.05% | Not a lever |

Combined addressable share across levers 1–5 is roughly **25–35% of cost (est.)**, before discounting what each mechanism can actually capture. That figure is an upper bound from one user; the verifier and team profiles decide the real number.

### 2.2 Prior art and research

- **graphify** advertises "71x fewer tokens"; its benchmark divides whole-corpus tokens by a capped query output and never grades correctness. Independent tests found +37.5% to +101% tokens at equal quality and near-zero voluntary use of the graph. (Caveat from the review: graphify issue #5640 used the Oh My Pi harness and three JavaScript tasks.)
- **Optional tools are ignored** (graphify issues; CodeCompass, arXiv 2602.20048: 58% of trials never called the graph).
- **Pushing context is double-edged:** one study finds context files raise cost > 20% without improving success (arXiv 2602.11988); another finds lower runtime and output tokens (arXiv 2601.20404). Anything v4 pushes into context must earn its place in the verifier.

### 2.3 Lessons carried forward

1. Push, don't pull — but only what pays for itself.
2. Replace, don't add.
3. Measure the real workload, not a proxy.
4. Native features move fast: design every module to retire itself.
5. No public numbers without the verifier.

---

## 3. Goals, non-goals, anti-goals

**Goals**
- Measurably lower total cost (main + subagents) per unit of completed work, with no correctness loss.
- Zero maintenance after install; at most one guided one-time step per developer.
- Native Claude Code features first.
- Per-machine and team-level visibility of where cost goes.
- Each module auto-disables when Claude Code covers it natively.

**Non-goals**
- Other agents (all users are on Claude Code).
- Code graphs, semantic indexes, vector search.
- Third-party SaaS.
- GitLab/Bitbucket.
- Re-implementing native features (Read dedup, compaction, forks).

**Anti-goals**
- Total cost rises or quality drops in the verifier or the field pilot.
- Nudges become noise.
- Blocking a developer's work, even briefly, without a clear and immediate benefit.
- Interfering with other plugins, hooks or settings.
- Leaking transcripts, secrets or personal data.
- Publishing numbers that don't come from the verifier.

---

## 4. Constraints (verified)

- Claude Code, modern (checked against 2.1.352). Native install needs **no Node**, so the installer can't depend on `npx` alone.
- Project hooks, agents and rules are committed files that reach everyone via `git pull` (after folder trust). A project-scope plugin needs a per-clone install, except from a local directory marketplace; on Team, **managed settings can force-enable** a plugin org-wide.
- `SessionStart` supports only `command` and `mcp_tool` handlers; `http` is unsupported there, and MCP is unavailable at launch.
- `SubagentStart` input carries `agent_id` and `agent_type`, **not the task**. It also fires on resume and per in-process teammate message.
- `updatedToolOutput` must match the tool's output shape; matching hooks run in parallel; there is no reliable way to know another hook rewrote the same output.
- Hook `additionalContext` added mid-session is replayed on resume.
- Claude Code can clear old tool results from context with no hook event.
- `claude -p` treats the folder as trusted (runs project hooks/MCP); it always uses `ANTHROPIC_API_KEY` when present; `--bare` skips hooks but can't use the subscription login.
- Claude Team plan usage limits are per member; nothing pools.
- Cache TTL: 1 h for main conversations, 5 min for subagents on subscription.
- Hosting: both GitHub.com and GitHub Enterprise Server (GHES) must work. On GitHub.com, PRs opened with `GITHUB_TOKEN` create approval-required runs; on GHES 3.23 events from `GITHUB_TOKEN` create no runs. `claude-code-action` accepts `anthropic_api_key` or `claude_code_oauth_token` (tied to the subscription of whoever ran `claude setup-token`) and needs manual setup on GHES.

---

## 5. Approach

### 5.1 Options considered

| Option | What it is | Verdict |
|---|---|---|
| A. Living memory (v3) | Capture, consolidate, inject learned facts; dedup re-reads | Rejected as the core: targets ≤ 5.9%; key mechanisms invalid or natively redundant. Kept as optional module M6 |
| B. Guidance only | A `CLAUDE.md` section telling Claude to use small agents, short reports, etc. | Rejected as the mechanism: optional guidance is ignored and pushes text into every context. Used only as a fallback inside modules |
| **C. Native-config kit with hooks as guard-rails (chosen)** | Generate native artifacts (custom agents, rules, settings) that make the cheap path the default; use hooks only to measure and enforce at decision points | Changes defaults instead of asking Claude to choose; mostly static files; easy to retire per module |

### 5.2 Principles

1. **Make the cheap path the default path** (configuration over persuasion).
2. **Hooks enforce at decision points, never chatter.** A hook may block or rewrite an action with a one-line reason; it never injects recurring reminders.
3. **Every module ships with a kill switch, a verifier arm and a native-retirement check.**
4. **Measure locally first** (`doctor`), so a team knows which modules pay for it before enabling them.

---

## 6. Modules

Each module states: mechanism, native features used, what it targets, risks, retirement trigger. Mechanisms marked **[verify]** depend on behaviour the builder must confirm before relying on it.

### M0 — `doctor`: local profiler (zero LLM)

- Reads the machine's local transcripts and request logs; produces the §2.1 breakdown for that machine and that repo. Same method as the re-baseline (usage deduped by `message.id`, calibrated chars-per-token, cache-rebuild detection, fork identification via `isFork`/`agentType`).
- Reports which modules would apply and their estimated upside on this machine.
- Exports an **anonymized** aggregate (no paths, prompts or content) that a developer may choose to share for a team profile.
- Also checks installation health: hooks active, conflicts with other hooks, Claude Code version, which modules are retired.
- **Ships first.** Before any other module, the team runs it on 2–3 machines; modules whose lever is small for this team stay off.

### M1 — Lean agents (lever 4, and part of lever 1)

- **Mechanism:** the installer generates project custom agents in `.claude/agents/` for the repo's common delegations (for example: read-only investigator, test runner, implementer, reviewer), each with a minimal `tools:` allowlist and an explicit `model:`. Restricted agents measured ~8.7K startup tokens vs ~33K for general-purpose.
- **Making it the default:** a `PreToolUse` hook on the `Agent` tool. When the requested type is general-purpose (or untyped) and a lean agent matches, it **denies with a one-line reason naming the lean agent** (Claude retries with it). Rewriting the type silently via `updatedInput` is possible **[verify]** but off by default, because the task may need tools the lean agent lacks.
- **Escape hatch:** an explicit marker in the delegation (e.g. "needs full tools") passes through untouched.
- **Risks:** wrong agent for the task → retries cost turns. The verifier measures retries; the hook stands down after one denial per delegation.
- **Retire when:** Claude Code natively sizes general-purpose subagent startup near restricted agents, or routes to custom agents by default.

### M2 — Report contract (lever 1: 13%)

- **Mechanism:** lean agents' system prompts (M1) require: write full findings to a file under a git-ignored scratch dir, return to the parent **a short structured summary plus the file path**, within a size cap **(proposed: ~300–500 tokens)**.
- **Enforcement:** a `SubagentStop` hook checks the final message size **[verify: input includes the final message and blocking makes the subagent continue]**. Over the cap, it blocks once with a reason ("over N tokens: move details to <path>, return a summary"). Never blocks twice.
- **Briefs (3.8%):** stable instructions move from per-call briefs into the agent definitions (they live in the subagent's own cached context, not the parent's). Per-call prompts carry only the task and pointers.
- **Risk:** detail the parent truly needs is hidden in a file → the parent re-reads it, eating the saving. The verifier counts these reads.
- **Retire when:** Claude Code natively stores subagent results outside the parent context or caps them.

### M3 — Shared context packs for siblings (lever 3: ≤ 5.9%, mostly siblings)

- **Hypothesis:** if sibling subagents of the same type start with an **identical prefix** that already contains the heavy shared context (specs, configs), the second and later siblings read it from cache (0.1x) instead of each reading files fresh.
- **Mechanism:** generate small, byte-stable "context packs" (digests of the repo's heaviest shared documents, chosen from `doctor` data) and preload them via the agent definition's `skills:` field **[verify: preloaded skills sit in the cached prefix, in a stable order, before the task diverges]**. Packs carry source hashes; if a source changes, the pack regenerates locally on next session start (no LLM: extractive or author-written), and stale packs are not loaded.
- **Risk:** packs add startup tokens to every sibling, including ones that don't need them. Break-even requires a displacement rate the verifier must measure (review finding: 1,500 tokens to avert a 4,000-token read needs 37.5% displacement).
- **Status:** experimental, off by default, enabled per agent type only where `doctor` shows heavy sibling re-reads.
- **Retire when:** forks (which inherit the parent's cache) become the common delegation path.

### M4 — Cache-idle guard (lever 2: 12%)

Two separate cases:

- **Main session resumed after the 1 h TTL with a large context (6.8%).** On the first user prompt after resume, a `UserPromptSubmit` hook computes idle time from the transcript and estimated context size. Above a threshold **(proposed: idle > 60 min and context > 150K tokens)** it **blocks that one prompt** with a one-line message: "cache expired; continuing re-sends ~N tokens. `/compact` first (saves ~X over the next turns) or send again to continue as is." The second send always passes. This is the only interactive moment in the kit; it fires at most once per resume.
  - **Honest limit:** compaction itself reads the full context once, so the saving is only in later turns. The verifier must show net savings before this ships enabled.
- **Subagents idle 5–60 min (3.8%).** Typically a parent resuming a subagent after waiting on siblings. Lean agent prompts (M1/M2) and a `PreToolUse` check on resuming a subagent idle > 5 min prefer spawning a fresh lean agent with the previous report's file path over resuming the stale context **[verify: how subagent resume is exposed to hooks]**.
- **Retire when:** Claude Code natively compacts or warns before expensive cache rebuilds.

### M5 — Overhead hygiene (fixed overhead 8.5%, skill text 5.7%)

- `doctor` lists MCP servers, skills and plugins **never used in this repo** over a window, with their per-turn token cost, and proposes a project-level settings change to disable them. Applying it is one confirmation; nothing changes silently.
- Flags oversized skill bodies (authoring issue) for their owners.
- No hooks, no injection.
- **Retire when:** native deferral covers these.

### M6 — Team knowledge (optional, later; value = knowledge sharing, not tokens)

The surviving part of v3, explicitly **not** sold as a token saver. Enabled only if the team wants shared learnings. Changes required by the review are built in:

- **Capture** at session end must be idempotent and durable (fires on `/clear` and `/resume`; transcript may lag); run with a recursion guard (an environment marker our hooks check) and with `ANTHROPIC_API_KEY` unset so it uses the subscription; never `--bare`. Spends each developer's own allowance; off switch.
- **The pre-publish filter is the only real privacy gate:** anything published to a git branch stays in history even after retirement.
- **Storage:** git branch with bounded push retry (or one ref per candidate). The consolidation workflow must not live where candidate writers can edit it. On GitHub.com and GHES, `GITHUB_TOKEN`-created PRs don't run checks as v3 assumed, so consolidation uses an explicitly configured token/App and its loop behaviour must be tested. A self-hosted server is deferred; if built, its hooks use `command` handlers (not `http`) and send only filtered candidates, never raw hook input.
- **Freshness** checks dependencies, not just the referenced file's hash. Entries with nothing to check ("general") get an expiry date instead.
- **On public repositories, a memory branch is public.** The installer warns and defaults M6 off there.
- Injection, if any, is a short pointer index at `SessionStart`, byte-stable per context, per `agent_type` allowlist (skip Explore, Plan, forks), with a budget swept by the verifier (0 / ~300 / ~1,500 tokens).

---

## 7. Installation and lifecycle

- **Entry point without Node:** a standalone installer script (with an `npx` alias for those who have Node). It asks which modules to enable, informed by a first `doctor` run.
- **What it writes (committed):** `.claude/agents/*` (M1/M2/M3), hook entries merged into `.claude/settings.json` (marked so uninstall removes exactly its own), kit config, `.gitignore` entries for scratch and caches. Never overwrites other settings.
- **Organizations on a Team plan:** optionally publish as a plugin and force-enable via managed settings for zero per-developer steps.
- **Per developer:** `git pull` and trust the folder. M6 alone may add one one-time step (credentials), only if enabled.
- **Self-retirement:** on session start, a fast local check (Claude Code version and documented feature flags) disables any module whose retirement trigger is met, and `doctor` reports it.
- **Uninstall:** removes exactly what it added.

---

## 8. Verification

### 8.1 Field pilot (primary evidence)

Adapted from the reviewer's pilot protocol: `doctor` baseline on 2–3 machines for two weeks, then modules enabled one at a time, then `doctor` again. Ledger per session: cost (`modelUsage` / `total_cost_usd`, which include subagents), turns, subagent count and types, report sizes, rebuild events, blocks/denials fired and whether the next action succeeded. **No human time tracking as a primary outcome.** Field data reflects the real interactive workload, which `-p` does not reproduce (interactive sessions background subagents and fork).

### 8.2 A/B harness (controlled evidence)

- **Isolation:** each trial in a **fresh clone**, not a worktree (worktrees share refs, so later commits holding the fix are visible); clones are pruned to the pinned SHA. A0 runs on a checkout **without** the kit's project files, not just a clean config dir. Auto memory is isolated per trial.
- **Arms:** A0 stock; A0' identical replica (noise); one arm per module; full kit.
- **Workloads:** multi-subagent tasks (where levers 1, 3, 4 live), tasks with deliberate idle gaps (lever 2), on SHA-pinned public repos including at least one documentation-heavy repo; question tasks graded by deterministic F1; change tasks with hidden tests kept outside the clone.
- **Cost metric:** `total_cost_usd` and `modelUsage`; never `usage` alone (it excludes subagents).
- **Quality:** paired non-inferiority on pass rate and F1 with a pre-registered margin (bootstrap or exact paired test). The v3 "no majority flips" rule is dropped: it fails identical systems 13–42% of the time at 90–95% task reliability.
- **Savings bar:** for the full kit, the 95% CI lower bound of relative savings exceeds 10% and the A0/A0' difference. Each module must be non-inferior on cost and quality; modules that fail are disabled by default.
- **Honest limit:** ~20 tasks can't detect small quality losses (0 failures in 20 bounds risk only at 13.9%). A pass authorizes a larger run and the field pilot, not a public claim.
- **Cost (est.):** ~$100–300 per minimal run at Sonnet-class API prices (unverified); calibration pair ~$10–25; run on demand only.

---

## 9. Build order

| Phase | What | Exit criterion |
|---|---|---|
| 0 | M0 `doctor` | Runs on 2–3 team machines; team profile known |
| 1 | M1 lean agents + M2 report contract | Non-inferior in the harness; field pilot shows lower orchestration + subagent fixed cost |
| 2 | Verifier harness hardened (§8.2) | A0/A0' noise measured |
| 3 | M4 cache-idle guard | Net saving after compaction cost; blocks rarely fire twice |
| 4 | M5 overhead hygiene | Applied suggestions reduce first-turn context |
| 5 | M3 context packs (experimental) | Displacement above break-even for at least one agent type |
| 6 | M6 team knowledge (optional) | Team asks for it; privacy gate tested |

Stop at any phase where the team profile or the verifier says the next lever is small.

---

## 10. Decisions

**Project requirements:** open source and standalone; for a Claude Code team on different computers; zero maintenance; native first; coexist with any plugin; GitHub.com and GHES; Claude Max and Team subscriptions; pivot from living memory to these levers.

**Designer, flagged for review:** native-config kit over guidance or memory (§5.1); `doctor` first and modules gated by team profile; deny-with-reason over silent `updatedInput` rewrite for M1; one-block-maximum rule for M2 and M4; M4's single interactive prompt; M3 experimental; M6 optional and off on public repos; field pilot as primary evidence and harness as controlled evidence.

---

## 11. How v4 handles the review's confirmed findings

| Review finding | v4 response |
|---|---|
| Read dedup shipped natively (2.1.86) and removed (2.1.317); tool results can be cleared silently | No output-replacement module; non-goal |
| Re-reads ≤ 8.3% (re-baseline: ≤ 5.9%); untouched buckets 36.5% | Re-targeted to orchestration, cache rebuilds, fixed overhead, skills |
| One user can't represent a team | `doctor` first on 2–3 team machines; modules gated by team profile |
| `SessionStart` doesn't support `http` | No `http` hooks |
| `SubagentStart` has no task field | No task-specific injection; M3 uses agent definitions, M6 a per-type pointer index |
| `updatedToolOutput` shape/parallelism | Not used |
| Mid-session context replayed on resume | No mid-session injection; M6 injection byte-stable at start only |
| `SessionEnd` 1.5 s, fires on `/clear`/`/resume` | M6 capture idempotent, detached, durable |
| `claude -p` trust, API-key precedence, `--bare` | M6 recursion guard, key unset, no `--bare` |
| Team limits per member | Capture is M6-only and optional; cost stated |
| Git history keeps retired data (G02) | Pre-publish filter is the gate; M6 off on public repos |
| Push race (G01) | Bounded retry or per-candidate refs |
| Worktrees share refs (G03) | Fresh pruned clones per trial |
| Hash scope (G04) | Dependency-aware freshness; expiry for general entries |
| `GITHUB_TOKEN` PRs don't run checks; App auth may loop | Configured token/App; loop tested; workflow not editable by candidate writers |
| `usage` excludes subagents | `total_cost_usd` and `modelUsage` |
| "No majority flips" rule flawed | Paired non-inferiority with pre-registered margin |
| Native install has no Node | Standalone installer; `npx` optional |
| Plugin per-clone install; Team managed settings | Committed files by default; managed-settings plugin option for Team |
| Invalid YAML makes path rules unconditional | Generated rules and agents validated by the installer and `doctor` |
| Reviewer's IdP/signing architecture | Not adopted (no evidence of need) |
| Reviewer's "humans review every fact" end state | Not adopted (contradicts zero maintenance) |

---

## 12. Risks

| Risk | Mitigation |
|---|---|
| Savings smaller than the one-user estimate | `doctor` first; phases stop when levers are small |
| Lean agents lack a needed tool → retries | Escape hatch; one denial max; retries measured |
| Report cap hides needed detail → parent re-reads | Counted in the verifier; cap tuned |
| The M4 block annoys developers | Fires once per resume, second send passes, thresholds tuned by field data, kill switch |
| Native changes break a module or make it redundant | Self-retirement checks; version-pinned tests |
| Hook latency | Local, LLM-free checks; timeouts; fail silent |
| Conflicts with other plugins | Merge-only install; marked entries; `doctor` reports |
| Context packs cost more than they save | Off by default; break-even measured per agent type |

---

## 13. Open items

**For the maintainers:** whether an organization can enable a plugin through Team managed settings (name: Context Shaper; license: MIT).

**For the builder — verify before relying on:**
- `SubagentStop` input contains the final message, and blocking makes the subagent continue (M2). **Checked once live (2026-12-19):** blocks once, the subagent continues, the second stop is allowed; see the [verification](../../verification-2026-12-19-phase-1.md).
- `PreToolUse` on `Agent`: deny-with-reason behaviour, and whether `updatedInput` can change `subagent_type` (M1). **Deny-with-reason checked once live (2026-12-19):** Claude sees the reason and routes or retries; `updatedInput` was not tested; see the [verification](../../verification-2026-12-19-phase-1.md).
- Preloaded `skills:` land in a stable, cacheable prefix shared across siblings (M3).
- Whether `SubagentStart` fires for forks; how subagent resume is exposed to hooks (M4).
- Idle-gap detection from `UserPromptSubmit` input or the transcript (M4).
- Project-level settings to disable specific MCP servers and skills (M5).

**Designer's calls after the builder check (flagged for review):**
- **Retirement without network:** nothing is fetched at session start. Retirement is detected from evidence (`doctor` sees, e.g., general-purpose subagent startup shrink) plus a version/feature table shipped with the kit and refreshed only when the kit itself is upgraded (repo update or plugin update).
- **M1 agents are fixed templates, zero LLM** (read-only investigator, test runner, implementer, reviewer), with tool allowlists tuned by `doctor` data. Matching needs no classifier: on a general-purpose or untyped delegation without the escape marker, the hook denies once and lists the lean agents with one-line purposes; Claude picks.
- **Model:** lean agents inherit the parent's model by default. A cheaper model per agent is a separate verifier arm, so it doesn't confound the startup-token measurement.
- **Kill switch scope:** team-wide in the committed kit config; per developer via local settings (`settings.local.json`) or an environment variable, which always wins.
- **Sharing `doctor` profiles:** an anonymized file each developer chooses to hand over manually; no git or GitHub integration in Phase 0.
- **Plan granularity:** Phases 0–1 planned in detail; later phases as gated outlines, opened only when the previous gate passes.

**For the builder — free choices:** languages (no Node requirement for developers), file formats, `doctor` output design, default caps within the ranges above.

---

## 14. Questions for the reviewer

1. Is "configuration over persuasion, hooks only at decision points" the right core? Where would it fail in practice?
2. M1 denies general-purpose delegations when a lean agent fits. Acceptable friction, or should it stay advisory?
3. M2's report cap: what failure modes do you see in parent/child handoffs through files?
4. M4 blocks one prompt after a long idle. Is that justified by a ~6.8% lever, given that compaction itself costs a full read?
5. M3 relies on cache-prefix sharing between siblings. Is that sound given how Claude Code assembles subagent context?
6. Is `doctor` first, with modules gated by the team's own profile, a sufficient answer to "one user isn't a team"?
7. Field pilot as primary evidence, harness as controlled evidence: is that the right weighting?
8. Anything in GHES or Team-plan administration that blocks committed project agents/hooks or managed-settings plugins?
9. What would make a team uninstall this after a week?

---

## Appendix: sources

- Re-baseline: `docs/baseline-2026-12-18.md`
- External review kit (not included in this repository); verification: `docs/review-analysis-2026-12-18.md` (with URLs for every documentation claim used in §4)
- Claude Code docs: https://code.claude.com/docs/en/hooks.md · /sub-agents.md · /memory.md · /settings.md · /headless.md · /authentication.md · /prompt-caching.md · /context-window.md · /costs.md · /changelog.md · /github-actions.md · /github-enterprise-server.md · /discover-plugins.md · /plugins/org.md · /server-managed-settings.md · /setup.md · /agent-sdk/cost-tracking.md
- graphify: https://github.com/Graphify-Labs/graphify (issues #5640, #985, #4341, #3435)
- Research: arXiv 2602.20048 (CodeCompass), 2602.11988 and 2601.20404 (context files), 2410.14684 (RepoGraph)
