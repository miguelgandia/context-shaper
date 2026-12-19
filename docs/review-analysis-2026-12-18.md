# Independent analysis of the Living Memory review kit

Date: 2026-12-18
Design reviewed: `docs/superpowers/specs/2026-12-18-living-memory-design.md` (503 lines, SHA-256 `66d963c8…52bb07`, matches the hash the kit recorded)
Review judged: an external review kit (audit, pilot protocol, 36 acceptance tests, coverage CSV, script, recorded results), not included in this repository
Method: read everything in full, re-ran the kit's script in isolation, downloaded 32 official Claude Code doc pages plus the action manifest and grepped them, fetched the GitHub and Anthropic support pages the review leans on, and recomputed every number.

Verdict labels: CONFIRMED (I verified it), PLAUSIBLE (sound, not verified), WRONG, UNVERIFIABLE.

---

## 1. Executive verdict

The review is sound. Of the 42 findings in the table below, 35 are confirmed against primary sources, 5 are plausible, 1 is part confirmed and part plausible, 1 is unverifiable, and none is factually wrong. Its weaknesses are framing and scope, not accuracy: three findings are overstated, and its recommended end state (human-reviewed facts through PRs) quietly drops the project's "writes itself, zero maintenance" requirement.

The design's concept survives as a hypothesis. Draft v3 does not survive as a build plan:

- **One blocker.** §8.7 same-context dedup is the first item in the build order, and Anthropic shipped that exact feature in 2.1.86 and removed it in 2.1.317.
- **Mode B consolidation cannot work as written.** The PR-plus-auto-merge flow stalls on GitHub.com, never runs its checks on GHES 3.23, or loops, depending on which token is used.
- **The core bet is not supported by the design's own table.** Re-reads are at most 8.3% of measured volume; orchestration, fixed overhead and skill text, which the design does not touch, are 36.5%.
- **The verifier has three defects** that would invalidate its numbers: shared git objects across worktrees, a `usage` field that excludes subagents, and a pass rule that fails identical systems.

What must change: remove output replacement from v1, re-baseline §3 on a current client, gate and shrink injection, harden capture, rework mode B's CI flow, fix the verifier, and prove that a correct fact helps before building any sync backend.

---

## 2. Reviewer findings

"Reviewer's severity" is inferred from the audit's decision text and the acceptance-test priority, since the audit assigns no explicit severities.

