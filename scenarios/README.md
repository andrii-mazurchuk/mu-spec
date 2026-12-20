# Scenarios: tier 0

Mechanical evaluation scenarios for mu-spec. They run no model, cost nothing and
take seconds. Test tooling beside the package, like `replay/`: importable by the
suite, never shipped. Design (ratified 2026-12-20): PU 6bf4c498. Build: MS-90.
Tiers 1–2 (model runs) live with spec-driver and write the same result record.

## Run

    python -m scenarios run T0-05            # one scenario (or several ids)
    python -m scenarios run --tier 0         # every active tier-0 scenario
    python -m scenarios run --all --repeat 3
    python -m scenarios run T0-02 --github real   # a private throwaway repo, always deleted
    python -m scenarios index                # regenerate index.md
    python -m scenarios compare T0-05 <base-sha> <cand-sha>
    python -m scenarios fixture add <store_root>  # cache a store copy, print its sha256

Exit code 1 when any run is not `pass`. CI runs every synthetic-fixture scenario
through `tests/test_scenarios.py` on each push.

## A scenario

One folder, `T<tier>-<nn>-<slug>/`:

- `scenario.toml`: `id`, `version`, `tier`, `requires` (the mu-spec commit it
  needs; the runner refuses on code without it), `status`
  (proposed | active | retired), `edge_case` (one line: what it proves), `fixture`,
  `[expect]`, `[budget]`.
- `setup.py`: `run(ctx)`. It drives mu-spec in-process and the tracker.

`ctx` gives you `call` / `attempt` (the HTTP API, in-process), `ship(name)`,
`move(key, entry=, extra=)` (an issue plus a supersession, as a session makes
one), `restate_tests`, `cut`, `live`, `number(key)`, `unit(key)`, `cut_keys`,
`fact(name, value)`, and `tracker` (the consumer's moves: `claim`, `close`,
`held`, plus every real GitHub client method).

`[expect]` maps a dotted path into what the run produced (`<ship name>.counts.created`,
`<ship name>.follow_ups.0.key`, `facts.<name>`) to a value, or to `{ge=, le=, len=,
contains=, eq=}`. `[budget]` caps `wall_s` and `writes`; over budget is its own
verdict, and it is not a pass.

Bump `version` whenever setup, expect or fixture change. Results compare within
one version only.

## Fixtures

- `{ builder = "synthetic" }`: a small project built through the API, once per
  process. S-03/S-04 share a file; S-05-T spans two files just under
  SPLIT_BUDGET.
- `{ sha256 = "...", project = "dark" }`: a store copy registered with
  `fixture add`, kept outside git under `~/.cache/mu-spec-scenarios`
  (`MU_SPEC_FIXTURES` overrides). Run on demand; CI skips them.

## Results

`scenarios/results.jsonl` (`MU_SPEC_SCENARIO_RESULTS` overrides). Append-only,
never committed, one JSON line per run:

    {"run_id", "scenario", "version", "at", "shas": {"mu_spec", "spec_driver", "cards"},
     "model", "github", "verdict": "pass"|"fail"|"over_budget"|"refused",
     "assertions": [{"name", "expected", "actual", "ok"}],
     "metrics": {"wall_s", "writes", "cost_usd", "input_tokens", "cache_create_tokens",
                 "cache_read_tokens", "output_tokens", "turns", "repairs"},
     "refs": {...}, "reason"?}

`compare` gives the median per metric on each side, and calls a difference only
when it is larger than the spread of either side.

## Not tier 0

The MS-65 restate wave needs an old renderer's record and the new code in one
run. A single-version run cannot produce that honestly; the 12-19/20 lab
covered it (PU 022c1d2d).
