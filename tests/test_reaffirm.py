"""MS-38: reaffirm (C-Q5, D4). A stranded entry whose content still holds
is written again: same body, title, purpose, slice and epoch, edges moved
to the live heads. Identical body, so it preserves (MS-30) and the cascade
stops there. One transaction; normal gates; caps do not apply."""

from __future__ import annotations

import json

from mu_spec import lifecycle as lc
from mu_spec.identifiers import parse
from mu_spec.lifecycle import Lifecycle
from test_server import call, comply, prompts, seed, store  # noqa: F401  (fixtures)


def amend(store, prompts, cite, *entries, **top):
    return call(store, prompts, "POST", "/projects/m/amendments",
                {"in_response_to": cite, "entries": [comply(e) for e in entries], **top})


def reaffirm(store, prompts, *ids, **top):
    return call(store, prompts, "POST", "/projects/m/reaffirm", {"entries": list(ids), **top})


def _strand(store, prompts):
    """S-01 and S-02 under A-01, T-01 judging S-01; A-01 replaced with a new
    body, so S-01 and S-02 are stranded."""
    mid = seed(store, prompts)
    amend(store, prompts, mid, {"layer": "S", "title": "second", "derives_from": ["A-01"]},
          slice="listings")
    amend(store, prompts, mid, {"layer": "T", "title": "judges S-01", "derives_from": ["S-01"]})
    _, out = amend(store, prompts, mid, {"layer": "A", "title": "index v2", "derives_from": ["B-01"],
                                         "supersedes": "A-01", "body": "Decision: v2."},
                   slice="listings")
    return mid, out["created"][0]


def test_reaffirm_stops_cascade(store, prompts):
    _, a2 = _strand(store, prompts)
    status, out = reaffirm(store, prompts, "S-01")
    assert status == 200 and out["admitted"], out
    (new,) = out["created"]
    graph = store.load_graph("m")
    old, again = graph.get(parse("S-01")), graph.get(parse(new))
    assert (again.body, again.title, again.rules) == (old.body, old.title, old.rules)
    assert again.derives_from == (parse(a2),) and again.preserves_interface is True
    # T-01 now reads S-01 as the reaffirmed entry: carried, not stranded.
    assert graph.get(parse("T-01")).derives_from == (parse(new),)
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    stranded = {f["id"] for f in gates["findings"] if f["kind"] == "stranded"}
    assert "T-01" not in stranded and new not in stranded
    (event,) = Lifecycle(store.events_path()).list(kind=lc.REAFFIRM)
    assert event.refs == (new,) and event.facts["reaffirmed"] == ["S-01"]


def test_reaffirm_refuses_not_stranded(store, prompts):
    _strand(store, prompts)
    status, out = reaffirm(store, prompts, "B-01")
    assert status == 400 and "not stranded" in out["error"]


def test_reaffirm_list_one_transaction(store, prompts):
    _strand(store, prompts)
    before = len(store.load_all("m"))
    status, out = reaffirm(store, prompts, "S-01", "B-01")
    assert status == 400 and len(store.load_all("m")) == before  # nothing written
    status, out = reaffirm(store, prompts, "S-01", "S-02")
    assert status == 200 and len(out["created"]) == 2


def test_reaffirm_over_cap_grandfathered(store, prompts):
    """An epoch-1 entry over today's hard cap is reaffirmed as it is."""
    mid = seed(store, prompts)
    path = next(p for p in (store._root / "m").rglob("*.jsonl")
                if '"id": "S-01"' in p.read_text(encoding="utf-8"))
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["id"] == "S-01":
            rec["body"] = "y" * 30_000
            rec.pop("rules", None)
        lines.append(json.dumps(rec))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    status, out = amend(store, prompts, mid, {"layer": "A", "title": "index v2", "derives_from": ["B-01"],
                                              "supersedes": "A-01", "body": "Decision: v2."},
                        slice="listings")
    assert status == 200, out
    status, out = reaffirm(store, prompts, "S-01")
    assert status == 200 and out["admitted"], out
    again = next(e for e in store.load_all("m") if str(e.id) == out["created"][0])
    assert len(again.body) == 30_000 and again.rules == 1