| # | Finding | Reviewer's severity | Verdict | Evidence | Impact on design |
|---|---|---|---|---|---|
| 1 | Read dedup was added natively in 2.1.86 and the stub removed in 2.1.317 | Hold (P0, H04/H05) | CONFIRMED | Changelog 2.1.86: "Read tool now uses compact line-number format and deduplicates unchanged re-reads". 2.1.317: "Removed the Read tool's 'file unchanged since your last Read' stub: reading an unchanged file again returns its content". 2.1.260 also fixed stale-stub bugs after `/rewind` | **Blocker** for §8.7(1) as first build item |
| 2 | An unchanged hash does not prove the model still sees the earlier content | Hold | CONFIRMED | `costs.md` says Claude Code rewrites the conversation "by clearing old tool results from context", with no hook event for it. `tools-reference.md`: a whole-file read over the token limit returns a `PARTIAL view`, so "full read" by input is not full by output | **Blocker** (same item). `PostCompact` reset is not enough |
| 3 | Historical transcripts may already contain stubs, so the 225M figure may be overstated | Should-check | PLAUSIBLE | Follows from #1 if any sampled sessions ran 2.1.86–2.1.316. Sample versions are not stated in the design | Must-change: re-run the profiler on actual tool-result content |
| 4 | 225M is 2.01% of volume; with ≤709M it is 8.34%; orchestration (1,689M) exceeds retained file content (1,540M) | High | CONFIRMED | Recomputed from design §3. Untouched buckets (orchestration + fixed + skills) total 4,089M = 36.5% | Must-change: the §3 "Implication" does not follow from the table |
| 5 | One heavy user cannot represent a team | High | CONFIRMED | Design §3 "Limits" says the same | Should-change: second profile before committing |
| 6 | `SessionStart` supports only `command` and `mcp_tool`; HTTP unsupported; MCP unavailable at launch | P1 (H01) | CONFIRMED | `hooks.md` SessionStart: "Only `type: "command"` and `type: "mcp_tool"` hooks are supported"; mcp_tool hooks are skipped at launch | Must-change for mode C ("native `http` hooks where enough") |
| 7 | `SubagentStart` input has `agent_id` and `agent_type`, no task field | P0 (H02) | CONFIRMED | `hooks.md` SubagentStart input. Resolves the design's "*input contents unconfirmed*" negatively | Must-change: task-relevant digests at subagent start are not possible this way |
| 8 | `SubagentStart` fires on resume and on each in-process teammate message; `web-fetch` runs managed hooks only | P0 | CONFIRMED | Same section | Should-change: injection accounting |
| 9 | "Resumes can add more" injected text | Medium | PLAUSIBLE, overstated | Docs: on a repeat run Claude Code injects "only when the subagent's context doesn't already hold the copy". It re-injects only after auto-compaction, or (my inference) when the text changed | Should-change: keep injected text byte-stable per context |
| 10 | `updatedToolOutput` must match the tool's output shape; hooks run in parallel; no reliable check for another writer | P0 (H06) | CONFIRMED | `hooks.md`: "The value must match the tool's output shape"; "its matching hooks run in parallel"; a note is dropped if "another hook's rewrite replaces it" | Confirms §8.8 fallback: "if it can't be detected, replacement stays off" |
| 11 | Mid-session hook context is saved and replayed on resume, so stale notes survive | P0 (F03) | CONFIRMED | `hooks.md`: "Claude Code replays the saved text rather than re-running the hook" | Should-change: revocation cannot reach past context |
| 12 | `SessionEnd`: 1.5 s default, fires on `/clear` and `/resume`, transcript may lag | P1 (H08) | CONFIRMED | `hooks.md` SessionEnd and `transcript_path` field description | Must-change: capture must be idempotent and durable |
| 13 | Full caps applied once add 3,440,500 tokens, 28,912 per session tree, 93% from subagents | High | CONFIRMED arithmetic, misleading framing | Recomputed exactly. It is 0.03% of the 11.2B sample; see §5 for the number that matters | Must-change, for a different reason than stated |
| 14 | Break-even: 1,500 tokens to avert a 4,000-token read needs 37.5% displacement; 200 tokens needs 5% | Medium | CONFIRMED (under stated equal-retention assumption) | Recomputed | Must-change: budgets need a displacement target |
| 15 | Local `claude -p` distillation "violates the stated guarantee" | Hold | PLAUSIBLE, overstated | Literally true against "never leave the developer's machine". Practically the same content already went to the same provider in the original session | Should-change: reword the guarantee |
| 16 | `claude -p` runs repo hooks and MCP without a trust dialog, risking recursive capture | P0 (H08) | CONFIRMED | `headless.md` and `hooks.md` workspace trust: a `-p` session "treats the folder as trusted" | Must-change |
| 17 | `ANTHROPIC_API_KEY` in the environment overrides the subscription in `-p` | P0 (A04) | CONFIRMED | `authentication.md`: "In non-interactive mode (`-p`), the key is always used when present" | Must-change: breaks the "subscription, not API billing" constraint silently |
| 18 | `--bare` skips hooks and the subscription login; budget flag can overshoot | Medium | CONFIRMED | `headless.md`: bare mode "doesn't use your subscription login"; `cli-reference.md`: "Spend can pass the cap" | Must-change: `--bare` is not available as the recursion fix |
| 19 | Team limits are per member (1.25× and 6.25× Pro per session); do not pool tokens | Medium | CONFIRMED | Support article 9266767: "Usage limits on Team plans are per-member" | Should-change: capture spends each developer's own allowance |
| 20 | An HTTP hook can transmit session IDs, paths, prompts, results | P0 (A05) | CONFIRMED | `hooks.md`: "Claude Code sends the hook's JSON input as the POST request body" | Must-change for mode C |
| 21 | Auto memory is shared across worktrees; `autoMemoryDirectory` must be absolute or `~/` | Medium | CONFIRMED | `memory.md`. Resolves the design's "*team-sharing via in-repo path unconfirmed*" negatively | Must-change for verifier isolation |
| 22 | Invalid YAML makes a path-scoped rule unconditional | P0 (F04) | CONFIRMED | `memory.md`: "loads the rule as if it had no `paths`" | Should-change: validate generated rules |
| 23 | Cache TTL is 1 h for the main conversation, 5 min for subagents on subscription; 1M models compact near 400K; 2.1.345 returns up to five file paths after compaction | Low | CONFIRMED | `prompt-caching.md`, `model-config.md`, `context-window.md` | Should-change: budget assumptions |
| 24 | G01: second push of a unique file is rejected; "the Git branch fails a local test" | P0 | CONFIRMED reproduction, overstated conclusion | See §3 | Should-change: retry loop or per-candidate refs |
| 25 | G02: a retired candidate stays readable in remote history | P0 | CONFIRMED | See §3 | Must-change: pre-publish filter is the only real gate |
| 26 | G03: worktrees share refs, so one trial can read another's commits | P0 | CONFIRMED | See §3 | Must-change in §9.2 |
| 27 | G04: a file hash can match while a dependency changed | P0 | CONFIRMED logic, trivial demonstration | See §3 | Must-change in §8.10 |
| 28 | Push workflows are evaluated at the pushed ref, so the orphan branch must carry the workflow, which candidate writers can then edit | High | PLAUSIBLE | Standard GitHub behavior; the events page says push runs "workflows that are not merged into the default branch" but does not state the rule outright | Must-change: decide where the workflow lives |
| 29 | On GitHub.com, PRs created with `GITHUB_TOKEN` get approval-required runs; GHES 3.23 differs | High (O03) | CONFIRMED | GitHub.com docs: "creates workflow runs in an approval-required state". GHES 3.23 page has no such passage; events "will not create a new workflow run" | **Must-change**: §8.6 auto-merge stalls or runs no checks |
| 30 | The action defaults to GitHub App authentication, which can retrigger workflows | High | CONFIRMED (default auth), PLAUSIBLE (retrigger) | `github-actions.md`: `id-token: write` is "required for the Claude Code GitHub Action's default GitHub App authentication" | Must-change: §6 "without loops" assumes `GITHUB_TOKEN` |
| 31 | The action accepts `anthropic_api_key` or `claude_code_oauth_token`; installs Bun; GHES needs manual workflow setup | Medium (O04) | CONFIRMED | `action.yml` inputs and "Install Bun" step; `github-enterprise-server.md` table | Resolves a §12 open item |
| 32 | `usage` covers only the main loop; `modelUsage` and `total_cost_usd` include subagents; resume totals are cumulative | P0 (V01) | CONFIRMED | `agent-sdk/cost-tracking.md`: `usage` "undercounts as soon as nesting occurs" | Must-change in §9.2 |
| 33 | "No majority flips" fails identical systems 99.68% of the time (20 tasks, p = 0.5) | P1 | CONFIRMED, worst case | Recomputed. At p = 0.9 it is 42%; at p = 0.95, 13% | Must-change in §9.3 |
| 34 | Zero failures in 20 trials bounds risk at 13.9%; in 50, 5.8% | Low | CONFIRMED | Recomputed | Supports the design's own "honest limit" |
| 35 | Plugins: project scope needs a per-clone install except for a local directory marketplace; Team can force-enable via managed settings | Medium | CONFIRMED | `discover-plugins.md`, `plugins/org.md`, `server-managed-settings.md` | Design decision stands; note the two exceptions |
| 36 | Native install needs no Node, so `npx` cannot be the only entry point | P1 | CONFIRMED | `setup.md`: native install recommended; npm path "requires Node.js 18 or later" | Should-change in §8.9 |
| 37 | Graphify issue #5640 used Oh My Pi and three JavaScript tasks | Low | CONFIRMED | Issue page: "Oh My Pi (OMP) 19.3.0", 3 tasks × 2 repetitions × 4 arms | Should-change: design §2.3 presents it without that caveat |
| 38 | Two AGENTS.md studies report different effects | Low | CONFIRMED | arXiv 2602.11988: context files raise cost over 20% without improving success. arXiv 2601.20404: lower runtime and output tokens | Should-cite: direct evidence on the push-context bet |
| 39 | Explore, Plan and web-fetch skip project instructions; agent memory adds Read/Write/Edit outside its directory | Low | CONFIRMED | `sub-agents.md` | Should-change: injection per agent type |
| 40 | Documentation coverage: 230 indexed pages | Low | CONFIRMED | All 230 URLs in the live `llms.txt` appear in the CSV, none missing. Their line counts are 14–27% lower than my downloads, cause unknown | Ignore |
| 41 | Storage should be deferred; if one backend, C with signed snapshots, IdP identity and leases | Recommendation | PLAUSIBLE (defer), unsupported (the security architecture) | No evidence the team needs tenant isolation or signing | Adopt the sequencing, not the architecture |
| 42 | Private transcript figures, the httpx test, the team's GHES appliance | n/a | UNVERIFIABLE | Reviewer says the same | n/a |

