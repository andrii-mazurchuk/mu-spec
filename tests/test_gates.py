from __future__ import annotations

from mu_spec.gates import (
    BAD_DEPENDENCY,
    ORPHAN,
    STRANDED,
    UNSERVED,
    UNTESTED,
    admission_gates,
)
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse


def _entry(ident: str, derives_from: str = "", **kw) -> Entry:
    return Entry(
        id=parse(ident),
        derives_from=tuple(parse(d) for d in derives_from.split() if d),
        body=f"# {ident} title\n",
        **kw,
    )


def _kinds(findings):
    return sorted((f.kind, str(f.id)) for f in findings)


# -- a clean graph ----------------------------------------------------------


def test_a_well_formed_graph_produces_no_findings():
    """A complete graph now reaches a test, not just spec. A spec entry with
    no scenario is a contract nothing can falsify, which is a completeness
    finding like any other."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _entry("A-01", "B-01"),
            _entry("S-01", "A-01"),
            _entry("T-01", "S-01"),
        ]
    )
    assert admission_gates(graph) == []


def test_intent_entries_are_never_orphans():
    """Intent is the top layer -- it derives from nothing by definition, and
    flagging it would make every graph permanently red. B-01 is reported
    unserved here, which is a completeness finding, not a soundness one:
    nothing has been derived from it yet."""
    graph = Graph([_entry("I-01"), _entry("B-01", "I-01")])
    assert [f for f in admission_gates(graph) if f.kind == ORPHAN] == []


def test_spec_entries_are_never_unserved():
    """Spec is the bottom layer of this graph; what serves it is code, which
    is tracked by module backlinks rather than by entries here."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _entry("A-01", "B-01"),
            _entry("S-01", "A-01"),
            _entry("T-01", "S-01"),
        ]
    )
    assert admission_gates(graph) == []


# -- orphans: something below tracing to nothing above ----------------------


def test_an_entry_with_no_derives_from_is_an_orphan():
    graph = Graph([_entry("I-01"), _entry("B-01")])
    assert _kinds(admission_gates(graph)) == [
        (ORPHAN, "B-01"),
        (UNSERVED, "B-01"),
        (UNSERVED, "I-01"),
    ]


def test_an_entry_deriving_from_a_missing_identifier_is_an_orphan():
    """A dangling edge is exactly as broken as no edge at all, and much
    easier to miss by eye."""
    graph = Graph([_entry("I-01"), _entry("B-01", "I-99")])
    findings = [f for f in admission_gates(graph) if f.kind == ORPHAN]
    assert [str(f.id) for f in findings] == ["B-01"]
    assert "I-99" in findings[0].detail


def test_an_entry_deriving_downward_is_an_orphan():
    """Derives-from must run toward intent. An architecture entry claiming to
    derive from a spec entry has the pipeline upside down."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _entry("A-01", "S-01"),
            _entry("S-01", "A-01"),
        ]
    )
    findings = [f for f in admission_gates(graph) if f.kind == ORPHAN]
    assert [str(f.id) for f in findings] == ["A-01"]
    assert "directly above" in findings[0].detail


def test_an_entry_deriving_sideways_within_its_own_layer_is_an_orphan():
    graph = Graph([_entry("I-01"), _entry("B-01", "I-01"), _entry("B-02", "B-01")])
    findings = [f for f in admission_gates(graph) if f.kind == ORPHAN]
    assert [str(f.id) for f in findings] == ["B-02"]


def test_one_valid_parent_is_enough_but_a_bad_edge_is_still_reported():
    """An entry with a good parent and a dangling one is not an orphan -- it
    traces to something above -- but the dangling edge is still a defect
    someone has to fix, so it must not vanish."""
    graph = Graph([_entry("I-01"), _entry("B-01", "I-01 I-99")])
    findings = [f for f in admission_gates(graph) if f.kind == ORPHAN]
    assert [str(f.id) for f in findings] == ["B-01"]


# -- unserved: something above with nothing below ---------------------------


def test_an_entry_nothing_derives_from_is_unserved():
    """A requirement no lower layer serves is a requirement nobody built."""
    graph = Graph([_entry("I-01"), _entry("I-02"), _entry("B-01", "I-01")])
    findings = [f for f in admission_gates(graph) if f.kind == UNSERVED]
    # I-02 has nothing under it at all; B-01 has not been carried down to
    # architecture yet. Both are real outstanding work.
    assert [str(f.id) for f in findings] == ["I-02", "B-01"]


def test_serving_must_come_from_the_adjacent_layer():
    """A spec entry cannot serve intent directly. The edge is illegal, so the
    spec entry is an orphan and the intent entry is still unserved -- there is
    no way to satisfy a requirement by jumping the layers that explain how."""
    graph = Graph([_entry("I-01"), _entry("S-01", "I-01")])
    assert _kinds(admission_gates(graph)) == [
        (ORPHAN, "S-01"),
        (UNSERVED, "I-01"),
        (UNTESTED, "S-01"),
    ]


# -- superseded entries do not participate ----------------------------------


def test_a_superseded_entry_is_not_reported_as_unserved():
    """It is retired, not unmet. Reporting it would make every amendment
    permanently dirty the gate."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _entry("B-02", "I-01", supersedes=parse("B-01")),
        ]
    )
    unserved_ids = [str(f.id) for f in admission_gates(graph) if f.kind == UNSERVED]
    assert "B-01" not in unserved_ids
    assert unserved_ids == ["B-02"]


