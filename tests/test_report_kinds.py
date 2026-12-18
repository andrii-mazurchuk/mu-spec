"""The report-only kinds (D3): M4 undefined names, M5 same-wave edges, M6
unknown members, M7 sweep collisions, M10 specs with no module (M9 was
dropped). Every one REPORTS; none may ever refuse."""

from __future__ import annotations

from mu_spec import service
from mu_spec.body import legacy_imports
from mu_spec.gates import (
    UNDEFINED_NAME,
    UNKNOWN_MEMBER,
    undefined_names,
    unknown_members,
)
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse
from mu_spec.slice_gates import (
    NO_MODULE,
    SWEEP_COLLISION,
    UNDECLARED_TEST_PATH,
    no_module,
    sweep_collisions,
    undeclared_test_paths,
)
from mu_spec.storage import Manifest, Slice
from mu_spec.waves import SAME_WAVE_EDGE, same_wave_edges

from test_server import call, comply, prompts, register_slice, seed, store  # noqa: F401


def _e(ident, body="", depends_on="", derives="A-01"):
    return Entry(
        id=parse(ident),
        derives_from=(parse(derives),) if derives else (),
        depends_on=tuple(parse(d) for d in depends_on.split()),
        title=ident,
        body=body,
    )


def _manifest(modules=None, **slices):
    return Manifest(
        project="m",
        slices={n: Slice(name=n, members={parse(i) for i in ids.split()})
                for n, ids in slices.items()},
        modules={p: {parse(i) for i in ids.split()} for p, ids in (modules or {}).items()},
    )


def _ids(findings, kind):
    return sorted(str(f.id) for f in findings if f.kind == kind)


def _code(text):
    return f"```python\n{text}\n```"


NEW_KINDS = (UNDEFINED_NAME, UNKNOWN_MEMBER, NO_MODULE, SWEEP_COLLISION, SAME_WAVE_EDGE,
             UNDECLARED_TEST_PATH)


# -- undeclared_test_path (10-28) --------------------------------------------


def _t(ident, body):
    return _e(ident, body, derives="S-01")


_TEST_MODULES = {"pkg/a.py": "S-01", "tests/test_a.py": "T-01"}


def test_a_t_naming_an_undeclared_file_is_reported():
    g = Graph([_e("S-01"), _t("T-01", "Reads `tests/fixtures/run.toml` and `pkg/b.py`.")])
    found = undeclared_test_paths(_manifest(_TEST_MODULES), g)
    assert _ids(found, UNDECLARED_TEST_PATH) == ["T-01"]
    assert "tests/fixtures/run.toml" in found[0].detail
    # Under a code root: no test unit writes there, so it is no gap in one (11-28).
    assert "pkg/b.py" not in found[0].detail


def test_a_code_path_inside_a_test_body_is_data_not_a_gap():
    """mu-spec's T-65 places a fixture at a module path inside a tmp copy, and
    T-174 carries a path as a URL value. Both blocked auto_ship (11-27)."""
    t65 = ("File: tests/test_sweep_source.py, `test_sweep_rules_per_name`\n"
           "Arrange: a copy of the package source in tmp_path.\n"
           "   - fail, at pkg/reads/fx.py: one case per FORBIDDEN_EVERYWHERE member")
    t174 = ('File: tests/test_a.py, `address`\n'
            'L = initialLocal({find: "needle", file: "pkg/x.py", list: "issues"}).')
    g = Graph([_e("S-01"), _t("T-01", t65), _t("T-02", t174)])
    m = _manifest({**_TEST_MODULES, "tests/test_sweep_source.py": "T-01"})
    assert undeclared_test_paths(m, g) == []


def test_a_declared_file_or_a_declared_file_under_a_named_directory_is_not():
    g = Graph([_e("S-01"), _t("T-01", "Loads `tests/fixtures/study/*.toml` and "
                                      "`tests/test_a.py`; never `tests/gone.py`.")])
    m = _manifest({**_TEST_MODULES, "tests/fixtures/study/a.toml": "T-01"})
    assert undeclared_test_paths(m, g) == []