---

## 3. Counterexample reproduction

**Safety check before running.** `verify_assumptions.py` (91 lines) imports only the standard library, works inside `tempfile.TemporaryDirectory()`, sets `GIT_ALLOW_PROTOCOL=file`, `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_TERMINAL_PROMPT=0`, and makes no network call. I copied the kit to `<local temp dir>` and ran `python3 -I` from a different, empty directory.

**Result.** Exit code 0. Output is identical to `verified-results.json` in every field except the git version string.

| | Recorded | Actual |
|---|---|---|
| Python | 3.12.16 | 3.14.6 |
| Git | 2.56.1 | 2.52.0 |
| Four git booleans | all true | all true |
| Dependency check | hash unchanged, values [1, 3] | same |
| 17 arithmetic values | as recorded | all identical |

**Does each counterexample break the design as written?**

- **G01, push race. Real gap, weak break.** Design §8.2: "the developer pushes its candidate as a uniquely named file (date + short session id), so there are no conflicts." Unique names prevent merge conflicts; they do not prevent non-fast-forward rejection. The script's own next step shows a fetch and rebase preserves both files, so the fix is a bounded retry loop, or one ref per candidate. The audit's headline "The Git branch fails a local test" overstates this.
- **G02, history. Real.** Design §8.4 filters secrets before publish and §8.6 checks "no secrets" after. Anything the local filter misses is already disclosed to everyone with read access, and `retire()` does not remove it. This hits the anti-goal "leaks secrets".
- **G03, shared refs. Real, breaks §9.2.** The design specifies "one worktree per session" with change tasks "taken from real commits after the pinned SHA" and guards only against "gold answers visible in the working directory". If the clone holds those later commits, an agent can read the actual fix with `git show`. Not a strawman.
- **G04, hash scope. Valid logic, tautological test.** The script only shows that SHA-256 of an unmodified file does not change. The point still lands on §8.5 ("injected only if the files it refers to exist locally with a compatible hash, or if it is general") and §8.10 ("Nothing is injected without passing its freshness check"). Those two sentences contradict each other: a "general" entry has nothing to check.

