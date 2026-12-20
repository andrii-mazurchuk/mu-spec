"""Load, run, judge and record tier-0 scenarios (design: PU 6bf4c498).

A scenario is a folder: `scenario.toml` (what it proves, what it expects, its
budget) and `setup.py` (a `run(ctx)` that drives mu-spec and the tracker). Each
run gets a fresh copy of its fixture in a temp dir and drives mu-spec
in-process through `server.handle` -- never a real store. One JSON line per run
is appended to the results file, never rewritten.
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import tempfile
import time
import tomllib
import uuid
from pathlib import Path

from mu_spec import emit as emitting, service, units
from mu_spec.identifiers import parse
from mu_spec.server import git_sha, handle
from mu_spec.storage import ProjectStore

from scenarios import fixtures
from scenarios.tracker import Killed, Tracker

HERE = Path(__file__).parent
RESULTS = Path(os.environ.get("MU_SPEC_SCENARIO_RESULTS", HERE / "results.jsonl"))
CHECKOUT = HERE.parent


# -- loading ------------------------------------------------------------------

def load(folder: Path) -> dict:
    spec = tomllib.loads((folder / "scenario.toml").read_text(encoding="utf-8"))
    spec["folder"] = folder
    return spec


def catalog(root: Path = HERE) -> list[dict]:
    return [load(p.parent) for p in sorted(root.glob("*/scenario.toml"))]


def pick(ids: list[str] | None = None, tier: int | None = None, root: Path = HERE) -> list[dict]:
    out = [s for s in catalog(root) if s["status"] != "retired"]
    if ids:
        out = [s for s in out if s["id"] in ids]
    if tier is not None:
        out = [s for s in out if s["tier"] == tier]
    return out


# -- the context a scenario drives --------------------------------------------

class Ctx:
    def __init__(self, store: ProjectStore, project: str, tracker: Tracker):
        self.store, self.project, self.tracker = store, project, tracker
        self.drafts = service.Drafts()  # dry-run, then commit by id, as the server wires it
        self.last_chars = 0
        self.out: dict = {"facts": {}}

    def call(self, method: str, path: str, body=None) -> dict:
        status, out = self.attempt(method, path, body)
        if status >= 300:
            raise RuntimeError(f"{method} {path} -> {status}: {out}")
        return out

    def attempt(self, method: str, path: str, body=None) -> tuple[int, dict]:
        """A call whose refusal is the point: the status and reply, never raised.
        `last_chars` keeps the reply's size: what an agent would read."""
        status, _, raw = handle(method, path, self.store, self.store.root(), body,
                                emit_client=self.tracker, drafts=self.drafts)
        self.last_chars = len(raw)
        return status, json.loads(raw)

    def p(self, rest: str) -> str:
        return f"/projects/{self.project}{rest}"

    def ship(self, name: str, die_after_hold: int | None = None) -> dict:
        """One Ship press, as the route runs it; recorded under `name`."""
        self.tracker.die_after_hold = die_after_hold
        before = self.tracker.writes
        try:
            result = service.emit_tickets(self.store, self.project, client=self.tracker)
        except Killed:
            result = {"killed": True}
        result["writes"] = self.tracker.writes - before
        self.out[name] = result
        return result

    def fact(self, name: str, value) -> None:
        self.out["facts"][name] = value

    def live(self) -> dict:
        repo = self.store.load_manifest(self.project).repo
        return emitting.standing(self.store.emissions_path(self.project), repo)[0]

    def number(self, key: str) -> int:
        return int(self.live()[key]["number"])

    def unit(self, key: str):
        cut = units.current_cut(self.store.units_path(self.project))
        return {u.key: u for u in cut.units}[key]

    def cut_keys(self) -> list[str]:
        return sorted(u.key for u in units.current_cut(self.store.units_path(self.project)).units)

    def move(self, key: str, entry: str | None = None, extra: str = "\n\nRevised: it also holds after a restart.") -> list[str]:
        """A contract move, as a session makes one: an issue on the unit's
        anchor, then a supersession citing it."""
        graph = self.store.load_graph(self.project)
        u = self.unit(key)
        old = graph.get(parse(entry)) if entry else graph.get(u.entries[0])
        iss = self.call("POST", self.p("/issues"), {
            "target": str(u.anchor), "kind": "additive", "claim": f"scenario: {key} moves"})
        new = {"layer": str(old.id).split("-")[0], "title": old.title,
               "derives_from": [str(i) for i in old.derives_from],
               "depends_on": [str(i) for i in old.depends_on],
               "body": old.body + extra, "supersedes": str(old.id)}
        if getattr(old, "purpose", None):
            new["purpose"] = old.purpose
        out = self.call("POST", self.p("/amendments"),
                        {"in_response_to": iss["id"], "entries": [new], "closes_issue": True})
        return out["created"]

    def restate_tests(self, retired: str) -> list[str]:
        """The cascade after an S supersession: its tests re-derive from the successor."""
        graph = self.store.load_graph(self.project)
        head = graph.superseded_by(parse(retired))
        stranded = [e for e in graph.entries() if parse(retired) in e.derives_from]
        if not stranded:  # an interface-preserving supersession repoints them itself (MS-31)
            return []
        iss = self.call("POST", self.p("/issues"), {
            "target": str(head), "kind": "additive", "claim": "scenario: restate the tests"})
        entries = [{"layer": "T", "title": t.title, "derives_from": [str(head)], "body": t.body,
                    "supersedes": str(t.id), **({"purpose": t.purpose} if getattr(t, "purpose", None) else {})}
                   for t in stranded]
        return self.call("POST", self.p("/amendments"),
                         {"in_response_to": iss["id"], "entries": entries, "closes_issue": True})["created"]

    def cut(self, note: str = "scenario") -> int:
        return self.call("POST", self.p("/units/cut"), {"note": note})["seq"]


