"""A depends_on cycle between live spec entries is unsound (Andrey, 11-29).
Units are 1:1 with spec entries, so such a cycle is a set of work units each
waiting on the next: before this, nothing caught it until a person pressed
Ship and the whole emission was refused. Spec only: architecture cycles
order nothing (two exist on the node, in mu-spec and porchlight-v2)."""

from __future__ import annotations

from mu_spec import service
from mu_spec.gates import DEPENDENCY_CYCLE, admission_gates
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse


def _e(ident, derives="", deps=""):
    return Entry(id=parse(ident), derives_from=tuple(parse(d) for d in derives.split()),
                 depends_on=tuple(parse(d) for d in deps.split()), title=ident)


def _cycles(graph):
    return [f for f in admission_gates(graph) if f.kind == DEPENDENCY_CYCLE]


def _base():
    return [_e("I-01"), _e("B-01", "I-01"), _e("A-01", "B-01"), _e("A-02", "B-01")]


def test_a_spec_cycle_is_one_blocking_finding_naming_every_member():
    g = Graph(_base() + [_e("S-01", "A-01", "S-03"), _e("S-02", "A-01", "S-01"),
                         _e("S-03", "A-01", "S-02"), _e("S-04", "A-01", "S-01")])
    [found] = _cycles(g)
    assert str(found.id) == "S-01"
    assert all(i in found.detail for i in ("S-01", "S-02", "S-03")) and "S-04" not in found.detail
    assert DEPENDENCY_CYCLE in service._BLOCKING


def test_an_architecture_cycle_is_not_a_finding():
    g = Graph([_e("I-01"), _e("B-01", "I-01"), _e("A-01", "B-01", "A-02"),
               _e("A-02", "B-01", "A-01")])
    assert _cycles(g) == []


def test_an_edge_to_a_retired_entry_closes_no_cycle():
    """S-02 still names S-01, which S-03 superseded: that is bad_dependency's
    finding, and the live graph has no loop."""
    sup = Entry(id=parse("S-03"), derives_from=(parse("A-01"),),
                depends_on=(parse("S-02"),), supersedes=parse("S-01"), title="S-03")
    g = Graph(_base() + [_e("S-01", "A-01", "S-02"), _e("S-02", "A-01", "S-01"), sup])
    assert _cycles(g) == []