---

## 4. Documentation spot-checks

All pages fetched 2026-12-18. The top changelog entry is 2.1.352, dated 2026-12-17, so the design's target version is current.

| Topic | URL | Result |
|---|---|---|
| 35 hook events; five handler types | https://code.claude.com/docs/en/hooks.md | Design correct |
| SessionStart handler types | same | Reviewer correct; design omitted it |
| SubagentStart input and re-injection rule | same | Reviewer correct on input; re-injection is natively suppressed when the copy is still in context |
| `updatedToolOutput` shape and parallel hooks | same | Reviewer correct |
| `additionalContext` replay on resume | same | Reviewer correct |
| SessionEnd budget, reasons; PreCompact 10,000 chars | same | Both correct |
| HTTP hook body | same | Reviewer correct |
| `-p` and workspace trust | same, and https://code.claude.com/docs/en/headless.md | Reviewer correct |
| Read dedup history | https://code.claude.com/docs/en/changelog.md | Reviewer correct; design unaware |
| Clearing old tool results | https://code.claude.com/docs/en/costs.md | Supports reviewer |
| Compaction survivors | https://code.claude.com/docs/en/context-window.md | Reviewer correct. Also: SessionStart hooks matching `compact` re-run and re-add their output |
| Rules, auto memory, AGENTS.md | https://code.claude.com/docs/en/memory.md | Reviewer correct on all five points |
| Subagent startup context, forks | https://code.claude.com/docs/en/sub-agents.md | Both correct. Fork mode is on by default from 2.1.302 |
| Cache lifetimes | https://code.claude.com/docs/en/prompt-caching.md | Reviewer correct |
| Auth precedence | https://code.claude.com/docs/en/authentication.md | Reviewer correct |
| CLI flags | https://code.claude.com/docs/en/cli-reference.md | Design correct that the flags exist |
| Action credentials | https://code.claude.com/docs/en/github-actions.md and https://github.com/anthropics/claude-code-action/blob/main/action.yml | Reviewer correct. Docs add: "an OAuth token is tied to the subscription of the person who ran `claude setup-token`" |
| GHES | https://code.claude.com/docs/en/github-enterprise-server.md | Reviewer correct. The design does not cite this page |
| Cost fields | https://code.claude.com/docs/en/agent-sdk/cost-tracking.md | Reviewer correct |
| Plugins | https://code.claude.com/docs/en/discover-plugins.md, https://code.claude.com/docs/en/plugins/org.md | Design's per-clone claim correct; reviewer's two exceptions correct |
| Managed settings on Team | https://code.claude.com/docs/en/server-managed-settings.md | Reviewer correct |
| Native install | https://code.claude.com/docs/en/setup.md | Reviewer correct |
| `GITHUB_TOKEN` events | https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow | Reviewer correct |
| Same, GHES 3.23 | https://docs.github.com/en/enterprise-server@3.23/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow | Reviewer correct that it differs |
| Team limits | https://support.claude.com/en/articles/9266767-what-is-the-team-plan | Reviewer correct |
| Graphify #5640 | https://github.com/Graphify-Labs/graphify/issues/5640 | Reviewer correct |
| AGENTS.md studies | https://arxiv.org/abs/2602.11988, https://arxiv.org/abs/2601.20404 | Reviewer correct |