def test_an_undeclared_directory_is_reported_and_outside_the_roots_is_not():
    g = Graph([_e("S-01"), _t("T-01", "Loads `tests/fixtures/study/*.toml`, "
                                      "`docs/x.md` and `/tmp/out.json`.")])
    found = undeclared_test_paths(_manifest(_TEST_MODULES), g)
    assert [f.detail.split(",")[0] for f in found] == ["names tests/fixtures/study/"]


def test_an_undeclared_test_path_reports_through_check_gates_and_stays_sound():
    g = Graph([_e("I-01", derives=""), _e("B-01", derives="I-01"), _e("A-01", derives="B-01"),
               _e("S-01"), _t("T-01", "`tests/fx/a.json`")])
    report = service._gate_report(g, _manifest(_TEST_MODULES))
    assert [f["kind"] for f in report["findings"]] == [UNDECLARED_TEST_PATH]
    assert report["sound"] is True


def test_no_new_kind_ever_blocks():
    assert not set(NEW_KINDS) & set(service._BLOCKING)


# -- M4 ----------------------------------------------------------------------


def test_a_type_no_live_entry_defines_is_reported():
    g = Graph([
        _e("S-01", _code("class Statement:\n    verdict: str")),
        _e("S-02", _code("FIGURES: Mapping[str, Callable[[Analysis], Statement]]\n"
                         "def regenerate(analysis: Analysis, out: Path) -> None: ...")),
    ])
    found = undefined_names(g)
    assert _ids(found, UNDEFINED_NAME) == ["S-02"]
    detail = found[0].detail
    assert "`Analysis`" in detail and "Statement" not in detail
    # stdlib and typing names are not this project's to define
    assert "Mapping" not in detail and "Path" not in detail


def test_parameters_aliases_and_local_assignments_are_not_references():
    g = Graph([_e("S-02", _code("def execute(): ...")),
               _e("S-01", "Imports `execute` as `step_run` (S-02).\n\n"
                  + _code("Scalar = str | int\n"
                          "def fuse(xa, Pa, xb, Pb) -> Scalar: ...\n"
                          "def sigma(x) -> tuple[pts, Wm, Wc]: ...\n"
                          "step_run(1)"))])
    assert undefined_names(g, read=lambda e: legacy_imports(e.body) or None) == []


def test_an_imported_name_nobody_defines_is_reported():
    g = Graph([
        _e("S-01", _code("def record(x): ...")),
        _e("S-02", "Imports: S-01 record, record_event", "S-01"),
    ])
    found = undefined_names(g)
    assert _ids(found, UNDEFINED_NAME) == ["S-02"]
    assert "`record_event`" in found[0].detail and "`record`" not in found[0].detail


def test_an_imported_module_stem_is_not_an_undefined_name():
    g = Graph([
        _e("S-01", "Module: `pkg/model.py`.\n\n" + _code("def f(): ...")),
        _e("S-02", "Imports: S-01 model", "S-01"),
    ])
    assert undefined_names(g) == []


def test_names_in_strings_and_comments_are_not_references():
    g = Graph([_e("S-01", _code('x = "Analysis"  # Analysis lives elsewhere\n'
                                '"""Prediction is described here."""'))])
    assert undefined_names(g) == []


# -- M6 ----------------------------------------------------------------------


_CELL = _code("@dataclass(frozen=True)\nclass Cell:\n    rates: float\n    anchor: int\n\n"
              "    def dt(self) -> float: ...")


def test_reading_a_field_the_producer_does_not_declare_is_reported():
    g = Graph([
        _e("S-01", _CELL),
        _e("S-02", _code('ChannelSpec("command", "<f8", (cell.n_drones, 3))\n'
                         "x = cell.rates; y = cell.dt()"), "S-01"),
    ])
    found = unknown_members(g)
    assert _ids(found, UNKNOWN_MEMBER) == ["S-02"]
    assert "Cell.n_drones" in found[0].detail and "rates" not in found[0].detail
    assert "S-01" in found[0].detail


