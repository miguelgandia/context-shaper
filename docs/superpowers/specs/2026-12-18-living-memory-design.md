> **Superseded** by `2026-12-18-context-efficiency-design.md` (v4). Kept for history; see that document's §0 and §11 for why.

# Living Memory for Claude Code Teams — Design and Review Packet

| | |
|---|---|
| Status | Draft v3, for external review. Nothing has been built. |
| Date | 2026-12-18 |
| Working name | `living-memory` (placeholder; final name and license are open) |
| Audience | Reviewers. This document is self-contained: no prior context is needed. |

---

## 0. How to read this document

- §1–3: the problem and the evidence behind it.
- §4–6: what the project must and must not be.
- §7: the approaches considered and the ones chosen.
- §8: the full design.
- §9: the public verifier (how we prove it works).
- §10–12: decisions, risks, and what is left open.
- §13: **specific questions for the reviewer.**
- Appendix: sources.

Numbers marked **(est.)** are estimates, not measurements. Everything else comes from a cited source or a measurement described here.

---

## 1. Problem and intent

A team of developers, all using Claude Code, on different computers, working on one large project, keeps paying for Claude to rediscover the same things: the same specs, configs and briefs are read from scratch in every session and, above all, in every subagent. What a developer or an agent figures out (where something lives, what was decided and why, what failed and why) is lost when the session ends and never reaches the rest of the team.

The project is a **living memory** that:

1. writes itself from real work;
2. reaches every session and every subagent on its own, without relying on Claude choosing to look it up;
3. **replaces** re-reads instead of adding to them;
4. keeps team-shared and personal memory **in one place**;
5. travels between computers in seconds to minutes, not days;
6. stays fresh on its own when the code changes;
7. coexists with any other plugin, hook, MCP server or configuration a developer has;
8. proves with a public, reproducible benchmark that it saves tokens without lowering quality.

It is open source and standalone.

**Origin requirement:** people forget manual steps; no team will remember to run maintenance commands. **One installation; after that, zero maintenance.** The only per-developer step allowed is a single one-time step (their token), guided by the system itself.

---

## 2. Prior art: why graphify does not solve this