The design's §6 capability table is accurate in what it states. Its errors are omissions.

---

## 5. Arithmetic

Every number in the audit and in `verified-results.json` recomputes exactly. Two need context.

**The 3.44M injection figure is right and beside the point.** It is 0.03% of the sample. The cost that matters is turn-weighted: an injected token is re-read on every later turn of its context. To a first approximation that share equals injection size divided by average context size. Using the design's own split (subagents 32% of 11.2B across 2,135 contexts, main 68% across 119) and assumed average contexts:

| Assumed average context (subagent / main) | Turn-weighted injection | Share of volume | Versus the 225M dedup target |
|---|---|---|---|
| 30K / 100K | 332M | 3.0% | 1.47× |
| 50K / 150K | 209M | 1.9% | 0.93× |
| 80K / 250K | 128M | 1.1% | 0.57× |

The context sizes are my assumptions, not measurements. The conclusion holds across the range: at full budget, injection costs roughly as much as same-context dedup was expected to save, and must recover a real fraction of the ≤709M cross-context bucket just to break even. This is a stronger form of the reviewer's point than the one they made.

**The 99.68% flip figure is a worst case.** It assumes every task is a coin flip. The rule still fails under realistic reliability:

| Per-run pass probability | Chance identical systems show a flip, 20 tasks | 50 tasks |
|---|---|---|
| 0.5 | 99.7% | 100% |
| 0.8 | 85.9% | 99.3% |
| 0.9 | 42.4% | 74.8% |
| 0.95 | 13.5% | 30.3% |
| 0.99 | 0.6% | 1.5% |