def test_deriving_from_a_superseded_entry_is_stranded_not_orphaned():
    """The replacement carries the identifier that should be referenced, so
    an edge left pointing at the retired one is a stale reference -- the
    exact rot the append-only rule exists to make visible.

    It is reported as its own kind because it is not the same event as a
    broken reference. Nothing here is malformed: a correction landed and has
    not been carried down yet, which is the ordinary course of one. It still
    blocks, and the finding names the successor, so the remedy travels with
    the complaint."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _entry("B-02", "I-01", supersedes=parse("B-01")),
            _entry("A-01", "B-01"),
        ]
    )
    findings = admission_gates(graph)
    stranded = [f for f in findings if f.kind == STRANDED]
    assert [str(f.id) for f in stranded] == ["A-01"]
    assert "B-02" in stranded[0].detail, "the successor is not named"
    assert not [f for f in findings if f.kind == ORPHAN]


def test_a_real_defect_alongside_a_retirement_outranks_it():
    """Stranded means retirement is the WHOLE story. An entry that also
    holds a dangling or sideways reference has a defect of its own, and
    filing it as stale would put a broken edge on the to-be-re-derived pile
    instead of the to-be-fixed one."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _entry("B-02", "I-01", supersedes=parse("B-01")),
            _entry("A-01", "B-01 B-99"),
        ]
    )
    findings = admission_gates(graph)
    kinds = [f.kind for f in findings
             if f.id == parse("A-01") and f.kind in (ORPHAN, STRANDED)]
    assert kinds == [ORPHAN]
    detail = next(f for f in findings if f.id == parse("A-01")).detail
    assert "B-99" in detail and "superseded" in detail, (
        "both objections must survive into the one finding"
    )


# -- reporting shape --------------------------------------------------------


def test_findings_are_sorted_in_spine_order():
    """The human sees only failures, so the list is the entire report. Spine
    order means it reads top-down like the graph does."""
    graph = Graph([_entry("S-01"), _entry("B-01")])
    assert _kinds(admission_gates(graph)) == [
        (ORPHAN, "B-01"),
        (ORPHAN, "S-01"),
        (UNSERVED, "B-01"),
        (UNTESTED, "S-01"),
    ]
    assert [str(f.id) for f in admission_gates(graph)] == [
        "B-01",
        "B-01",
        "S-01",
        "S-01",
    ]


# -- same-layer dependency edges --------------------------------------------


def _dep(ident: str, derives_from: str = "", depends_on: str = "") -> Entry:
    return Entry(
        id=parse(ident),
        derives_from=tuple(parse(d) for d in derives_from.split() if d),
        depends_on=tuple(parse(d) for d in depends_on.split() if d),
        title=ident,
    )


def test_a_valid_same_layer_dependency_is_clean():
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _dep("A-01", "B-01"),
            _dep("A-02", "B-01", depends_on="A-01"),
            _entry("S-01", "A-01"),
            _entry("S-02", "A-02"),
            _entry("T-01", "S-01"),
            _entry("T-02", "S-02"),
        ]
    )
    assert admission_gates(graph) == []


def test_depending_on_another_layer_is_a_bad_dependency():
    """depends_on is horizontal by definition. An architecture entry that
    depends on a behaviour entry is claiming a derivation, and it should have
    said so with derives_from where the orphan gate can see it."""
    graph = Graph([_entry("I-01"), _entry("B-01", "I-01"), _dep("A-01", "B-01", "B-01")])
    findings = [f for f in admission_gates(graph) if f.kind == BAD_DEPENDENCY]
    assert [str(f.id) for f in findings] == ["A-01"]
    assert "same layer" in findings[0].detail


