"""MS-90: every active tier-0 scenario on the synthetic fixture passes, on every
push -- the fake tracker only, so CI needs no network. Scenarios on a cached
fixture (a node store copy) run on demand with `python -m scenarios`."""

from __future__ import annotations

import json

import pytest

from scenarios import runner

SYNTHETIC = [s for s in runner.pick(tier=0) if "sha256" not in s.get("fixture", {})]


def test_the_catalog_has_the_lab_scenarios():
    ids = {s["id"] for s in runner.catalog()}
    assert {f"T0-0{n}" for n in range(1, 10)} <= {i[:5] for i in ids}


@pytest.mark.parametrize("spec", SYNTHETIC, ids=[s["id"] for s in SYNTHETIC])
def test_scenario_passes(spec, tmp_path):
    results = tmp_path / "results.jsonl"
    rec = runner.run_one(spec, results=results)
    assert rec["verdict"] == "pass", json.dumps(
        {k: rec.get(k) for k in ("reason", "assertions")}, indent=1, default=str)
    [written] = runner.read_results(results)
    assert written["run_id"] == rec["run_id"] and written["shas"]["mu_spec"]


def test_a_failing_expectation_is_a_fail_and_still_recorded(tmp_path):
    spec = dict(SYNTHETIC[0], expect={"facts.no_such_fact": 1})
    rec = runner.run_one(spec, results=tmp_path / "r.jsonl")
    assert rec["verdict"] == "fail" and rec["assertions"][0]["actual"] is None
    assert len(runner.read_results(tmp_path / "r.jsonl")) == 1


def test_over_budget_is_its_own_verdict(tmp_path):
    spec = dict(SYNTHETIC[0], budget={"writes": 0})
    assert runner.run_one(spec, results=tmp_path / "r.jsonl")["verdict"] == "over_budget"


def test_compare_calls_a_difference_only_beyond_the_spread(tmp_path):
    path = tmp_path / "r.jsonl"
    rows = [{"scenario": "X", "version": 1, "shas": {"mu_spec": sha}, "metrics": {"wall_s": w}}
            for sha, w in (("aaa", 10), ("aaa", 11), ("aaa", 12), ("bbb", 5), ("bbb", 6), ("bbb", 5.5))]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    out = runner.compare("X", "aaa", "bbb", results=path)
    assert out["metrics"]["wall_s"]["cand_is"] == "lower"
    rows[3]["metrics"]["wall_s"] = 13  # widen the candidate's spread past the gap
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert runner.compare("X", "aaa", "bbb", results=path)["metrics"]["wall_s"]["cand_is"] == "no difference"


def test_index_lists_every_scenario(tmp_path):
    text = runner.index(results=tmp_path / "none.jsonl")
    for s in runner.catalog():
        assert f"| {s['id']} |" in text