[graphify](https://github.com/Graphify-Labs/graphify) (formerly `safishamsi/graphify`; ~162K stars, Apache-2.0, v0.9.131 at time of writing) is the best-known public attempt. It builds a knowledge graph of a repository (tree-sitter AST for code, LLM extraction for docs/PDFs/images) and installs Claude Code hooks nudging the agent to query the graph instead of reading files. It advertises "71.5x fewer tokens."

### 2.1 What the source code shows

We cloned the repository and read it.

- `graphify/benchmark.py` computes `reduction = (estimated tokens of the entire corpus) / (tokens of the graph query output)`. The query output is capped by `token_budget=2000`, so the ratio grows mechanically with corpus size. Questions with no matching nodes are dropped (`if qt > 0`). **Answer correctness is never measured.**
- The 71.5x figure (`worked/karpathy-repos/review.md`) comes from one 52-file corpus (3 small repos + 5 PDFs + 4 images), 5 generic questions ("how are errors handled"), against a baseline of "read every file," which no coding agent does. On code alone the same benchmark gave **8.8x**.
- The project's own `BENCHMARKS.md` does not mention 71x. Its code suite has **n = 6 questions**, uses **~140K tokens per query**, and reports key-fact coverage rising from 70.8% (grep/read baseline) to 82.0%.
- Overheads it adds: a ~52 KB skill file (~13K tokens) when invoked, ~1.7 KB appended to `CLAUDE.md` (loaded every session), and a `PreToolUse` hook on every Bash/Grep/Read/Glob call.

### 2.2 Our own test (httpx, ~8.8K lines of Python)

Installed graphify 0.9.131 in an isolated virtualenv; AST-only mode (no LLM).

| Test | Result |
|---|---|
| Graph build | 2.9 s, 0 LLM tokens, 2,338 nodes / 4,719 edges ✅ |
| Its own benchmark | "47.9x" |
| Broad query: "how are errors handled" | ~3.5K tokens of symbol names and locations, no code; roughly half noise (`test_get`, `os`, `typing`, CHANGELOG headings). **Missed `map_httpcore_exceptions`, the function that actually maps errors.** ❌ |
| `callers` for 4 specific functions | 4/4 identical to grep, plus the enclosing function ✅ |
| `callers Client.send` | 2 clean results vs 13 noisy grep lines ✅, but **missed 8 calls in tests** made through local variables (no type inference; it relies on an optional ripgrep cross-check) ⚠️ |

Takeaway: broad queries return a map, not an answer, so the agent still has to read the code. Precise lookups work but save little over grep.

### 2.3 Independent evidence (graphify issue tracker and third parties)

- **Issue #5640:** controlled test, 24 builds, ~5,700-file JS repo. With the official strict hook, **+37.5% total tokens** (95% bootstrap CI +357K to +3.82M), same hidden-test pass rate. In the tool-only arm, agents made **0 voluntary graph queries**.
- **Issue #985:** A/B on a large .NET monorepo: ~1.6–1.9x more cost and weaker answers. Separate reproducible test on a ~136K-line public repo: 0 graph calls in 10 unprompted runs; **+101% tokens** at equal accuracy when prompted to use the graph.
- **Issue #4341:** on 177 SWE-bench Lite issues, graph query put the right file in its top 5 **38%** of the time vs **64% for plain BM25**.
- **Issue #3435:** the hook's nudges had no per-session cap; one user measured ~8,348 injections (~651K tokens). Since fixed.
- Dozens of open bugs about fabricated or dropped edges and stale graphs after incremental updates.
- A graphify contributor's 360-trial study ([srijansriv.com/graphify-benchmark](https://srijansriv.com/graphify-benchmark)): plain grep already scored F1 0.96–0.995; graph tools were used in 1/36 trials.

### 2.4 Research context

- **RepoGraph** ([arXiv 2410.14684](https://arxiv.org/abs/2410.14684)): repository graphs give modest gains on SWE-bench Lite (~+2 points).
- **CodeCompass** ([arXiv 2602.20048](https://arxiv.org/abs/2602.20048)): graph navigation helps on hidden-dependency tasks (99.4% vs 76–78%), but **58% of trials with the graph available never called it.**

### 2.5 Lessons that shape this design

1. **Optional tools get ignored.** Memory must be pushed to the agent, not wait to be pulled.
2. **Adding instead of replacing raises cost.** Memory only helps if it removes reads.
3. **A symbol map is not memory.** The value is what has already been *learned*.
4. **Stale memory does harm.** Freshness must be automatic.
5. **Without an honest verifier, numbers are marketing.**

---

## 3. Where the tokens actually go (measured)

We analyzed one heavy Claude Code user's real transcripts: **119 main sessions and 2,135 subagent transcripts, ~11.2B tokens** across many projects. Local, read-only analysis; nothing left the machine. Project names are omitted here for privacy.

**Method notes:** usage deduplicated by `message.id` (one API response spans several JSONL lines). Characters-per-token calibrated from the data at **2.2** (context growth between consecutive turns; IQR 2.1–2.4); the usual 4-chars rule would understate by ~1.8x. "Turn-weighted" cost = size of an item × number of later turns it stays in context (approximates cache-read volume, not billed cost).

**Overall**
- Cache reads are 97% of token volume. Cost-weighted (cache read 0.1, cache write 1.25–2, output 5): cache read 57%, cache write 29%, output 14%.
- **Subagents: 32% of tokens, ~41% of cost.**
- Per session: median 41 turns, 4.6M tokens; p90 785 turns, 337M.
- **Fixed overhead:** first-turn context median ~36K tokens. Tool schemas (~37K chars) and the skill listing (~30K chars) are 39% of visible startup content. Re-sent every turn: ~1.3B tokens (12%).
- **Before the first edit:** median 29 tool calls and 1.5M tokens.
- **Compaction:** 24 sessions compacted 104 times; re-reading after compaction is negligible (~0.2M tokens).

**Top waste patterns (turn-weighted)**

| # | Pattern | Approx. share |
|---|---|---|
| 1 | Raw file content kept in context for hundreds of turns, mostly files already read in another context (≤709M) or re-read in the same context with no edit in between (225M, 2,356 reads) | ~1.54B (14%) |
| 2 | Orchestration text staying in the parent: subagent reports (805M), briefs written to files (654M), Agent prompts (230M) | ~1.7B (15%) |
| 3 | Fixed overhead in every context; each subagent also writes it fresh to cache | ~1.3B (12%) |
| 4 | Skill text re-injected (bodies, post-compaction re-adds, listings) | ~1.1B (10%) |
| 5 | Sibling subagents re-reading the same files | 7,723 reads |

**Re-discovery examples (anonymized):** a project config file read in 86 separate contexts across 71 sessions; specs read 30–40 times by subagents in their first 10 calls; one 34K-token research document read 36 times in a single session.

**Limits:** one user with heavy subagent and loop usage; approximations may be off by up to ~1.7x for prose; images not counted. **This informs the design; the public verifier must confirm it.**

**Implication:** the dominant waste is not code search (graphify's target). It is **re-reading the same documents, especially across subagents**, plus orchestration and fixed overhead.

---

## 4. Goals, non-goals, anti-goals

**Goals**
- Measurably lower total session cost for the team without lowering correctness.
- What one developer or agent learns reaches others fast: seconds with a self-hosted server, minutes with a git branch.
- Shared and personal memory in one place.
- A single installation that chooses where memory lives and builds what is needed.
- Built on native Claude Code features.

**Non-goals**
- Supporting other agents (Cursor, Codex, etc.). The whole team uses Claude Code.
- A code graph, semantic index or vector search.
- Depending on a third-party SaaS. The server, if used, is self-hosted.
- Supporting GitLab or Bitbucket.

**Anti-goals (failure even if it "works")**
- Total cost goes up, or quality goes down, in the verifier.
- It becomes noise: repeated nudges the team or Claude learn to ignore.
- Stale or wrong memory leads Claude into mistakes.
- It needs manual maintenance or repeated per-developer steps.
- It breaks or interferes with other plugins, hooks or settings.
- It leaks secrets, personal data or transcripts off the developer's machine.
- One developer's personal memory is visible to another.
- It publishes savings figures that don't come from the verifier.

---

## 5. Constraints

- Claude Code only, modern version (checked against 2.1.352).
- Native features first; custom code only where native falls short.
- Hooks configured in the repository's committed `.claude/settings.json`, not in a plugin: project hooks reach every developer via `git pull`, whereas a plugin requires each collaborator to install it once per clone. A plugin may be offered later as an optional channel.
- Transcripts and session data **never** leave the developer's machine; only distilled, filtered knowledge does.
- Hooks must be fast, work offline and fail silently: a broken hook or a down server never blocks work.
- LLM cost is capped and visible.
- Hosting: GitHub.com and **GitHub Enterprise Server (GHES)**. Both must work.
- Billing: Claude subscriptions (e.g. Max or Team); no per-token API billing per developer.

---

## 6. Native Claude Code capabilities this design relies on

Verified against the official docs (links in the Appendix). Items marked *unconfirmed* must be checked by the builder.

| Capability | What it gives us |
|---|---|
| Hook events (35), including `SessionStart`, `SubagentStart`, `SessionEnd`, `PreCompact`, `PostCompact`, `PostToolUse` | Lifecycle points to capture and inject |
| `additionalContext` on `SessionStart`, `SubagentStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, and others | Push memory into the main session and **into every subagent** |
| `PostToolUse` → `updatedToolOutput` | Replace what Claude sees after a tool runs (re-read dedup, digests) |
| `PreToolUse` → `updatedInput` / deny with reason | Possible future use; not relied on |
| `PreCompact` stdout (≤10,000 chars) becomes compaction instructions | Keep memory facts through compaction |
| `SessionEnd` input includes `reason`; `transcript_path` documented by example; default budget 1.5 s, raisable to 60 s | Trigger background capture |
| Hook types `command`, `http`, `mcp_tool`, `prompt`, `agent` | `http` hooks can talk to a self-hosted server directly |
| Settings, managed and plugin hooks fire inside subagents | Inheritance without extra wiring |
| `.claude/rules/**/*.md` with `paths:` frontmatter | Area-scoped memory loaded on demand, natively |
| Nested `CLAUDE.md`, `@path` imports (max 4 hops; always loaded) | Considered; imports don't reduce cost |
| Subagents receive the `CLAUDE.md` hierarchy (except built-in Explore/Plan) | Baseline context for subagents |
| Auto memory: `~/.claude/projects/<project>/memory/`, per machine; `autoMemoryDirectory` configurable; first 200 lines / 25 KB of `MEMORY.md` loaded | Per-machine only today, which is a gap this project fills; possible candidate source (*team-sharing via in-repo path unconfirmed*) |
| Subagent frontmatter `memory: user/project/local` | Per-agent memory dirs; considered |
| `anthropics/claude-code-action` on any GitHub event; commits with default `GITHUB_TOKEN` do not trigger other workflows | CI consolidation without loops |
| `claude -p` with `--model`, `--output-format json`, `--json-schema`, `--max-turns`, `--max-budget-usd` | Cheap, structured distillation |

---

## 7. Approaches considered

### 7.1 Who writes memory, and when

| Approach | What it is | Pros | Cons |
|---|---|---|---|
| 1. Per session | A hook distills learnings at session end and publishes them | Captures in the moment | Noise; variable quality |
| 2. Per merge | CI distills each PR on merge | Clean, reviewed | Loses learnings from unmerged branches; days of delay |
| **3. Hybrid (chosen)** | Sessions publish cheap *candidates*; a central consolidation merges, dedups and checks them | In-the-moment capture with central quality control | Two moving parts |

### 7.2 Where memory lives

| Option | What it is | Pros | Cons |
|---|---|---|---|
| A. Inside `main`, in repo folders | Memory travels with code | Zero infrastructure | Days of delay; conflicts with protected `main` |
| B. Dedicated git branch (`living-memory`) | Memory travels on its own branch in the same repo | Zero infrastructure; minutes of delay; doesn't touch `main` | No personal memory across machines; tied to one repo |
| C. Self-hosted server | Small service + database; hooks talk to it via `http` | Shared and personal memory in one place; near real time; cross-repo | Someone hosts it; one token per developer |

**Chosen: pluggable storage, B and C**; the installer asks which (§8.9). A is rejected because of the delay. Larger organizations are expected to use C; small teams and open-source adopters, B.

### 7.3 Also rejected

- **An MCP memory server exposed as a tool for Claude to query.** It is optional, and the evidence says optional tools get ignored. Server C is used through hooks, not as a tool.
- **A code graph.** Refuted in §2.
- **Putting the hooks in a plugin.** Requires a per-developer install; reconsider later as an optional channel.

---

## 8. Design

### 8.1 Memory model

Each memory item is a small entry with:

- **scope:** `team` (whole team) or `personal` (its author only, on all their machines);
- **reach:** repo-wide, an area (paths/globs), or cross-repo (server only);
- **content:** one learned fact: a location, a decision and its reason, a command that works or fails, a pitfall;
- **provenance:** author, repo, branch and commit it came from, and the files it refers to with their content hashes;
- **state:** candidate, consolidated or retired, plus last-verified timestamp.

Plus **living digests** of heavy documents (specs, configs, briefs, research): source path, source content hash, date and summary. If the source hash changes, the digest is stale and unused.

Every developer machine keeps a **local cache** of the last memory received, so hooks are fast and work offline.

### 8.2 Pluggable storage

One contract, two implementations:

```
publish(candidates)
fetch(repo, branch, developer) -> relevant memory
consolidate()
retire(entries)
```

**B. Git branch (`living-memory`)**
- Small orphan branch of the same repo. Shared (`team`) memory only; `personal` memory stays in each machine's local cache (does not travel between machines in this mode; documented limitation).
- Publish: the developer pushes its candidate as a uniquely named file (date + short session id), so there are no conflicts.
- Consolidate: CI triggered by each push to that branch (§8.6).
- Fetch: `git fetch` of that branch at session start, with a timeout; on failure, use the cache.
- Never touches `main`, so protected branches are not an issue.

**C. Self-hosted server**
- Small service with a database, shipped as a Docker image. Hosted by the team (for GHES, inside their network).
- Hooks call it with native `http` hooks where enough; otherwise through a local command that also handles the cache.
- Stores `team` and `personal` in one place; `personal` is visible only to its author.
- Per-developer token. The server never receives transcripts, only filtered candidates.
- Change history per entry (who, when, why), to keep the auditability git gives for free.
- Server-side consolidation (§8.6).

### 8.3 Flow

```
developer session --(SessionEnd)--> filtered candidate --> publish()
                                                               |
                                     central consolidation  <--+
                    (merge, dedup, drop what the code contradicts,
                     regenerate stale digests, automated checks)
                                                               |
  any developer, any machine --(SessionStart / SubagentStart)--> fetch() --> injection
```

### 8.4 Capture (on the developer's machine)

- **`SessionEnd` hook** launches a detached background process (the hook returns immediately, within its time budget). The process reads the local transcript and asks a small model (`claude -p`, JSON output with a schema) for **only the learnings that will be useful later**. It does not summarize the conversation. It labels each fact `team` or `personal`; **when in doubt, `personal`.**
- Before publishing: secret filtering (known patterns plus a scanner if available on the machine) and removal of personal data. The transcript is never copied or sent.
- Trivial sessions (few calls, no changes) produce no candidate.
- Uses the developer's subscription usage, not extra money. Hence: smallest available model, non-trivial sessions only, and an off switch.
- Offline or server down: the candidate waits in the local cache and is published at the next session.

### 8.5 Injection (what replaces rediscovery)

- **`SessionStart`** (`additionalContext`): the core memory relevant to this repo and branch (`team` + the developer's `personal`), and the list of fresh digests available (path + one line each).
- **`SubagentStart`** (`additionalContext`): the same compact core, so every subagent starts knowing what the parent and the team already know. This is where the largest measured waste is. If the hook input includes the subagent's task, add relevant digests (*input contents unconfirmed*).
- **Area memory** is materialized locally as rules in `.claude/rules/living-memory/` with `paths:`, so Claude Code loads them only when matching files are touched (native). These rules are a cache: git-ignored, not committed.
- **Code-relevance gate:** an entry is injected only if the files it refers to exist locally with a compatible hash, or if it is general. Learnings from another developer's branch don't mislead someone with different code.
- **`PreCompact`**: its output asks compaction to keep memory facts already used.
- Hard injection budgets **(proposed: ~2K tokens at session start, ~1.5K per subagent)**, sized assuming other plugins also inject. If exceeded, trim by relevance.

### 8.6 Consolidation

- **Mode B (git branch):** GitHub Action (`anthropics/claude-code-action`, or a step that installs Claude Code and runs `claude -p` where the action isn't available) triggered by pushes to `living-memory`. It writes the result as a PR against that same branch that **auto-merges if automated checks pass**; if any check fails, it stays open for human review.
- **Mode C (server):** the server consolidates incoming candidates in short batches with the same checks. Failures go to a review queue shown in a simple panel.
- **Automated checks (both modes):** no secrets; doesn't contradict current code on the reference branch; within size caps; no duplicates; valid format.
- Per-run budget cap and bounded turns.
- No loops: consolidation's own changes don't re-trigger it.
- Credentials: mode B uses CI credentials (subscription token or a team API key; the builder must verify what `claude-code-action` accepts on a Team plan); mode C uses server credentials.

### 8.7 Avoiding re-reads (replace, don't add)

Two mechanisms using `PostToolUse` → `updatedToolOutput`:

1. **Same-context dedup (safe; first to build):** if an agent re-reads in full a file it already read in this same context and the file hasn't changed (same hash), it sees a short notice instead: "unchanged since your earlier read." Tracked per context (main session and each subagent separately), reset after compaction (`PostCompact`). Works in both storage modes, offline. Targets the ~225M tokens of identical same-context re-reads measured.
2. **Digest instead of full document (experimental; off by default):** a full read of a heavy document with a fresh digest returns the digest plus instructions to read the original by line ranges. Never for code or files about to be edited. Enabled only if the verifier shows no quality loss.

Ranged reads (`offset`/`limit`) always pass through untouched. Bash reads (`cat`, `sed`), which outnumber `Read` calls in the sample, get the same treatment if the builder confirms they can be recognized reliably; otherwise this is documented as a limitation.

### 8.8 Coexistence with other plugins and settings

- The installer **merges** its hooks into the existing `.claude/settings.json`; it never overwrites or reorders anything else. Each entry it adds carries a marker so uninstall removes exactly its own.
- If another hook or plugin also replaces a tool's output, ours steps aside for that call. The builder defines detection; if it can't be detected, replacement stays off by default.
- Injection budgets assume other plugins inject too.
- Nothing depends on the absence of other hooks, MCP servers, skills or rules.
- `doctor` reports detected conflicts.

### 8.9 Installation

One command per repo (e.g. `npx <name> init`) that asks and builds what is needed:

```
$ npx <name> init
? Where should memory live?
  > Self-hosted server (shared + personal, near real time)
    Git branch in this repo (no infrastructure)
? Do you already have a server?
  > No, set it up  -> generates and starts the server (Docker) where you point it
    Yes, connect   -> asks for the URL
✔ Hooks merged without touching your settings
✔ CI configured
→ Each developer: the first time they open Claude Code, they're asked for their token, once.
```

1. **Where does memory live?** Git branch or self-hosted server.
2. If server: **does one exist?** Yes → ask for URL and verify. No → generate deployment config (Docker image + start file) and **start it on a machine the installer can reach**. If it can't (e.g. a corporate network), leave everything ready for whoever runs the infrastructure to start it with one command.
3. Merge hooks into `.claude/settings.json`, create project config, update `.gitignore`, and in mode B create the `living-memory` branch and CI workflow.
4. State the one remaining step, if any: the CI secret (B) or server credentials (C).

Afterwards:
- Developers `git pull`. In mode C, the first time they open Claude Code a hook detects the missing token and tells them how to get it; that is their only step, once.
- Clean uninstall removes exactly what it added.
- `doctor` (local, no LLM): checks hooks, connectivity, cache and conflicts, and shows how much was saved in that machine's sessions, reading only local transcripts.

### 8.10 Freshness

- Digests: source hash; on mismatch, not injected, and consolidation regenerates them.
- Entries: reference the files they talk about (with hashes) and the commit they were verified at; consolidation re-checks them when those files change and retires what no longer applies.
- Nothing is injected without passing its freshness check.

### 8.11 GHES specifics

- `anthropics/claude-code-action` on GHES needs GitHub Connect or a synced copy of the action on the instance; otherwise use the `claude -p` fallback step.
- Runners (usually self-hosted) need outbound network access to the Anthropic API.
- In mode C, the server lives inside the organization's network and developers reach it from their machines.

---

## 9. The public verifier

Integrated from an earlier verifier design and adapted to be standalone. This is how any savings claim gets made, and the only source of numbers in the README.

### 9.1 Zero-cost profiler (step 0)

A local script reads existing transcripts and attributes tokens by category (fixed context, tool output weighted by turns in context, subagents, re-reads). It ships as part of `doctor` and lets any team check whether its waste profile matches §3 before spending anything.

### 9.2 A/B harness

| Element | Specification |
|---|---|
| Repos | SHA-pinned public repos: code repos **and at least one with heavy documentation** (specs, design docs) and tasks that use subagents, since that is where measured waste lives |
| Question tasks | Gold answers as sets (files, symbols, `file:line`), graded by deterministic F1, no LLM judge. Include hidden-dependency questions |
| Change tasks | Fixes with hidden tests kept outside the working directory, taken from real commits after the pinned SHA |
| Warm-up vs evaluation | Per repo, two disjoint task sets frozen by hash before the first run. The memory arm runs warm-up first (real capture + consolidation, as a team would) and is then evaluated on different tasks, so answers can't leak into memory |
| Arms | A0: stock Claude Code with a clean config dir. A0': identical replica of A0 (noise floor). A1..An: living-memory with each storage mode, and per-component toggles |
| Repetitions | ≥3 per task and arm, paired by task |
| Execution | `claude -p --output-format json`, pinned model and Claude Code version, one worktree per session |
| Cost | `total_cost_usd` and `usage` breakdown (input, cache write, cache read, output). Arm cost includes everything the intervention adds: hooks, injections, capture, consolidation |
| Correctness | F1 on questions; hidden tests pass/fail on changes |
| Secondary | Turns, wall time, reads avoided (adoption), injected tokens |

### 9.3 Pass criteria

- **Per component** (dedup, injection, capture + consolidation, digest replacement): must be **non-inferior**: no cost increase, no correctness loss. A component that makes anything worse is turned off or reworked before continuing.
- **Whole system:** paired bootstrap by task; the 95% CI lower bound of relative savings must exceed **10%** and the A0 vs A0' noise difference; mean F1 difference lower bound > −0.03; no task flips from majority-correct to majority-incorrect.
- **Honest limit:** with ~20 tasks, quality losses under ~10 points can't be detected **(est.)**. A pass authorizes scaling to 50+ tasks, not a public claim.

### 9.4 Traps to avoid

- A weakened baseline (graphify's "read everything").
- Gold answers visible in the working directory.
- Choosing tasks after seeing results: task sets are frozen by hash first.
- Audit: a fresh, read-only reviewer agent receives the harness and logs with the instruction to refute the fairness of the comparison. Grading itself stays deterministic.

### 9.5 Cost (est.)

- Assume 150–300K tokens per question session and 0.5–1.5M per change session, mostly cache reads.
- Minimal run (A0 + A0' + 1 arm, ~60 sessions per arm): ~180 sessions, ~80–180M tokens, **~$100–300** at Sonnet-class API prices (unverified). A 5-task calibration pair: **~$10–25**.
- Run on demand only; cost approved before each run. Teams can run it on their own private repo; those results stay private.

---

## 10. Decision log

**Project requirements**
- Open source and standalone.
- Built for a team of developers on different computers; everyone uses Claude Code.
- Hybrid capture + consolidation.
- Must run on its own: zero maintenance after install.
- Native Claude Code features first.
- Shared and personal memory in one place, with low delay between computers.
- The installer chooses where memory lives and builds the server if needed.
- Coexist with any other plugin or configuration.
- Consolidation auto-merges when automated checks pass; human review only on failure.
- Hosting: GitHub.com and GHES. Billing: Claude subscriptions.

**Made by the designer, flagged for review**
- Project-level hooks instead of a plugin (§5).
- Pluggable storage: git branch and self-hosted server (§7.2, §8.2).
- In git-branch mode, personal memory does not travel between machines (§8.2).
- When in doubt, a fact is classified `personal` (§8.4).
- Injection budgets (§8.5).
- Same-context dedup first; digest replacement off by default (§8.7).
- Verifier adjustments: warm-up/evaluation split, per-component non-inferiority, doc-heavy repos (§9).
- Build order: dedup + verifier → injection with git-branch storage → capture + consolidation → self-hosted server.

---

## 11. Risks

| Risk | Mitigation |
|---|---|
| Memory is wrong and misleads agents team-wide | Automated checks; code-relevance gate; freshness by hash; review queue on failure; per-entry provenance and history |
| Injected memory is a prompt-injection vector (anything in memory becomes agent context) | Memory only from filtered candidates; consolidation checks; auditable history; no external content ingested |
| Savings don't materialize (like graphify) | Verifier first; per-component non-inferiority; no public numbers without it |
| Agent edits from a dedup notice or digest instead of real content | Dedup only for unchanged files already in context; digests off by default, never for code or edit targets; ranged reads untouched |
| Hook latency slows every session | Local cache; timeouts; background capture; fail silent |
| Secrets or personal data leak into shared memory | Secret filtering before publish; `personal` as default when unsure; transcripts never leave the machine |
| Self-hosted server becomes a maintenance burden | Docker image; git-branch mode as zero-infra alternative; `doctor` |
| Conflicts with other plugins' hooks | Merge-only install; step aside on detected output replacement; `doctor` reports |
| GHES limitations (actions availability, runner egress) | `claude -p` fallback; documented requirements |
| Subscription usage consumed by capture | Smallest model; non-trivial sessions only; off switch |
| Claude Code hook semantics change between versions | Pin and test against versions; `doctor` detects inactive hooks |

---

## 12. Open items

**For the maintainers:** final name and license (since decided: Context Shaper, MIT).

**For the builder**
- Languages for hooks, installer and server, under one condition: require nothing from developers that Claude Code doesn't already require (the server may have its own dependencies inside its image).
- Server database and exact formats for entries, digests and candidates.
- Distillation and consolidation prompts and JSON schemas.
- Secret filter details.
- How each developer obtains their token in mode C, in at most one step.
- Verify: `SubagentStart` input contents; whether `PostToolUse` can recognize Bash reads; how to detect that another hook already replaced an output; what credentials `claude-code-action` accepts on a Team plan and on GHES.

---

## 13. Questions for the reviewer

1. **Core bet:** the design assumes the biggest avoidable cost is re-reading documents across sessions and subagents (§3). Does that match your experience? Is there a larger lever we are missing (e.g. orchestration text, fixed overhead)?
2. **Push vs pull:** we inject memory via hooks because optional tools are ignored. Does pushing ~2K tokens into every session and ~1.5K into every subagent risk *raising* cost on teams with many short subagents? How would you size or gate it?
3. **Output replacement:** is replacing a re-read with "unchanged since your earlier read" safe? What failure modes do you see (edits, compaction, parallel tool calls, other plugins)?
4. **Storage:** are both storage modes worth the added complexity, or should v1 ship only one? If only one, which?
5. **Trust:** is auto-merge-on-checks an acceptable trust model for memory that every agent on the team will read? What checks are missing?
6. **Privacy:** is "distill locally, publish only filtered learnings; default to `personal` when unsure" enough? Would your organization accept it?
7. **Verifier:** is the warm-up/evaluation split sound? Is a 10% lower-bound savings threshold with non-inferiority on quality the right bar? What would make you distrust the numbers?
8. **GHES:** anything in a typical GHES environment (proxies, runner policies, actions allow-lists, security review) that would block this design?
9. **Adoption:** what would stop your team from installing this, or make them uninstall it after a week?
10. **Anything else** that looks wrong, risky or unnecessary.

---

## Appendix: sources

**graphify**
- Repository: https://github.com/Graphify-Labs/graphify (files read: `graphify/benchmark.py`, `graphify/install.py`, `graphify/serve.py`, `BENCHMARKS.md`, `ARCHITECTURE.md`, `worked/karpathy-repos/review.md`, `docs/how-it-works.md`)
- Issues cited: #5640, #985, #580, #4341, #3690, #3435, #578, #1986, #3314 (same repository)
- Independent study: https://srijansriv.com/graphify-benchmark
- Third-party source review: https://pantheon-org.github.io/agentic-context/analysis/graphify/

**Research**
- RepoGraph: https://arxiv.org/abs/2410.14684
- CodeCompass: https://arxiv.org/abs/2602.20048
- "Code Isn't Memory" (abstract only): https://arxiv.org/abs/2606.22417

**Claude Code documentation**
- Hooks: https://code.claude.com/docs/en/hooks.md
- Memory (CLAUDE.md, rules, auto memory): https://code.claude.com/docs/en/memory.md
- Subagents: https://code.claude.com/docs/en/sub-agents.md
- Plugins: https://code.claude.com/docs/en/plugins/install.md
- Settings: https://code.claude.com/docs/en/settings.md
- GitHub Actions: https://code.claude.com/docs/en/github-actions.md
- Headless mode: https://code.claude.com/docs/en/headless.md
- Context window: https://code.claude.com/docs/en/context-window.md

**Measurements in this document**
- httpx test (§2.2): graphify 0.9.131, `encode/httpx` shallow clone, AST-only build, compared against grep.
- Transcript analysis (§3): local scripts over one user's Claude Code transcripts; raw outputs kept private.
