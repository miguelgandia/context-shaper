# Contributing to Context Shaper

Thanks for looking. Phases 0–1 are built but unverified in live sessions, so the most valuable contributions right now are critical ones.

## Ways to help

- **Challenge a number.** Every estimate is marked "(est.)" with its assumptions. If one is wrong, open an issue with your reasoning or data.
- **Challenge a mechanism.** If a module relies on Claude Code behaving in a way it doesn't (hooks, subagents, caching, settings), open an issue with a link to the documentation or a reproduction.
- **Share a profile.** Run `ctxshaper doctor --export profile.json`. Anonymized profiles from other teams are the best way to test whether the levers generalize beyond one developer.
- **Fork it.** You're free to take the design in your own direction under the MIT license.

## Run the tests

```bash
uv run --with pytest pytest -q
```

Python 3.9 or newer; the runtime is stdlib-only, so pytest is the only extra. Check the oldest version with `uv run --python 3.9 --with pytest pytest -q`.

## Trying it in a repository

```bash
uv run ctxshaper init --modules m1,m2
uv run ctxshaper disable m1,m2   # comma lists work; enable takes the same form
uv run ctxshaper uninstall
```

## How a change gets in

1. Fork the repository and create a branch.
2. Make your change. Keep documents in English. Mark estimates as "(est.)" and cite sources for platform facts.
3. Open a pull request explaining what changed and why. All changes to `main` go through pull requests.

## Ground rules

- No savings claims without measurements behind them.
- No personal data, private repository names or transcript content in issues or pull requests.
- Be kind and specific.