def test_a_class_with_an_unknown_base_is_never_judged():
    g = Graph([
        _e("S-01", _code("class Cell(Base):\n    rates: float")),
        _e("S-02", "`cell.n_drones`"),
    ])
    assert unknown_members(g) == []


def test_file_names_and_dunders_are_not_member_reads():
    g = Graph([
        _e("S-01", _code("class Plant:\n    t: float")),
        _e("S-02", "writes `plant.py`; `Plant.__post_init__` raises"),
    ])
    assert unknown_members(g) == []


# -- M10 ---------------------------------------------------------------------


def test_a_spec_no_module_implements_is_reported_once_modules_are_in_use():
    g = Graph([_e("S-01"), _e("S-02")])
    assert _ids(no_module(_manifest(listings="S-01 S-02"), g), NO_MODULE) == []
    m = _manifest({"pkg/a.py": "S-01"}, listings="S-01 S-02")
    found = no_module(m, g)
    assert _ids(found, NO_MODULE) == ["S-02"]
    assert "declare_module" in [f for f in found if f.kind == NO_MODULE][0].detail


# -- M7 ----------------------------------------------------------------------


_SWEEP = ("**Nothing outside this module may name a variant.** `tests/test_swarm.py` "
          "sweeps `pkg/` for the string literals in `VARIANT_NAMES`, allowlisting "
          "`pkg/control/variant.py`.\n\n" + _code("VARIANT_NAMES = ('direct', 'ekf')"))


def test_a_sibling_required_to_use_what_a_sweep_bans_is_reported_on_both():
    g = Graph([
        _e("S-01", _SWEEP),
        _e("S-02", _code("variant: str = setting(check=lambda v: v in VARIANT_NAMES)")),
        _e("S-03", _code("VARIANT = VARIANT_NAMES[0]")),
    ])
    m = _manifest({"pkg/control/variant.py": "S-01", "pkg/config/schema.py": "S-02",
                   "other/x.py": "S-03"}, listings="S-01 S-02 S-03")
    found = sweep_collisions(m, g)
    assert _ids(found, SWEEP_COLLISION) == ["S-01", "S-02"]
    detail = " | ".join(f.detail for f in found if f.kind == SWEEP_COLLISION)
    assert "VARIANT_NAMES" in detail and "pkg/config/schema.py" in detail


def test_an_allowlisted_file_or_a_prose_mention_is_no_collision():
    g = Graph([
        _e("S-01", _SWEEP),
        _e("S-02", "Imports `VARIANT_NAMES` (S-01) and holds no literal."),
        _e("S-03", _code("x = VARIANT_NAMES")),
    ])
    m = _manifest({"pkg/control/variant.py": "S-01 S-03", "pkg/config/schema.py": "S-02"},
                  listings="S-01 S-02 S-03")
    assert _ids(sweep_collisions(m, g), SWEEP_COLLISION) == []


# -- M5 ----------------------------------------------------------------------


def test_an_edge_between_two_slices_of_one_wave_is_reported():
    before = Graph([_e("S-01"), _e("S-02")])
    before_m = _manifest(a="S-01", b="S-02")
    after = Graph([_e("S-01"), _e("S-02"), _e("S-03", depends_on="S-02")])
    after_m = _manifest(a="S-01 S-03", b="S-02")
    found = same_wave_edges(before, before_m, after, after_m)
    assert _ids(found, SAME_WAVE_EDGE) == ["S-03"]
    assert "wave 0" in found[0].detail and "S-02" in found[0].detail


def test_an_edge_into_an_earlier_wave_is_the_ordinary_course():
    before = Graph([_e("S-01", depends_on="S-02"), _e("S-02")])
    before_m = _manifest(a="S-01", b="S-02")
    after = Graph([*before.entries(), _e("S-03", depends_on="S-02")])
    after_m = _manifest(a="S-01 S-03", b="S-02")
    assert same_wave_edges(before, before_m, after, after_m) == []