# -- judging --------------------------------------------------------------------

def resolve(out: dict, path: str):
    cur = out
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def judge(expected, actual) -> bool:
    if not isinstance(expected, dict):
        return actual == expected
    ops = {"ge": lambda a, v: a is not None and a >= v, "le": lambda a, v: a is not None and a <= v,
           "len": lambda a, v: a is not None and len(a) == v, "contains": lambda a, v: a is not None and v in a,
           "eq": lambda a, v: a == v}
    return all(ops[op](actual, v) for op, v in expected.items())


# -- one run ---------------------------------------------------------------------

def _real_repo() -> tuple[str, str]:
    token = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
    login = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True).stdout.strip()
    repo = f"{login}/mu-spec-scenario-{uuid.uuid4().hex[:8]}"
    subprocess.run(["gh", "repo", "create", repo, "--private",
                    "--description", "throwaway: mu-spec scenario run, deleted after"],
                   check=True, capture_output=True)
    return repo, token


def run_one(spec: dict, github: str = "fake", results: Path | None = None) -> dict:
    results = results or RESULTS
    started, t0 = datetime.datetime.now(datetime.timezone.utc), time.monotonic()
    tmp = Path(tempfile.mkdtemp(prefix=f"scenario-{spec['id']}-"))
    repo = None
    env_before = os.environ.get(service.TOKEN_ENV)
    record = {"run_id": uuid.uuid4().hex[:12], "scenario": spec["id"], "version": spec["version"],
              "at": started.isoformat(timespec="seconds"),
              "shas": {"mu_spec": git_sha(CHECKOUT), "spec_driver": None, "cards": None},
              "model": None, "github": github}
    try:
        refused = _pins_unmet(spec)
        if refused:
            record.update(verdict="refused", reason=refused, assertions=[], metrics={})
            return record
        project = fixtures.materialise(spec.get("fixture", {}), tmp / "store")
        store = ProjectStore(tmp / "store")
        if github == "real":
            repo, token = _real_repo()
            handle("POST", f"/projects/{project}/repo", store, store.root(), {"repo": repo})
            tracker = Tracker(repo, token=token)
        else:
            tracker = Tracker(store.load_manifest(project).repo, token=None)
            token = "scenario-fake-token"
        os.environ[service.TOKEN_ENV] = token
        ctx = Ctx(store, project, tracker)
        _setup(spec)(ctx)
        checks = [{"name": k, "expected": v, "actual": resolve(ctx.out, k), "ok": judge(v, resolve(ctx.out, k))}
                  for k, v in spec.get("expect", {}).items()]
        wall = round(time.monotonic() - t0, 2)
        metrics = {"wall_s": wall, "writes": tracker.writes, "cost_usd": None, "input_tokens": None,
                   "cache_create_tokens": None, "cache_read_tokens": None, "output_tokens": None,
                   "turns": None, "repairs": None}
        budget = spec.get("budget", {})
        over = [k for k, cap in budget.items() if metrics.get(k) is not None and metrics[k] > cap]
        verdict = "fail" if not all(c["ok"] for c in checks) else ("over_budget" if over else "pass")
        record.update(verdict=verdict, assertions=checks, metrics=metrics,
                      refs={"repo": repo, "over_budget": over, "pin": _pin_state(spec)})
        return record
    except Exception as exc:  # a scenario that crashes is a fail with its reason, never a lost run
        record.update(verdict="fail", reason=f"{type(exc).__name__}: {exc}", assertions=[],
                      metrics={"wall_s": round(time.monotonic() - t0, 2)})
        return record
    finally:
        if env_before is None:
            os.environ.pop(service.TOKEN_ENV, None)
        else:
            os.environ[service.TOKEN_ENV] = env_before
        if repo:
            subprocess.run(["gh", "repo", "delete", repo, "--yes"], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
        results.parent.mkdir(parents=True, exist_ok=True)
        with results.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")


def _setup(spec: dict):
    path = spec["folder"] / "setup.py"
    mod_spec = importlib.util.spec_from_file_location(f"scenario_{spec['id'].replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    return mod.run


def _pins_unmet(spec: dict) -> str | None:
    """A scenario names the commit it needs; running it on code without that
    commit would test something else."""
    need = (spec.get("requires") or {}).get("mu_spec")
    if not need or _ancestor(need) is not False:
        return None
    return f"needs mu-spec {need[:12]}, which HEAD does not contain"


def _pin_state(spec: dict) -> str | None:
    need = (spec.get("requires") or {}).get("mu_spec")
    return None if not need else {True: "verified", None: "unverified"}.get(_ancestor(need), "unmet")


def _ancestor(sha: str) -> "bool | None":
    """True / False when git can tell; None when it cannot (a shallow clone,
    an unknown object): then the run goes ahead, its pin marked unverified."""
    code = subprocess.run(["git", "-C", str(CHECKOUT), "merge-base", "--is-ancestor", sha, "HEAD"],
                          capture_output=True).returncode
    return {0: True, 1: False}.get(code)


# -- reading results ----------------------------------------------------------

def read_results(results: Path | None = None) -> list[dict]:
    path = results or RESULTS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def index(root: Path = HERE, results: Path | None = None) -> str:
    last: dict[str, dict] = {}
    for r in read_results(results):
        last[r["scenario"]] = r
    rows = ["# Scenarios", "", "Generated by `python -m scenarios index`; never edit by hand.", "",
            "| id | tier | status | v | proves | last run |", "|---|---|---|---|---|---|"]
    for s in catalog(root):
        r = last.get(s["id"])
        seen = f"{r['verdict']} ({r['at'][:10]}, {str(r['shas']['mu_spec'] or '')[:7]})" if r else "never"
        rows.append(f"| {s['id']} | T{s['tier']} | {s['status']} | {s['version']} | {s['edge_case']} | {seen} |")
    return "\n".join(rows) + "\n"


def compare(scenario: str, base: str, cand: str, results: Path | None = None) -> dict:
    """Per metric: the two medians, the spread, and a verdict that calls a
    difference only when it is larger than the spread."""
    rows = [r for r in read_results(results) if r["scenario"] == scenario and r.get("metrics")]

    def side(sha):
        return [r for r in rows if str(r["shas"].get("mu_spec") or "").startswith(sha)]

    a, b = side(base), side(cand)
    out = {"scenario": scenario, "runs": {"base": len(a), "cand": len(b)}, "metrics": {}}
    if a and b and {r["version"] for r in a} != {r["version"] for r in b}:
        out["refused"] = "the two sides ran different scenario versions"
        return out
    for m in sorted({k for r in a + b for k, v in r["metrics"].items() if v is not None}):
        va = [r["metrics"][m] for r in a if r["metrics"].get(m) is not None]
        vb = [r["metrics"][m] for r in b if r["metrics"].get(m) is not None]
        if not va or not vb:
            continue
        spread = max(max(va) - min(va), max(vb) - min(vb))
        ma, mb = statistics.median(va), statistics.median(vb)
        verdict = "no difference" if abs(mb - ma) <= spread else ("lower" if mb < ma else "higher")
        out["metrics"][m] = {"base": ma, "cand": mb, "spread": spread, "cand_is": verdict}
    return out