---

## 6. What the reviewer overstated or missed

**Overstated**

1. **"The Git branch fails a local test."** A missing retry loop is not a failed storage mode. The strong mode B objections are #28–30, which the audit buries below the weaker one.
2. **"Local distillation violates the stated guarantee."** The real defects are narrower and already listed: API-key precedence, hook recursion, and a distiller with tools.
3. **The recommended end state.** "Reviewed decision record with a named reviewer" is manual maintenance. It contradicts design §1 ("writes itself") and the anti-goal "needs manual maintenance". The staging is right; the destination is a different product.
4. **Enterprise architecture.** Signed monotonic snapshots, IdP-derived subjects, leases and revocation markers are specified with no evidence the team needs them. Some framing about the team's technology stack has no basis in the design.
5. **The 200-token and 600-token caps** are as unmeasured as the design's 2K and 1.5K. The audit says so; treat them as sweep points.

**Missed**

1. **Fork mode is on by default** (interactive from 2.1.232, everywhere from 2.1.302). A fork inherits the full conversation and shares the parent's prompt cache. The platform is already attacking the subagent cold-start cost that the design calls its largest waste, and the design's §6 table does not mention forks. Whether `SubagentStart` fires for forks, and whether injection then duplicates the inherited session-start memory, is not documented. I did not test it.
2. **Turn-weighted injection cost** (§5 above).
3. **Capture latency is session length, not sync time.** `SessionEnd` is the only capture trigger. The design's own p90 session is 785 turns. A session that runs for days publishes nothing until it ends, so "seconds to minutes" does not describe when a learning reaches the team.
4. **The `PreCompact` step is redundant.** `SessionStart` hooks matching `compact` re-run after compaction and their output is added back. Doing both duplicates memory.
5. **`--bare` "will become the default for `-p` in a future release"** (`headless.md`). The verifier and capture both depend on `-p` loading project hooks. Without explicit flags, a future client silently measures a no-op treatment.
6. **A0 contamination.** Project hooks in a committed `.claude/settings.json` run in `-p` regardless of config directory. A "clean config dir" does not make a clean baseline; A0 needs a checkout without the hooks.
7. **`-p` is not the measured workload.** In `-p` Claude can wait for subagents; interactive sessions background them and fork. The §3 data came from heavy interactive use.
8. **Public repositories.** The design aims mode B at "open-source adopters". There the `living-memory` branch is world-readable, so distilled learnings from maintainers' sessions are published.
9. **The risk table's "no external content ingested" is false.** Transcripts contain web pages, issue text and MCP output. The reviewer tests for this (A06) but does not flag the design's sentence.
10. **Gitignored rules do not exist in new worktrees.** Claude Code worktrees check out tracked files only and branch from the default branch, so area memory is absent in worktree-isolated subagents.
11. **Hook runtime.** The reviewer flags `npx` for the installer. The hooks themselves, including one on every Read, need a JSON-capable runtime that every machine has, on Windows too. The design names none.

---

## 7. Recommended design changes, ranked

