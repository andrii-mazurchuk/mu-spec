"""MS-10: the stranded set, the outdated cone below it, and `ready`
(R-Q3, R-Q9, D6). Computed on read; never blocks."""

from __future__ import annotations

from mu_spec.gates import change_state
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse


def e(ident, derives=(), depends=(), supersedes=None):
    return Entry(
        id=parse(ident),
        title=ident,
        derives_from=tuple(parse(d) for d in derives),
        depends_on=tuple(parse(d) for d in depends),
        supersedes=parse(supersedes) if supersedes else None,
    )


def graph(*entries):
    """A-01 is retired by A-02; each test adds what hangs below."""
    return Graph([e("I-01"), e("B-01", ["I-01"]),
                  e("A-01", ["B-01"]), e("A-02", ["B-01"], supersedes="A-01"),
                  *entries])


def test_stranded_names_retired_and_live_head():
    state = change_state(graph(e("S-01", ["A-01"])))
    assert state["stranded"] == {
        "S-01": {"stranded_by": {"A-01": "A-02"}, "ready": True}}
    assert state["outdated"] == {}


def test_live_head_follows_a_chain():
    g = graph(e("A-03", ["B-01"], supersedes="A-02"), e("S-01", ["A-01"]))
    assert change_state(g)["stranded"]["S-01"]["stranded_by"] == {"A-01": "A-03"}


def test_a_depends_on_edge_to_a_retired_id_strands():
    g = graph(e("S-01", ["A-02"]), e("S-02", ["A-02"], supersedes="S-01"),
              e("S-03", ["A-02"], ["S-01"]))
    assert change_state(g)["stranded"]["S-03"]["stranded_by"] == {"S-01": "S-02"}


def test_outdated_cone_below_stranded():
    g = graph(e("S-01", ["A-01"]), e("T-01", ["S-01"]),
              e("S-02", ["A-02"], ["S-01"]), e("T-02", ["S-02"]))
    out = change_state(g)["outdated"]
    assert out == {
        "T-01": {"root": "S-01", "via": "S-01"},
        "S-02": {"root": "S-01", "via": "S-01"},
        "T-02": {"root": "S-01", "via": "S-02"},
    }


def test_ready_false_under_stranded_parent():
    # B-02 retires B-01, stranding A-02 (nothing stranded above it: ready).
    # S-01 is stranded by retired A-01, and also depends on S-09, which sits
    # in A-02's cone -- so a stranded entry lies above S-01: not ready.
    g = graph(e("B-02", ["I-01"], supersedes="B-01"),
              e("S-09", ["A-02"]), e("S-01", ["A-01"], ["S-09"]))
    stranded = change_state(g)["stranded"]
    assert stranded["A-02"]["ready"] is True
    assert stranded["S-01"]["ready"] is False
    assert "S-09" in change_state(g)["outdated"]


def test_an_untouched_graph_has_no_change_state():
    g = Graph([e("I-01"), e("B-01", ["I-01"])])
    assert change_state(g) == {"stranded": {}, "outdated": {}}


def test_ready_on_stranded_finding():
    from mu_spec.service import _compute_gate_report
    from mu_spec.storage import Manifest

    g = graph(e("B-02", ["I-01"], supersedes="B-01"),
              e("S-09", ["A-02"]), e("S-01", ["A-01"], ["S-09"]))
    report = _compute_gate_report(g, Manifest(project="m"))
    ready = {f["id"]: f["ready"] for f in report["findings"] if f["kind"] == "stranded"}
    assert ready == {"A-02": True, "S-01": False}
    assert all("ready" not in f for f in report["findings"] if f["kind"] != "stranded")