def test_depending_on_something_that_does_not_exist_is_a_bad_dependency():
    graph = Graph([_entry("I-01"), _entry("B-01", "I-01"), _dep("A-01", "B-01", "A-99")])
    findings = [f for f in admission_gates(graph) if f.kind == BAD_DEPENDENCY]
    assert "does not exist" in findings[0].detail


def test_depending_on_a_superseded_entry_is_a_bad_dependency():
    """The consumer is holding the old meaning. This is exactly the case the
    horizontal edge exists to make visible."""
    graph = Graph(
        [
            _entry("I-01"),
            _entry("B-01", "I-01"),
            _dep("A-01", "B-01"),
            _dep("A-02", "B-01", depends_on="A-01"),
            _dep("A-03", "B-01"),
        ]
        + [Entry(id=parse("A-04"), derives_from=(parse("B-01"),), title="x", supersedes=parse("A-01"))]
    )
    findings = [f for f in admission_gates(graph) if f.kind == BAD_DEPENDENCY]
    assert [str(f.id) for f in findings] == ["A-02"]
    assert "superseded" in findings[0].detail


def test_an_entry_depending_on_itself_is_a_bad_dependency():
    graph = Graph([_entry("I-01"), _entry("B-01", "I-01"), _dep("A-01", "B-01", "A-01")])
    findings = [f for f in admission_gates(graph) if f.kind == BAD_DEPENDENCY]
    assert "itself" in findings[0].detail


# -- a spec id named in prose with no edge to it: reported, never blocking --


def test_a_spec_id_in_prose_with_no_edge_is_reported():
    from mu_spec.gates import UNLINKED_MENTION

    graph = Graph([
        _entry("I-01"), _entry("B-01", "I-01"), _entry("A-01", "B-01"),
        _entry("S-01", "A-01"), _entry("T-01", "S-01"), _entry("T-02", "S-02"),
        Entry(id=parse("S-02"), derives_from=(parse("A-01"),),
              depends_on=(parse("S-01"),),
              body="Calls `load` (S-01) and `save` (S-03); see A-01."),
        _entry("S-03", "A-01"), _entry("T-03", "S-03"),
    ])
    found = [f for f in admission_gates(graph) if f.kind == UNLINKED_MENTION]
    assert [(str(f.id), f.detail.split(" ")[1]) for f in found] == [("S-02", "S-03")]


def test_edges_supersession_and_provenance_never_count_as_unlinked():
    from mu_spec.gates import UNLINKED_MENTION

    graph = Graph([
        _entry("I-01"), _entry("B-01", "I-01"), _entry("A-01", "B-01"),
        _entry("S-01", "A-01"), _entry("T-01", "S-01"),
        Entry(id=parse("S-02"), derives_from=(parse("A-01"),), body="old"),
        Entry(id=parse("S-04"), derives_from=(parse("A-01"),), supersedes=parse("S-02"),
              depends_on=(parse("S-01"),),
              body="S-04 uses S-01 and replaces S-02.\n\n"
                   "*(Supersedes S-02, which depended on S-09. Raised as iss-0003.)*"),
        _entry("T-04", "S-04"),
    ])
    assert not [f for f in admission_gates(graph) if f.kind == UNLINKED_MENTION]


def test_an_unlinked_mention_never_blocks():
    """A report, never a refusal (D3): proxies do not gate."""
    from mu_spec import service
    from mu_spec.gates import UNLINKED_MENTION

    assert UNLINKED_MENTION not in service._BLOCKING

def test_a_live_entry_still_citing_a_retired_id_is_reported_with_its_successor():
    from mu_spec import service
    from mu_spec.gates import RETIRED_MENTION

    graph = Graph([
        _entry("I-01"), _entry("B-01", "I-01"), _entry("A-01", "B-01"),
        Entry(id=parse("S-01"), derives_from=(parse("A-01"),), body="old"),
        Entry(id=parse("S-02"), derives_from=(parse("A-01"),), supersedes=parse("S-01"),
              body="new\n\n*(Supersedes S-01, verbatim.)*"),
        Entry(id=parse("S-03"), derives_from=(parse("A-01"),), body="Calls S-01's `load`."),
        _entry("T-02", "S-02"), _entry("T-03", "S-03"),
    ])
    found = [(str(f.id), f.detail) for f in admission_gates(graph) if f.kind == RETIRED_MENTION]
    assert found == [("S-03", "cites retired S-01 (now S-02) in its body")]
    assert RETIRED_MENTION not in service._BLOCKING