def test_a_slice_with_no_entries_yet_sits_in_wave_zero():
    before = Graph([_e("S-02")])
    before_m = _manifest(b="S-02")
    after = Graph([_e("S-02"), _e("S-03", depends_on="S-02")])
    after_m = _manifest(a="S-03", b="S-02")
    assert _ids(same_wave_edges(before, before_m, after, after_m), SAME_WAVE_EDGE) == ["S-03"]


def test_the_amendment_reports_a_same_wave_edge_and_admits_it(store, prompts):
    mid = seed(store, prompts)
    register_slice(store, "other")
    call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "other", "in_response_to": mid,
        "entries": [comply({"layer": "S", "title": "o", "derives_from": ["A-01"]})]})
    status, payload = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [comply({"layer": "S", "title": "n", "derives_from": ["A-01"],
                             "depends_on": ["S-02"]})]})
    assert status == 200 and payload["admitted"] is True
    assert [f["id"] for f in payload["same_wave_edges"]] == ["S-03"]
    assert payload["gates_delta"]["sound"] is True


# -- MS-15: summary, kinds, scope (R-Q5) ---------------------------------------


def _gates(store, prompts, qs=""):
    status, out = call(store, prompts, "GET", f"/projects/m/gates{qs}")
    assert status == 200, out
    return out


def _mixed(store, prompts):
    """A blocking orphan (B-01 retired under A-01's feet), a report-only
    `untested` S-01, and a cosmetic `unlinked_mention` in a body."""
    from test_server import _unsound

    mid = seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/amendments",
         {"in_response_to": mid, "slice": "listings", "entries": [
             comply({"layer": "S", "title": "mentions", "derives_from": ["A-01"],
                     "body": "Unlike S-01, this one sorts."})]})
    _unsound(store, prompts, mid)


def test_no_params_unchanged(store, prompts):
    _mixed(store, prompts)
    out = _gates(store, prompts)
    assert {"findings", "cosmetic", "slice_findings", "sound", "complete"} <= set(out)
    assert "counts" not in out


def test_summary_counts_report_only(store, prompts):
    _mixed(store, prompts)
    full = _gates(store, prompts)
    out = _gates(store, prompts, "?summary=true")
    blocking = [f for f in full["findings"] if f["kind"] in service._BLOCKING]
    assert blocking and out["findings"] == blocking
    rest = [f["kind"] for f in full["findings"] + full["cosmetic"]
            if f["kind"] not in service._BLOCKING]
    assert rest and out["counts"] == {k: rest.count(k) for k in set(rest)}
    assert out["cosmetic"] == []
    assert (out["sound"], out["complete"]) == (full["sound"], full["complete"])


def test_kinds_opt_in_full(store, prompts):
    _mixed(store, prompts)
    out = _gates(store, prompts, "?summary=true&kinds=untested,unlinked_mention")
    kinds = {f["kind"] for f in out["findings"] + out["cosmetic"]}
    assert {"untested", "unlinked_mention"} <= kinds
    assert "untested" not in out["counts"] and "unlinked_mention" not in out["counts"]
    only = _gates(store, prompts, "?kinds=untested")
    assert {f["kind"] for f in only["findings"]} == {"untested"} and only["cosmetic"] == []


def test_scope_slice_and_layer(store, prompts):
    _mixed(store, prompts)
    full = _gates(store, prompts)
    by_layer = _gates(store, prompts, "?scope=S")
    assert by_layer["findings"] and all(f["id"].startswith("S") for f in by_layer["findings"])
    assert by_layer["sound"] == full["sound"]  # verdicts stay project-wide
    graph, manifest = store.load_graph("m"), store.load_manifest("m")
    in_slice = _gates(store, prompts, "?scope=listings")
    assert all(manifest.slice_of(parse(f["id"])) == "listings" for f in in_slice["findings"])
    status, _ = call(store, prompts, "GET", "/projects/m/gates?scope=nowhere")
    assert status == 400
