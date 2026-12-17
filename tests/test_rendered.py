"""MS-04: one header shape, and the facts mu-spec renders on read (R-Q19,
E-Q10..E-Q12)."""

from __future__ import annotations

from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse
from mu_spec.service import _header, _rendered
from mu_spec.storage import Manifest, Slice

I1 = Entry(id=parse("I-01"), title="buyers buy", body="long body")
S1 = Entry(id=parse("S-01"), title="old", derives_from=(parse("A-01"),))
S2 = Entry(id=parse("S-02"), title="new", derives_from=(parse("A-01"),),
           depends_on=(parse("S-03"),), supersedes=parse("S-01"))
T1 = Entry(id=parse("T-01"), title="pays", derives_from=(parse("S-02"),))


def manifest(**modules):
    m = Manifest(project="m", slices={"pay": Slice(name="pay", members={parse("S-02")})})
    m.modules = {path: {parse(i) for i in ids} for path, ids in modules.items()}
    return m


def test_header_shape_fields():
    graph = Graph([I1, S1, S2])
    m = manifest()
    assert _header(S2, graph, m) == {
        "id": "S-02", "title": "new", "slice": "pay", "layer": "spec",
        "derives_from": ["A-01"], "depends_on": ["S-03"],
    }
    assert _header(S1, graph, m)["superseded_by"] == "S-02"
    assert "body" not in _header(I1, graph, m)


def test_t_file_from_module_map():
    m = manifest(**{"tests/test_pay.py": ["T-01"], "pay.py": ["S-02"]})
    assert _rendered(T1, m) == {"imports": [], "file": "tests/test_pay.py"}
    assert _rendered(S2, m) == {"imports": [], "modules": ["pay.py"]}


def test_t_file_unassigned():
    assert _rendered(T1, manifest())["file"] == "unassigned"
    assert _rendered(S2, manifest())["modules"] == []
    assert _rendered(I1, manifest()) == {"imports": []}