1. **Remove tool-output replacement from v1; measure it in shadow mode only.** Evidence: findings 1, 2, 10. Re-run the profiler on tool-result content so native stubs and partial views are not counted as re-reads (finding 3).
2. **Re-baseline §3 before committing to the core bet.** Use a client at or above 2.1.317 with fork mode on, and at least one more user. Rewrite the "Implication" paragraph to match the table (finding 4).
3. **Gate and shrink injection.** No task field exists at `SubagentStart` (finding 7), so use an allowlist by `agent_type`, skip Explore, Plan and forks, and inject a short pointer index. Make budget a verifier sweep (0, ~300, 1,500 tokens). Keep text byte-stable per context (finding 9). Drop the `PreCompact` step.
4. **Harden capture.** Run the distiller with no tools, hooks disabled through `--settings '{"disableAllHooks": true}'` (not `--bare`, finding 18), and `ANTHROPIC_API_KEY` scrubbed (finding 17). Make it idempotent across `/clear` and `/resume`, with a durable queue for missed exits (finding 12). Add a mid-session trigger. Reword the privacy guarantee and correct the risk table.
5. **Rework mode B consolidation.** Run the checks inside the consolidation job and push directly with `GITHUB_TOKEN` under a `concurrency` group, with no PR on the success path (findings 29, 30). Pass `github_token` explicitly. Decide where the workflow lives (finding 28). Add publish retry or per-candidate refs (finding 24). State that CI needs an API key or one named person's OAuth token (finding 31), which the "no API billing" constraint currently rules out.
6. **Drop native `http` hooks from mode C.** They are unsupported at `SessionStart`, post the raw hook input, and take tokens only from environment variables (findings 6, 20). Use one local command hook with the cache.
7. **Fix the verifier.** Fresh clones with no later refs (finding 26); `modelUsage` for tokens (finding 32); isolated auto memory per trial (finding 21); a hook-fired sentinel per run; pinned `-p` flags; the same warm-up for A0; a tuned-native arm and an oracle-fact arm; replace the majority-flip rule with paired bounds (finding 33).
8. **Strengthen freshness.** Give entries a dependency set and an expiry; "general" entries need a time limit and re-verification (finding 27). Validate generated rule YAML (finding 22).
9. **Installer and runtime.** Do not depend on `npx` (finding 36). Name the hook runtime and set latency budgets; the reviewer's p95 targets are a reasonable start.
10. **Resequence.** Profiler and verifier, then the oracle-fact test, then gated injection from reviewed in-repo files, then capture, then one sync backend. This keeps the project's stated end state and adopts the reviewer's kill points.

**Keep as designed:** hook push over pull; project hooks over a plugin (plugin SessionEnd timeouts do not raise the budget, and late-loading plugins can miss session start); verifier first; `personal` by default; per-component toggles.

---

## 8. Pilot protocol and acceptance tests

**Pilot-Protocol.md: adapt.**

- Adopt the five decision paths. They are concrete kill criteria the design lacks.
- Adopt the usage, retrieval and state fields of the trial ledger, and the delegation contract as the definition of the "tuned native" arm.
- Reject human time tracking (active author and reviewer minutes, blocked minutes) as a primary outcome. It is manual, the protocol concedes it is often unmeasurable, and a small team has no statistical power. Keep it optional.
- Reject running the field trial before the scripted verifier. The task-routing table is generic advice and assumes a stack the design never states.

**acceptance-tests.csv: adopt most, with edits.**

- 26 of 36 are P0, which is priority inflation. Many rows bundle several assertions with no threshold and are not automatable as written.
- Adopt G01–G04 as fixtures. Reframe G01 as "publish converges under N concurrent writers" and G04 as a dependency-staleness policy test.
- Adopt H01, H02, H03, H05, H07, H08, H09, F01–F04, O01, O02, V01–V04. They probe exactly the behaviors the docs leave open.
- Adopt A04, A05, A06 (billing identity, canaries, injected instructions) for any capture work.
- Adapt H04 and H06: they encode the policy "never replace output". If a dedup arm exists in the verifier, test that it is off by default and exact.
- Defer A01–A03, A07, A08 and O05's signed stop to a mode C with real identity requirements. Adopt O03 and O04 when mode B targets GHES.
- Adapt V05 to the team's actual stack. Defer V06.