def test_a_retired_mention_is_cosmetic_and_does_not_cost_complete():
    """Andrey 11-14: a session clearing these re-issued 108 of 121 spec
    entries. Ship renders the citation `S-02 (was S-01)` already."""
    from mu_spec import service
    from mu_spec.storage import Manifest

    graph = Graph([
        _entry("I-01"), _entry("B-01", "I-01"), _entry("A-01", "B-01"),
        Entry(id=parse("S-01"), derives_from=(parse("A-01"),), body="old"),
        Entry(id=parse("S-02"), derives_from=(parse("A-01"),), supersedes=parse("S-01"), body="new"),
        Entry(id=parse("S-03"), derives_from=(parse("A-01"),), body="Calls S-01's `load`."),
        _entry("T-02", "S-02"), _entry("T-03", "S-03"),
    ])
    manifest = Manifest(project="m", modules={"a.py": {parse("S-02"), parse("S-03")}})
    report = service._gate_report(graph, manifest)
    assert "retired_mention" in {c["kind"] for c in report["cosmetic"]}
    assert "retired_mention" not in {f["kind"] for f in report["findings"]}


def test_an_unlinked_mention_is_cosmetic_too():
    """Andrey 11-15: prose naming an id with no edge to it. Reported, never a
    reason a project is incomplete."""
    from mu_spec import service

    assert "unlinked_mention" in {k for k in service.COSMETIC}


def test_every_kind_has_remedy():
    """MS-40 (G-Q2): every finding kind, entry or slice, names its remedy --
    even with an empty detail; a stranded one names the successor."""
    from mu_spec import gates as g, slice_gates as sg
    from mu_spec.gates import remedy

    every = {g.ORPHAN, g.UNSERVED, g.BAD_DEPENDENCY, g.DEPENDENCY_CYCLE, g.UNTESTED,
             g.STRANDED, g.BAD_IMPORT, g.NO_IMPORTS_LINE, g.MISSING_SECTION, g.IMPORTS_ID,
             g.TWO_SUCCESSORS, g.UNLINKED_MENTION, g.RETIRED_MENTION, g.UNDEFINED_NAME,
             g.UNKNOWN_MEMBER, sg.OVERLAPPING_MEMBERSHIP, sg.BAD_MODULE_IMPORT,
             sg.SPLIT_OWNERSHIP, sg.UNDECLARED_PATH, sg.NO_MODULE, sg.SWEEP_COLLISION,
             sg.UNDECLARED_TEST_PATH}
    assert every <= set(g.ALL_KINDS)
    for kind in g.ALL_KINDS:
        assert remedy(kind, ""), kind
    assert "S-02" in remedy("stranded", "S-01 is superseded by S-02")
    assert remedy("bad_import", "imports X from S-01 but does not depend on it -- add S-01 to depends_on") \
        == "add S-01 to depends_on"


def test_gate_rows_carry_remedy(tmp_path):
    from mu_spec.service import check_gates
    from mu_spec.storage import ProjectStore
    from test_server import seed

    store, prompts = ProjectStore(tmp_path / "projects"), tmp_path / "prompts"
    prompts.mkdir()
    seed(store, prompts)
    report = check_gates(store, "m")
    rows = report["findings"] + report["cosmetic"] + report["slice_findings"]
    assert rows and all(r.get("remedy") for r in rows)


def test_dependent_on_retired_is_stranded_via_depends_on():
    """MS-31 (C-Q6, G-Q3; item 10 default: old entries keep their label).
    A new entry depending on a retired one is stranded, not malformed; an
    entry written before the rule keeps `bad_dependency`."""
    from mu_spec.gates import STRAND_EPOCH, STRANDED, bad_dependencies

    base = [_entry("I-01"), _entry("B-01", "I-01"), _entry("A-01", "B-01"),
            _entry("S-01", "A-01"), _entry("S-02", "A-01", supersedes=parse("S-01"))]
    new = _entry("S-03", "A-01", depends_on=(parse("S-01"),), rules=STRAND_EPOCH)
    old = _entry("S-04", "A-01", depends_on=(parse("S-01"),))
    found = bad_dependencies(Graph([*base, new, old]))
    assert _kinds(found) == [("bad_dependency", "S-04"), (STRANDED, "S-03")]
    detail = next(f.detail for f in found if str(f.id) == "S-03")
    assert "S-01 is superseded by S-02" in detail and "via depends_on" in detail
    # Anything else wrong with the edges outranks it, as orphans() does.
    mixed = _entry("S-05", "A-01", depends_on=(parse("S-01"), parse("S-99")), rules=STRAND_EPOCH)
    assert _kinds(bad_dependencies(Graph([*base, mixed]))) == [("bad_dependency", "S-05")]