# Context Shaper

**Spend less on context in Claude Code — without losing quality, and without anyone having to remember to do anything.**

Context Shaper is a one-time-install kit for teams using [Claude Code](https://code.claude.com/docs). It changes defaults so the cheap path becomes the normal path: subagents start lean, report back short, stale caches aren't silently re-sent, and overhead nobody uses gets switched off. Every part measures itself, and every part **retires itself** when Claude Code starts doing the same thing natively.

> [!IMPORTANT]
> **Status: phases 0–1 are built** (`doctor`, lean agents, report contract, `init`/`disable`/`enable`/`uninstall`). **M1 and M2 were checked once in a live session (see [docs/verification-2026-12-19-phase-1.md](docs/verification-2026-12-19-phase-1.md)); not yet measured in the A/B harness.** M3–M6 are not built. Every number in this README remains an estimate. Feedback, critique and forks are welcome.

---

## Why this exists

Popular tools promise "70x fewer tokens." We checked one of them, [graphify](https://github.com/Graphify-Labs/graphify), and found its headline number divides the size of a whole codebase by a capped query output, never checks whether answers are correct, and compares against a baseline no agent uses. Independent tests found it *raised* total tokens by 37–101% at equal quality.

So we measured where Claude Code tokens actually go — 119 real sessions and 2,135 subagent contexts on current Claude Code versions — and designed against **that**, not against intuition.

```mermaid
pie showData
    title Where cost goes (share of cost, one developer's data)
    "Orchestration text (subagent reports, briefs)" : 13.0
    "Cache rebuilds after idle gaps" : 12.0
    "Fixed overhead per context" : 8.5
    "Files re-read across contexts" : 5.9
    "Skill text" : 5.7
    "Everything else" : 54.9
```

The surprise: re-reading code (what most "memory" and "code graph" tools target) is a small slice. The big buckets are **how agents hand work to each other** and **what gets re-sent after a break**.

---

## What you gain (honest numbers)

| Module | What it fixes | Waste it targets | Realistic gain (low / central / high) |
|---|---|---|---|
| **M0 `doctor`** | Shows where *your* tokens go, locally, with zero LLM calls | — | visibility, not savings |
| **M1 Lean agents** | Subagents start at ~8.7K tokens instead of ~33K | ~4.5% | 1.0% / 2.0% / 2.7% |
| **M2 Report contract** | Subagents return a short summary + file path, not a wall of text | 13.0% | 1.5% / 3.5% / 5.5% |
| **M3 Context packs** *(experimental)* | Sibling subagents share heavy context through the prompt cache | ~3.7% | 0% / 0.5% / 1.5% |
| **M4 Cache-idle guard** | Warns once before re-sending a huge expired context | ~10.6% | 0.5% / 2.0% / 4.0% |
| **M5 Overhead hygiene** | Finds MCP servers, skills and plugins you load but never use | ~4% | 0.3% / 0.8% / 1.5% |
| **M6 Team knowledge** *(optional)* | Shares learnings across the team | — | knowledge, not savings |
| **Total, after overlaps** | | 25–35% addressable | **~3% / ~8% / ~13%** |

All gains are **estimates** from one developer's measured data. The design's own success bar is a 10% saving with 95% confidence, and the central estimate sits *below* it. That's why `doctor` runs first: it tells your team whether the levers are big enough *for you* before you enable anything. **No savings figure will ever be published that doesn't come from the verifier.**

---

## How it works

```mermaid
flowchart TD
    I["Install once per repo<br/>(runs doctor, asks which modules)"] --> C["Committed to the repo:<br/>.claude/agents · hook entries · kit config"]
    C -->|git pull| S["Every developer, every session"]
    S --> P{"First prompt after<br/>a long idle?"}
    P -->|"yes, context is huge"| M4["M4: hold once, one line<br/>/compact or send again"]
    P -->|no| D{"Claude delegates<br/>to a subagent"}
    M4 --> D
    D -->|general-purpose| M1["M1: deny once,<br/>suggest a lean agent"]
    D -->|lean agent| L["Lean agent works<br/>(~8.7K start)"]
    M1 --> L
    L --> R{"Report too long?"}
    R -->|yes| M2["M2: ask once to move<br/>details to a file"]
    R -->|no| B["Parent gets a short<br/>summary + file path"]
    M2 --> B
```

**Principles**

1. **Configuration over persuasion.** Make the cheap path the default instead of asking Claude to remember it.
2. **Hooks act at decision points, never chatter.** At most one short message per situation; the second attempt always passes.
3. **Every module has a kill switch, a test arm and a retirement trigger.**
4. **Measure locally first.** `doctor` runs before anything is enabled.

### What a developer actually sees

Nothing, most of the time. These are the only messages (proposed wording):

| When | Example |
|---|---|
| Claude reaches for a heavy general-purpose subagent | `general-purpose starts at ~33K tokens here. Use a lean agent: investigator (read-only), test-runner, implementer, reviewer. Add "needs full tools" to bypass.` |
| A subagent's report is too long | `over 500 tokens: move details to <scratch>/report-7f3a.md, return a summary` |
| You come back from lunch to a 250K-token session | `cache expired; continuing re-sends ~250K tokens. /compact first (saves ~15K per turn afterwards) or send again to continue as is.` |
| Inside `doctor` | `2 MCP servers and 9 skills unused here in 30 days (~6.9K tokens per turn). Disable for this project? [y/N]` |
| A module becomes unnecessary | `M1 retired: general-purpose subagents now start at ~9K tokens natively. Nothing to do.` |

### Example: one research task, before and after *(est.)*

A session delegates six research tasks; each subagent runs 20 turns. Figures are cost-weighted tokens (cache write 1.25×, cache read 0.1×), worked out in the [overview](docs/OVERVIEW-2026-12-19.md#4-what-you-gain).

| | Before | After |
|---|---|---|
| Six subagents start and carry their startup context | 6 × 33K → **~624K** weighted | 6 × 8.7K → **~164K** weighted |
| Six 4K-token reports stay in the parent for 100 more turns | full reports re-sent every turn | a few hundred tokens each + a file path |
| What changes for you | — | slightly different agent names, shorter reports |

The savings shrink if the parent needs to open the report files, or if the session ends soon after; the overview works through those cases too.

---

## Usage

Python 3.9+ and nothing else (stdlib only). Run it without installing:

```bash
uvx --from git+https://github.com/miguelgandia/context-shaper ctxshaper doctor
# or, from a clone:
uv run ctxshaper doctor
```

```bash
# Any time, locally, zero LLM calls: where your tokens go, health, suggestions
ctxshaper doctor

# Once per repository: writes lean agents, copies the hook script, merges hook entries
ctxshaper init [--modules m1,m2] [--no-profile]

# Turn a module off (or back on) for the whole team (committed config)
ctxshaper disable [m1|m2|all]   # or a comma list, e.g. m1,m2
ctxshaper enable  [m1|m2|all]   # or a comma list, e.g. m1,m2

# Remove exactly what was added
ctxshaper uninstall
```

From a clone, replace `ctxshaper` with `uv run ctxshaper`.

**Per-developer kill switch:** set `CTXSHAPER_DISABLE` (for example `m1`, `m2` or `all`) in your environment, or persistently for yourself in `.claude/settings.local.json`:

```json
{ "env": { "CTXSHAPER_DISABLE": "all" } }
```

Developers on the team only `git pull` and trust the folder when Claude Code asks. Organizations on a Claude Team plan may instead force-enable it as a plugin through managed settings (not built yet).

---

## How gains will be proven

- **Field pilot (primary):** `doctor` on 2–3 machines for two weeks, then modules enabled one at a time, then `doctor` again. Measures real interactive work.
- **A/B harness (controlled):** fresh, pruned clones per trial; stock Claude Code vs. an identical replica (noise floor) vs. each module vs. the full kit; cost from `total_cost_usd` / `modelUsage` (which include subagents); correctness by deterministic grading and hidden tests; paired non-inferiority on quality.
- **Bar:** the full kit's 95% CI lower bound on savings must exceed 10% and the noise floor, with no quality loss. Modules that fail are off by default.

---

## Measuring with the harness

`ctxshaper bench plan | run | report` runs the controlled A/B trials described above. It spends real money only with an explicit `--yes`. See [docs/harness.md](docs/harness.md).

---

## Roadmap

| Phase | What | Gate to continue |
|---|---|---|
| 0 | `doctor` profiler | Team profile measured on 2–3 machines |
| 1 | Lean agents + report contract | Non-inferior; field pilot shows lower subagent cost |
| 2 | Hardened A/B harness | Noise floor measured |
| 3 | Cache-idle guard | Net saving after compaction cost |
| 4 | Overhead hygiene | First-turn context shrinks |
| 5 | Context packs (experimental) | Displacement above break-even |
| 6 | Team knowledge (optional) | A team asks for it; privacy gate tested |

The project stops at any phase where the data says the next lever is small.

---

## Read the design

| Document | What's in it |
|---|---|
| [Overview](docs/OVERVIEW-2026-12-19.md) | Start here: what you gain and how, module by module, with worked examples |
| [Design v4](docs/superpowers/specs/2026-12-18-context-efficiency-design.md) | The source of truth: modules, constraints, risks, phases |
| [Token baseline](docs/baseline-2026-12-18.md) | The measurements: method, cohorts, ranked levers, limits |
| [Review verification](docs/review-analysis-2026-12-18.md) | An independent check of an external review (42 findings, with documentation links) |
| [Design v3 (superseded)](docs/superpowers/specs/2026-12-18-living-memory-design.md) | The earlier "living memory" idea, the graphify analysis, and why it was dropped |

---

## Contributing

Critique is the most useful contribution right now: if a number looks wrong or a mechanism won't work, open an issue. You're also free to fork it and take it in your own direction. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Use it, fork it, change it, ship it. Keep the copyright notice.

---

<p align="left">
  <a href="https://devmike.dev" aria-label="Built by devmike"><img src="assets/devmike-mark.svg" width="16" height="16" alt="" align="absmiddle"> built by devmike</a>
</p>
