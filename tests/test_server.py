from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from mu_spec import main as main_mod, service
from mu_spec.server import UNIT_NAME, handle, read_prompt
from mu_spec.storage import ProjectStore, Slice


def register_slice(store, name, project="m"):
    """Put a slice on the manifest directly, as test setup.

    An amendment no longer creates a slice by naming one -- a slice comes
    from ratifying a slicing or from splitting an existing slice. Tests that
    are about something else should not have to drive a ratification to get
    a slice to write into, and doing so would leave them exercising the
    proposal flow they are not testing.
    """
    manifest = store.load_manifest(project)
    manifest.slices.setdefault(name, Slice(name=name))
    store.save_manifest(project, manifest)


@pytest.fixture()
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


@pytest.fixture()
def prompts(tmp_path):
    d = tmp_path / "prompts"
    d.mkdir()
    (d / "default.md").write_text("# mu-spec\n\nwhat this unit is.\n", encoding="utf-8")
    return d


def call(store, prompts, method, path, body=None):
    status, content_type, raw = handle(
        method, path, store, prompts, body, now_fn=lambda: 1234.5
    )
    parsed = json.loads(raw) if content_type == "application/json" else raw
    return status, parsed


def post(store, prompts, kind, title, project="m", **kw):
    """Ask for something. The only way in from outside."""
    return call(
        store,
        prompts,
        "POST",
        "/inbox",
        {"type": kind, "title": title, "project": project, **kw},
    )


def legacy(store, prompts, kind, title, project="m", **kw):
    """A request of a type the door no longer takes for new posts (MS-50):
    correction, verification, comment, question. Stored corpora hold them,
    so they must still load, filter, be resolved and be cited -- this writes
    one the way the door used to, below the refusal."""
    from mu_spec.inbox import Inbox
    from mu_spec.lifecycle import Lifecycle

    return 201, service.record_request(
        Inbox(store.inbox_path()),
        {"type": kind, "title": title, "project": project, **kw},
        lambda: 1234.5,
        Lifecycle(store.events_path()),
    )


def seed(store, prompts):
    """A project with one intent entry, one behaviour serving it, one
    architecture, and one spec -- a complete vertical column, built the way
    the pipeline actually builds it: a request, then amendments citing it.

    An amendment can no longer bring a slice into existence by naming one,
    so the fixture registers `listings` first. It does that straight on the
    manifest rather than through proposal-and-ratify: this is setup, and
    driving the ratification flow here would make every test that exercises
    that flow start from a project that had already been through it.
    A test needing another slice calls `register_slice`.
    """
    _, msg = post(store, prompts, "initiate", "a marketplace", project="m")
    mid = msg["message_id"]
    call(store, prompts, "POST", "/projects", {"project": "m", "in_response_to": mid})
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "in_response_to": mid,
            "entries": [{"layer": "I", "title": "Buyers can find sellers"}],
        },
    )
    register_slice(store, "listings")
    for layer, title, parent in (
        ("B", "A buyer can search listings", "I-01"),
        ("A", "Search runs through an index", "B-01"),
        ("S", "Use the stdlib index module", "A-01"),
    ):
        call(
            store,
            prompts,
            "POST",
            "/projects/m/amendments",
            {
                "slice": "listings",
                "in_response_to": mid,
                "entries": [
                    {
                        "layer": layer,
                        "title": title,
                        "body": body_for(layer, title),
                        "derives_from": [parent],
                    }
                ],
            },
        )
    return mid


def body_for(layer, title, imports=False):
    """A fixture body that meets MS-21: a new S carries a code fence, and an
    `Imports:` line when it depends on something."""
    if layer != "S":
        return f"body for {title}"
    return ("Imports:\n\n" if imports else "") + f"body for {title}\n\n```py\nX = 1\n```"


def comply(entry):
    """The same MS-21 sections, added to an amendment entry's own body: a
    fence when it has none, an `Imports:` first line when it depends on
    something and has none. Any other layer passes through untouched."""
    if entry.get("layer") != "S":
        return entry
    body = entry.get("body", "")
    if "```" not in body and "Interface: none" not in body.splitlines():
        # Named after the title: MS-30 computes preservation from the
        # interface, so a replacement under a new title changes it.
        name = "X_" + re.sub(r"\W", "_", entry.get("title", ""))
        body = (body + "\n\n" if body else "") + f"```py\n{name} = 1\n```"
    if entry.get("depends_on") and not body.lstrip().startswith("Imports:"):
        body = "Imports:\n\n" + body
    return {**entry, "body": body}


# -- the standard unit contract ---------------------------------------------


def test_health_returns_ok(store, prompts):
    assert call(store, prompts, "GET", "/health") == (200, {"status": "ok"})


def test_stats_envelope_is_the_standard_shape(store, prompts):
    seed(store, prompts)
    status, payload = call(store, prompts, "GET", "/stats")
    assert status == 200
    assert payload["unit"] == UNIT_NAME
    assert payload["computed_at"] == 1234.5
    metrics = payload["metrics"]
    # MS-70: one already-processed row per project (state, counts, sizes);
    # the old aggregates were dropped (item 11, Andrey 12-19).
    assert list(metrics["projects"]) == ["m"]
    assert metrics["projects"]["m"]["state"] in ("drafting", "ready", "checking")
    # No text and no per-item detail -- that is what logs are for.
    assert not any(isinstance(v, list) for v in metrics.values())


def test_tools_manifest_declares_the_operations(store, prompts):
    status, payload = call(store, prompts, "GET", "/tools")
    names = {t["name"] for t in payload["tools"]}
    assert status == 200
    assert payload["unit"] == UNIT_NAME
    assert {
        "post_request",
        "list_requests",
        "resolve_request",
        "create_project",
        "submit_amendment",
        "get_waves",
        "raise_issue",
        "list_issues",
        "close_issue",
        "get_reconciliation",
        "propose_slicing",
        "score_slicing",
        "get_insights",
        "list_events",
        "declare_module",
        "list_modules",
        "get_plan",
        "audit_diff",
        "get_slice_context",
        "review_layer",
    } <= names
    # No tool writes an entry directly, and none names a layer.
    assert not any("defect" in n or "feature" in n for n in names)


def test_tools_never_declares_health_or_itself(store, prompts):
    _, payload = call(store, prompts, "GET", "/tools")
    paths = {t["path"] for t in payload["tools"]}
    assert "/health" not in paths
    assert "/tools" not in paths


def test_every_declared_tool_path_param_is_a_declared_property(store, prompts):
    """A {name} in a path is substituted from the arguments, so it has to be
    a property the schema actually declares or the call cannot be made."""
    _, payload = call(store, prompts, "GET", "/tools")
    for tool in payload["tools"]:
        for param in re.findall(r"\{(\w+)\}", tool["path"]):
            assert param in tool["input_schema"]["properties"], tool["name"]


def test_prompts_default_tier_returns_raw_text(store, prompts):
    status, body = call(store, prompts, "GET", "/prompts/default")
    assert status == 200
    assert body.startswith("# mu-spec")


def test_missing_prompt_file_404s_rather_than_raising(store, prompts):
    """The fixture ships only a default tier."""
    status, _ = call(store, prompts, "GET", "/prompts/reference")
    assert status == 404


def test_the_shipped_reference_tier_carries_the_authoring_contract(store):
    """Served through the standard prompts mechanism, so it goes live
    without any new endpoint."""
    status, body = call(store, Path("prompts"), "GET", "/prompts/reference")
    assert status == 200
    assert "will be refused" in body


def test_prompts_list_required_sections_from_constants(store, monkeypatch):
    """MS-25: default and reference carry the entry rules, generated from
    the constants the gates use -- change a cap and the text follows."""
    from mu_spec import body as bodies

    for tier in ("default", "reference"):
        _, text = call(store, Path("prompts"), "GET", f"/prompts/{tier}")
        assert "## Entry rules" in text
        for soft, hard in bodies.CAPS.values():
            assert f"soft {soft}, hard {hard}" in text
        assert "Interface: none" in text and "Forced by" in text
    monkeypatch.setitem(bodies.CAPS, "S", (1234, 4321))
    _, text = call(store, Path("prompts"), "GET", "/prompts/default")
    assert "spec (S): body soft 1234, hard 4321" in text
    _, wayfinding = call(store, Path("prompts"), "GET", "/prompts/wayfinding")
    assert "## Entry rules" not in wayfinding


def test_the_default_prompt_points_at_the_reference_tier(store):
    _, body = call(store, Path("prompts"), "GET", "/prompts/default")
    assert "/prompts/reference" in body


def test_unknown_prompt_tier_is_rejected_without_touching_the_filesystem(prompts):
    """Tiers are a closed set. An arbitrary tier must not become an arbitrary
    file read -- the path is never even constructed."""
    assert read_prompt(prompts, "../../etc/passwd") is None
    assert read_prompt(prompts, "made-up") is None


def test_unknown_path_404s(store, prompts):
    assert call(store, prompts, "GET", "/nope")[0] == 404


def test_a_known_path_with_the_wrong_method_is_405_not_404(store, prompts):
    assert call(store, prompts, "POST", "/health")[0] == 405


def test_the_shipped_default_prompt_is_actually_servable(store):
    """prompts/default.md is declared in this unit's manifest entry and
    fetched by peers assembling their own context."""
    status, body = call(store, Path("prompts"), "GET", "/prompts/default")
    assert status == 200
    assert body.strip()


# -- the inbox: the single external door ------------------------------------


def test_a_request_records_what_someone_wants_and_changes_nothing(store, prompts):
    seed(store, prompts)
    _, before = call(store, prompts, "GET", "/projects/m/spine")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/inbox",
        {"type": "feature", "project": "m", "title": "Saved searches"},
    )
    assert status == 201
    assert payload["status"] == "pending"
    _, after = call(store, prompts, "GET", "/projects/m/spine")
    assert before == after


def test_a_request_needs_a_known_type(store, prompts):
    seed(store, prompts)
    status, payload = call(
        store, prompts, "POST", "/inbox", {"type": "patch_the_spec", "title": "x"}
    )
    assert status == 400
    assert "type" in payload["error"]


def test_targets_are_optional_because_the_asker_cannot_know_the_layout(store, prompts):
    """Requiring a target would push this unit's internal structure onto the
    outside world, which is the coupling the whole design avoids."""
    status, _ = call(
        store,
        prompts,
        "POST",
        "/inbox",
        {"type": "feature", "project": "m", "title": "something, somewhere"},
    )
    assert status == 201


def test_a_target_is_accepted_as_a_hint_when_the_asker_does_know(store, prompts):
    seed(store, prompts)
    _, payload = call(
        store,
        prompts,
        "POST",
        "/inbox",
        {
            "type": "feature",
            "project": "m",
            "title": "why an index?",
            "targets": ["A-01"],
        },
    )
    _, msg = call(store, prompts, "GET", f"/inbox/{payload['message_id']}")
    assert msg["targets"] == ["A-01"]


def test_the_queue_can_be_filtered_by_status(store, prompts):
    seed(store, prompts)
    post(store, prompts, "feature", "one")
    post(store, prompts, "feature", "two")
    _, payload = call(store, prompts, "GET", "/inbox?status=pending&project=m")
    assert [m["title"] for m in payload["messages"]] == ["a marketplace", "one", "two"]


def test_a_request_is_resolved_with_what_it_produced(store, prompts):
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "Saved searches")
    status, payload = call(
        store,
        prompts,
        "POST",
        f"/inbox/{msg['message_id']}/resolve",
        {"status": "accepted", "note": "shipped", "produced": ["I-02"]},
    )
    assert status == 200
    assert payload["status"] == "accepted"
    assert payload["resolution"]["produced"] == ["I-02"]


def test_a_request_cannot_be_resolved_twice(store, prompts):
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "Saved searches")
    call(store, prompts, "POST", f"/inbox/{msg['message_id']}/resolve", {})
    status, _ = call(store, prompts, "POST", f"/inbox/{msg['message_id']}/resolve", {})
    assert status == 400


# -- authority: every write cites the request that asked for it -------------


def test_an_amendment_must_cite_a_request(store, prompts):
    """An amendment nobody asked for is refused. This is the mechanical brake
    on an agent quietly adding scope."""
    seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {"entries": [{"layer": "I", "title": "scope I invented"}]},
    )
    assert status == 400
    assert "in_response_to" in payload["error"]


def test_an_amendment_citing_an_unknown_request_is_refused(store, prompts):
    seed(store, prompts)
    status, _ = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {"in_response_to": "msg-9999", "entries": [{"layer": "I", "title": "x"}]},
    )
    assert status == 400


def test_a_project_can_only_be_created_from_an_initiate_request(store, prompts):
    _, msg = call(
        store,
        prompts,
        "POST",
        "/inbox",
        {"type": "feature", "project": "m", "title": "not an initiate"},
    )
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects",
        {"project": "m", "in_response_to": msg["message_id"]},
    )
    assert status == 400
    assert "initiate" in payload["error"]


# -- origination depth: how deep a request may reach ------------------------


def test_a_feature_may_originate_at_intent(store, prompts):
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "Saved searches")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "in_response_to": msg["message_id"],
            "entries": [{"layer": "I", "title": "Buyers can save a search"}],
        },
    )
    assert status == 200
    assert payload["created"] == ["I-02"]


def test_a_feature_may_not_originate_at_behaviour(store, prompts):
    """A new capability is a new requirement. Starting at behaviour would
    leave intent silent about something the product now does."""
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "Saved searches")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [
                {"layer": "B", "title": "sneaking in", "derives_from": ["I-01"]}
            ],
        },
    )
    assert status == 400
    assert "originate" in payload["error"]


def test_a_correction_may_originate_at_behaviour(store, prompts):
    seed(store, prompts)
    _, msg = legacy(store, prompts, "correction", "ranking is wrong")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [
                {
                    "layer": "B",
                    "title": "search results are ranked by rating",
                    "derives_from": ["I-01"],
                    "supersedes": "B-01",
                }
            ],
        },
    )
    assert status == 200
    assert payload["created"] == ["B-02"]


def test_a_correction_may_not_originate_at_spec(store, prompts):
    """The hole this closes: patching the spec while intent, behaviour and
    architecture still say the old thing is how the artifacts start lying."""
    seed(store, prompts)
    _, msg = legacy(store, prompts, "correction", "just change the module name")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [
                {
                    "layer": "S",
                    "title": "use a different module",
                    "derives_from": ["A-01"],
                    "supersedes": "S-01",
                }
            ],
        },
    )
    assert status == 400
    assert "spec" in payload["error"]


def test_a_comment_may_never_create_entries(store, prompts):
    seed(store, prompts)
    _, msg = legacy(store, prompts, "comment", "an observation", targets=["A-01"])
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "in_response_to": msg["message_id"],
            "entries": [{"layer": "I", "title": "smuggled in as a comment"}],
        },
    )
    assert status == 400
    assert "never creates entries" in payload["error"]


def test_propagation_below_the_origin_is_unrestricted(store, prompts):
    """The restriction is on where a change may enter, not how far it may
    travel. Once a feature has originated at intent, carrying it down to
    behaviour, architecture and spec is the pipeline doing its job."""
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "Saved searches")
    mid = msg["message_id"]
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {"in_response_to": mid, "entries": [{"layer": "I", "title": "save searches"}]},
    )
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {
                    "layer": "B",
                    "title": "a buyer saves a search",
                    "derives_from": ["I-02"],
                }
            ],
        },
    )
    assert status == 200
    assert payload["created"] == ["B-02"]


def test_amendments_record_what_they_produced_against_the_request(store, prompts):
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "Saved searches")
    mid = msg["message_id"]
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {"in_response_to": mid, "entries": [{"layer": "I", "title": "save searches"}]},
    )
    _, message = call(store, prompts, "GET", f"/inbox/{mid}")
    assert message["resolution"]["produced"] == ["I-02"]


# -- the propagation write path ---------------------------------------------


def test_an_amendment_that_would_orphan_an_entry_is_refused_whole(store, prompts):
    """Atomic: nothing is written, and no identifier is burned."""
    mid = seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "A", "title": "good", "derives_from": ["B-01"]},
                {"layer": "A", "title": "bad", "derives_from": ["B-99"]},
            ],
        },
    )
    assert status == 409
    assert payload["admitted"] is False
    _, spine = call(store, prompts, "GET", "/projects/m/spine?layer=A")
    assert [r["id"] for r in spine["spine"]] == ["A-01"]


def test_a_rejected_amendment_does_not_burn_identifiers(store, prompts):
    mid = seed(store, prompts)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [{"layer": "A", "title": "bad", "derives_from": ["B-99"]}],
        },
    )
    _, ok = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [{"layer": "A", "title": "good", "derives_from": ["B-01"]}],
        },
    )
    assert ok["created"] == ["A-02"]


def test_an_amendment_leaving_something_unserved_is_still_admitted(store, prompts):
    """Unserved is the normal state halfway through propagation. Blocking on
    it would make every legitimate amendment illegal."""
    _, msg = call(
        store,
        prompts,
        "POST",
        "/inbox",
        {"type": "initiate", "project": "m", "title": "a marketplace"},
    )
    mid = msg["message_id"]
    call(store, prompts, "POST", "/projects", {"project": "m", "in_response_to": mid})
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {"in_response_to": mid, "entries": [{"layer": "I", "title": "find sellers"}]},
    )
    register_slice(store, "listings")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "search", "derives_from": ["I-01"]}
            ],
        },
    )
    assert status == 200
    assert payload["admitted"] is True
    assert [f["id"] for f in payload["gates_delta"]["added"]] == ["B-01"]


# -- 5. retrieve the final layer --------------------------------------------


def test_slice_context_carries_the_write_set_with_full_bodies(store, prompts):
    seed(store, prompts)
    status, payload = call(
        store, prompts, "GET", "/projects/m/slice-context?slice=listings"
    )
    assert status == 200
    assert payload["issued"] is True
    assert [e["id"] for e in payload["entries"]] == ["S-01"]
    assert payload["entries"][0]["body"]


def test_slice_context_justification_is_full_for_the_parent_and_spine_above(
    store, prompts
):
    """The executor needs the architectural decision in full, and merely needs
    to know the behaviour and intent above it exist."""
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/slice-context?slice=listings")
    chain = {e["id"]: e for e in payload["justification"]["S-01"]}
    assert "body" in chain["A-01"]
    assert "body" not in chain["B-01"]
    assert "body" not in chain["I-01"]


def test_slice_context_grants_no_edit_permission(store, prompts):
    """It used to hand back `audit.editable_ids`, which claimed this was an
    executor's scope. It is not: a slice's files are not disjoint from other
    slices' files, so a slice is not a safe branch scope. Reading a column is
    what this is for; a work unit is what may be written."""
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/slice-context?slice=listings")
    assert "audit" not in payload
    assert [e["id"] for e in payload["entries"]] == ["S-01"]


def test_deriving_from_an_already_retired_parent_is_refused(store, prompts):
    """The other half of the stranded rule, and the reason a kind alone is
    not enough to decide admission.

    An amendment that retires something is SUPPOSED to strand whatever
    derived from it -- that is the blast radius, and it is admitted and
    reported. Writing a brand new entry that cites a parent someone else
    retired earlier is a different act: nothing about it is blast radius,
    and it puts a reference into the graph that was stale the moment it was
    written. Both report `stranded`; only the first is admitted."""
    seed(store, prompts)
    _, msg = legacy(store, prompts, "correction", "ranking is wrong")
    status, first = call(
        store, prompts, "POST", "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [{
                "layer": "B",
                "title": "ranked by rating",
                "derives_from": ["I-01"],
                "supersedes": "B-01",
            }],
        },
    )
    # The supersession itself lands, stranding the architecture beneath it.
    assert first["admitted"] is True, first

    # The same request, carrying on downward: origination is already past,
    # so this is a propagation and the layer rule lets it write at A. What
    # it must not do is cite the parent the step above just retired.
    status, second = call(
        store, prompts, "POST", "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [{
                "layer": "A",
                "title": "a fresh architecture citing the retired behaviour",
                "derives_from": ["B-01"],
            }],
        },
    )
    assert status == 409, second
    assert second.get("admitted") is False or "error" in second, second
    kinds = [f["kind"] for f in second.get("findings", [])]
    assert kinds == ["stranded"], second


def test_slice_context_is_refused_when_the_graph_is_unsound(store, prompts):
    """The realistic path to unsound: a correction retires B-01, and A-01
    is left pointing at a retired entry. The architecture is now a stale
    reference, so no code may be produced from the spec beneath it until it
    is re-derived."""
    seed(store, prompts)
    _, msg = legacy(store, prompts, "correction", "ranking is wrong")
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [
                {
                    "layer": "B",
                    "title": "ranked by rating",
                    "derives_from": ["I-01"],
                    "supersedes": "B-01",
                }
            ],
        },
    )
    status, payload = call(
        store, prompts, "GET", "/projects/m/slice-context?slice=listings"
    )
    assert status == 409
    assert payload["issued"] is False
    assert payload["gates"]["sound"] is False
    # Stranded rather than orphaned: nothing is malformed, a correction is
    # half-carried. It blocks all the same -- producing code from a spec
    # whose architecture cites a retired entry is what the blast radius
    # exists to prevent.
    assert [
        f["id"] for f in payload["gates"]["findings"] if f["kind"] == "stranded"
    ] == ["A-01"]


def test_slice_context_is_still_issued_while_another_branch_is_incomplete(
    store, prompts
):
    """Incompleteness elsewhere says nothing about whether this slice is
    ready. Blocking on it would mean no slice could ship until every slice
    was finished."""
    seed(store, prompts)
    _, msg = post(store, prompts, "feature", "not yet built")
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "in_response_to": msg["message_id"],
            "entries": [{"layer": "I", "title": "later"}],
        },
    )
    status, payload = call(
        store, prompts, "GET", "/projects/m/slice-context?slice=listings"
    )
    assert status == 200
    assert payload["issued"] is True


def test_slice_context_needs_a_slice(store, prompts):
    seed(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/slice-context")[0] == 400


def test_slice_context_for_an_unknown_slice_is_refused(store, prompts):
    seed(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/slice-context?slice=nope")[0] == 400


# -- 6. review --------------------------------------------------------------


def test_review_shows_entries_with_their_justification_and_what_serves_them(
    store, prompts
):
    seed(store, prompts)
    status, payload = call(store, prompts, "GET", "/projects/m/review?layer=A")
    row = payload["entries"][0]
    assert status == 200
    assert row["id"] == "A-01"
    assert row["derives_from_titles"] == [
        {"id": "B-01", "title": "A buyer can search listings"}
    ]
    assert row["served_by"] == ["S-01"]


def test_review_attaches_comments_to_the_entry_they_target(store, prompts):
    seed(store, prompts)
    legacy(store, prompts, "comment", "why an index?", targets=["A-01"])
    _, payload = call(store, prompts, "GET", "/projects/m/review?layer=A")
    assert payload["entries"][0]["comments"][0]["title"] == "why an index?"


def test_review_needs_a_layer(store, prompts):
    seed(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/review")[0] == 400


# -- retrieval primitives ---------------------------------------------------


def test_spine_carries_no_bodies(store, prompts):
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/spine")
    assert [r["id"] for r in payload["spine"]] == ["I-01", "B-01", "A-01", "S-01"]
    assert all("body" not in row for row in payload["spine"])


def test_spine_reports_which_slice_each_entry_belongs_to(store, prompts):
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/spine")
    slices = {r["id"]: r["slice"] for r in payload["spine"]}
    assert slices["S-01"] == "listings"
    assert slices["I-01"] is None  # intent is not sliced


def test_spine_can_be_filtered_to_one_layer(store, prompts):
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/spine?layer=S")
    assert [r["id"] for r in payload["spine"]] == ["S-01"]


def test_get_entry_returns_the_body_and_both_directions(store, prompts):
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/entries/A-01")
    assert payload["derives_from"] == ["B-01"]
    assert payload["children"] == ["S-01"]
    assert payload["body"]


def test_get_entry_for_a_missing_identifier_is_refused(store, prompts):
    seed(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/entries/A-99")[0] == 400


# -- same-layer dependencies, end to end -------------------------------------


def _second_slice(store, prompts, mid, depends_on=None):
    """A second vertical column, whose spec optionally needs something from
    the first slice's spec."""
    register_slice(store, "payouts")
    for layer, title, parent in (
        ("B", "A seller is paid out", "I-01"),
        ("A", "Payouts run nightly", "B-02"),
        ("S", "Use the ledger module", "A-02"),
    ):
        entry = {
            "layer": layer,
            "title": title,
            "body": body_for(layer, title, bool(depends_on)),
            "derives_from": [parent],
        }
        if layer == "S" and depends_on:
            entry["depends_on"] = depends_on
        call(
            store,
            prompts,
            "POST",
            "/projects/m/amendments",
            {"slice": "payouts", "in_response_to": mid, "entries": [entry]},
        )


def test_the_spine_shows_both_edge_kinds(store, prompts):
    mid = seed(store, prompts)
    _second_slice(store, prompts, mid, depends_on=["S-01"])
    _, payload = call(store, prompts, "GET", "/projects/m/spine?layer=S")
    rows = {r["id"]: r for r in payload["spine"]}
    assert rows["S-02"]["derives_from"] == ["A-02"]
    assert rows["S-02"]["depends_on"] == ["S-01"]


def test_a_work_units_read_set_carries_each_interface(store, prompts):
    """MS-65: an issue states what it depends on by interface, so the payload
    carries it -- the view stays header-sized, never the body."""
    from mu_spec.body import interface_text

    _implemented(store, prompts)
    _, wp = call(store, prompts, "GET", "/projects/m/units/S-03")
    (dep,) = wp["read_set"]
    _, s01 = call(store, prompts, "GET", "/projects/m/entries/S-01")
    assert dep["id"] == "S-01" and "body" not in dep
    assert dep["interface"] == interface_text(s01["body"], "S").strip()


def test_the_read_set_follows_a_dependency_nobody_declared(store, prompts):
    """The manifest has no field to declare a slice dependency in. payouts
    lands in discovery's read set purely because an entry said so."""
    mid = seed(store, prompts)
    _second_slice(store, prompts, mid, depends_on=["S-01"])
    _, wp = call(store, prompts, "GET", "/projects/m/slice-context?slice=payouts")
    assert wp["issued"] is True
    assert [(e["id"], e["slice"]) for e in wp["read_set"]] == [("S-01", "listings")]
    assert "body" not in wp["read_set"][0]


def test_a_slice_with_no_dependencies_gets_an_empty_read_set(store, prompts):
    mid = seed(store, prompts)
    _second_slice(store, prompts, mid)
    _, wp = call(store, prompts, "GET", "/projects/m/slice-context?slice=payouts")
    assert wp["read_set"] == []


def test_an_amendment_depending_across_layers_is_refused(store, prompts):
    """depends_on is horizontal. A cross-layer edge is a derivation wearing
    the wrong label, and the orphan gate would never see it."""
    mid = seed(store, prompts)
    register_slice(store, "payouts")
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "payouts",
            "in_response_to": mid,
            "entries": [
                {
                    "layer": "B",
                    "title": "A seller is paid out",
                    "derives_from": ["I-01"],
                    "depends_on": ["A-01"],
                }
            ],
        },
    )
    assert payload["admitted"] is False
    assert payload["findings"][0]["kind"] == "bad_dependency"
    assert "same layer" in payload["findings"][0]["detail"]


def test_an_amendment_depending_on_nothing_that_exists_is_refused(store, prompts):
    mid = seed(store, prompts)
    register_slice(store, "payouts")
    _, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "payouts",
            "in_response_to": mid,
            "entries": [
                {
                    "layer": "B",
                    "title": "A seller is paid out",
                    "derives_from": ["I-01"],
                    "depends_on": ["B-99"],
                }
            ],
        },
    )
    assert payload["admitted"] is False
    assert payload["findings"][0]["kind"] == "bad_dependency"


def test_no_slice_context_is_issued_while_a_dependency_is_stale(store, prompts):
    """Superseding S-01 leaves payouts holding the old meaning. The graph is
    unsound until payouts re-derives, and no executor is handed a package
    built on it."""
    mid = seed(store, prompts)
    _second_slice(store, prompts, mid, depends_on=["S-01"])
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                comply({
                    "layer": "S",
                    "title": "Use a different index module",
                    "derives_from": ["A-01"],
                    "supersedes": "S-01",
                })
            ],
        },
    )
    _, wp = call(store, prompts, "GET", "/projects/m/slice-context?slice=payouts")
    assert wp["issued"] is False
    kinds = {f["kind"] for f in wp["gates"]["findings"]}
    # MS-31: a new entry depending on a retired one is stranded (blocking);
    # an entry from before the rule would still say bad_dependency.
    assert "stranded" in kinds


# -- the removed cross-cutting type (D6, 10-24) -------------------------------


def test_an_amendment_carrying_emits_into_is_refused(store, prompts):
    mid = seed(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "S", "title": "x", "derives_from": ["A-01"],
                     "emits_into": ["S-01"]}],
    })
    assert status == 400
    assert "cross-cutting type was removed" in payload["error"]
    assert "depends_on" in payload["error"]
    assert store.load_manifest("m").allocation["S"] == 1


def test_stored_emissions_and_a_cross_cutting_manifest_still_load(store, prompts):
    """History is append-only: an entry written with emits_into and a slice
    classified cross_cutting before D6 load, and neither moves a gate."""
    from mu_spec.graph import Entry
    from mu_spec.identifiers import parse as pid

    mid = seed(store, prompts)
    register_slice(store, "audit")
    manifest = store.load_manifest("m")
    manifest.slices["audit"].type = "cross_cutting"
    store.save_manifest("m", manifest)
    store.append("m", [Entry(id=pid("S-02"), derives_from=(pid("A-01"),),
                             title="audit record")], slice_name="audit")
    store.append("m", [Entry(id=pid("S-03"), derives_from=(pid("A-01"),),
                             title="emits", emits_into=(pid("S-02"),))],
                 slice_name="listings")
    assert store.load_graph("m").get(pid("S-03")).emits_into == (pid("S-02"),)

    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert gates["sound"] is True
    assert not any("emission" in f["kind"] for f in gates["findings"])
    _, waves = call(store, prompts, "GET", "/projects/m/waves")
    assert waves["wave_of"] == {"audit": 0, "listings": 0}
    _, wp = call(store, prompts, "GET", "/projects/m/slice-context?slice=listings")
    assert "cross_cutting" not in wp
    assert wp["read_set"] == []
    status, _ = call(store, prompts, "POST", "/projects/m/slices/audit/type",
                     {"type": "slice"})
    assert status == 404
    # Never rewritten: the stored classification survives a later write.
    assert store.load_manifest("m").slices["audit"].type == "cross_cutting"


# -- slice-level gates, end to end -------------------------------------------


def _spec_in(store, prompts, mid, slice_name, title, parent, depends_on=None):
    entry = {"layer": "S", "title": title, "derives_from": [parent]}
    if depends_on:
        entry["depends_on"] = depends_on
    entry = comply(entry)
    return call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {"slice": slice_name, "in_response_to": mid, "entries": [entry]},
    )


def _one_column_two_specs(store, prompts):
    """S-01 and S-02 in listings, no dependency between them. One slice:
    a file implemented from two slices has two owners (split_ownership)."""
    mid = seed(store, prompts)
    _spec_in(store, prompts, mid, "listings", "Use the ledger module", "A-01")
    return mid


def _two_columns(store, prompts):
    """listings (S-01) and payouts (S-02), no dependency between them yet."""
    mid = seed(store, prompts)
    register_slice(store, "payouts")
    for layer, title, parent in (
        ("B", "A seller is paid out", "I-01"),
        ("A", "Payouts run nightly", "B-02"),
        ("S", "Use the ledger module", "A-02"),
    ):
        call(
            store,
            prompts,
            "POST",
            "/projects/m/amendments",
            {
                "slice": "payouts",
                "in_response_to": mid,
                "entries": [
                    comply({"layer": layer, "title": title, "derives_from": [parent]})
                ],
            },
        )
    return mid


def test_an_amendment_closing_a_slice_cycle_is_refused(store, prompts):
    """payouts already depends on listings. A listings entry that depends
    back on payouts would leave neither derivable first."""
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    status, payload = _spec_in(
        store, prompts, mid, "listings", "index reads the ledger", "A-01",
        depends_on=["S-02"],
    )
    assert (status, payload["admitted"]) == (409, False)
    finding = payload["slice_findings"][0]
    assert finding["kind"] == "dependency_cycle"
    assert "listings -> payouts -> listings" in finding["detail"]
    assert "pull the shared part out" in finding["detail"]


def test_a_one_way_dependency_between_slices_is_admitted(store, prompts):
    mid = _two_columns(store, prompts)
    status, payload = _spec_in(
        store, prompts, mid, "payouts", "ledger reads the index", "A-02",
        depends_on=["S-01"],
    )
    assert (status, payload["admitted"]) == (200, True)
    assert not [f for f in payload["gates_delta"]["added"] if "slice" in f]


def test_no_slice_context_is_issued_while_slices_cycle(store, prompts):
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    # Build the cycle behind the gate's back, the way a bad import would.
    from mu_spec.graph import Entry
    from mu_spec.identifiers import parse as pid

    store.append(
        "m",
        [Entry(id=pid("S-09"), derives_from=(pid("A-01"),), title="back-edge",
               depends_on=(pid("S-02"),))],
        slice_name="listings",
    )
    _, wp = call(store, prompts, "GET", "/projects/m/slice-context?slice=listings")
    assert wp["issued"] is False
    assert wp["gates"]["slice_findings"][0]["kind"] == "dependency_cycle"


# -- emissions, end to end ---------------------------------------------------


# -- waves -------------------------------------------------------------------


def test_waves_are_computed_from_the_dependency_graph(store, prompts):
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    _, payload = call(store, prompts, "GET", "/projects/m/waves")
    assert payload["waves"] == [
        {"wave": 0, "slices": ["listings"], "width": 1},
        {"wave": 1, "slices": ["payouts"], "width": 1},
    ]
    assert payload["wave_of"] == {"listings": 0, "payouts": 1}
    assert payload["unschedulable"] == []
    assert payload["chain"] is True


def test_independent_slices_share_a_wave(store, prompts):
    _two_columns(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/waves")
    assert payload["waves"] == [
        {"wave": 0, "slices": ["listings", "payouts"], "width": 2}
    ]
    assert payload["chain"] is False


# -- issues and reconciliation, end to end -----------------------------------


def _issue(store, prompts, target, kind, claim, raised_by=None, round=1):
    return call(
        store,
        prompts,
        "POST",
        "/projects/m/issues",
        {
            "target": target,
            "kind": kind,
            "claim": claim,
            "raised_by": raised_by,
            "round": round,
            "assumption": "assumed the old shape holds",
        },
    )


def test_an_issue_resolves_its_target_slice_when_filed(store, prompts):
    """Resolved at filing time, so grouping later cannot be thrown off by
    membership that has since moved."""
    _two_columns(store, prompts)
    status, payload = _issue(store, prompts, "S-01", "additive", "needs a size")
    assert status == 201
    assert payload["target_slice"] == "listings"
    assert payload["status"] == "open"


def test_an_issue_against_a_malformed_target_is_a_caller_error(store, prompts):
    _two_columns(store, prompts)
    status, payload = _issue(store, prompts, "nonsense", "additive", "x")
    assert status == 400
    assert "malformed identifier" in payload["error"]


def test_reconciliation_groups_open_issues_by_target_slice(store, prompts):
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    _issue(store, prompts, "S-01", "additive", "needs a size", "payouts")
    _issue(store, prompts, "S-01", "additive", "needs a count", "payouts")
    _issue(store, prompts, "S-02", "additive", "needs a total", "listings")
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    assert [(b["slice"], b["wave"], len(b["issues"])) for b in payload["batches"]] == [
        ("listings", 0, 2),
        ("payouts", 1, 1),
    ]
    assert payload["escalations"] == []


def test_a_batch_carries_the_rerun_scope_of_its_semantic_issues(store, prompts):
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    _issue(store, prompts, "S-01", "semantic", "it returns ids not names",
           "listings")
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    assert payload["batches"][0]["rerun"] == ["S-03"]


def test_an_additive_issue_leaves_the_rerun_scope_empty(store, prompts):
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    _issue(store, prompts, "S-01", "additive", "needs a size", "listings")
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    assert payload["batches"][0]["rerun"] == []


def test_the_router_sees_headers_not_assumptions(store, prompts):
    """Roughly thirty tokens an issue. The assumption is stored and readable,
    but never in what the router loads."""
    _two_columns(store, prompts)
    _issue(store, prompts, "S-01", "additive", "needs a size")
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    header = payload["batches"][0]["issues"][0]
    assert "assumption" not in header
    assert set(header) == {
        "id", "target", "target_slice", "raised_by", "kind", "claim", "round",
        "target_live", "successor",  # MS-53, computed on read
    }
    _, listed = call(store, prompts, "GET", "/projects/m/issues")
    assert listed["issues"][0]["assumption"] == "assumed the old shape holds"


def test_a_semantic_issue_reaching_back_a_wave_is_escalated(store, prompts):
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    _issue(store, prompts, "S-01", "semantic", "it means something else",
           "payouts")
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    assert payload["batches"] == []
    assert payload["escalations"][0]["reason"] == "reaches_back"


def test_an_issue_past_the_round_cap_is_escalated(store, prompts):
    _two_columns(store, prompts)
    _issue(store, prompts, "S-01", "additive", "again", "payouts", round=3)
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    assert payload["escalations"][0]["reason"] == "round_cap"


def test_a_closed_issue_leaves_the_queue(store, prompts):
    _two_columns(store, prompts)
    _issue(store, prompts, "S-01", "additive", "needs a size")
    call(store, prompts, "POST", "/projects/m/issues/iss-0001/close",
         {"status": "resolved", "note": "added", "produced": ["S-09"]})
    _, payload = call(store, prompts, "GET", "/projects/m/reconcile")
    assert payload["batches"] == []
    _, listed = call(store, prompts, "GET", "/projects/m/issues?status=resolved")
    assert listed["issues"][0]["resolution"]["produced"] == ["S-09"]


def test_issues_are_kept_apart_from_the_inbox(store, prompts):
    """The inbox is what the outside world wants; the issue queue is what one
    part of the pipeline needs from another. Conflating them would put a
    request nobody outside ever made into the queue a human reads."""
    _two_columns(store, prompts)
    _issue(store, prompts, "S-01", "additive", "needs a size")
    _, messages = call(store, prompts, "GET", "/inbox")
    assert not any("needs a size" in m["title"] for m in messages["messages"])


# -- spec to code, end to end ------------------------------------------------


def _implemented(store, prompts):
    """The seeded project with S-01 implemented by a module."""
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "search/index.py", "implements": ["S-01"]})
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "payouts/ledger.py", "implements": ["S-03"]})
    # MS-44: a cut refuses while any live spec entry has no module.
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "payouts/nightly.py", "implements": ["S-02"]})
    return mid


def test_a_module_declares_what_it_implements(store, prompts):
    _two_columns(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/modules",
                           {"path": "search/index.py", "implements": ["S-01"]})
    assert (status, payload["implements"]) == (200, ["S-01"])


def test_spec_entries_nothing_implements_are_listed(store, prompts):
    """The bottom layer's version of unserved: stated, nothing built.

    Asked of the projection rather than the module list. An entry no module
    implements is exactly an entry in no work unit, so the module list
    carried a second copy of it under a name -- `unimplemented` -- that had
    come to mean one of three different things depending on who was reading.
    """
    _two_columns(store, prompts)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "search/index.py", "implements": ["S-01"]})
    _, payload = call(store, prompts, "GET", "/projects/m/modules")
    assert "unimplemented" not in payload
    _, live = call(store, prompts, "GET", "/projects/m/units")
    assert live["live"]["unimplemented"] == ["S-02"]


def test_a_module_claiming_a_layer_above_spec_is_refused(store, prompts):
    _two_columns(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/modules",
                           {"path": "search/index.py", "implements": ["A-01"]})
    assert status == 400
    assert "implements spec entries" in payload["error"]


def test_the_first_plan_is_the_whole_spec_layer(store, prompts):
    _implemented(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/plan")
    assert payload["issued"] is True
    assert payload["diff"]["added"] == ["S-01", "S-02", "S-03"]
    assert payload["mark"] == 3


def test_a_supersession_produces_a_write_set_and_a_read_set(store, prompts):
    """search/index.py implemented S-01 and must change. payouts/ledger.py
    consumed S-01's meaning through S-03 and is read-only context."""
    mid = _implemented(store, prompts)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                comply({
                    "layer": "S",
                    "title": "a different index module",
                    "derives_from": ["A-01"],
                    "supersedes": "S-01",
                })
            ],
        },
    )
    # S-03 still points at retired S-01, so re-derive it before planning.
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "payouts",
            "in_response_to": mid,
            "entries": [
                comply({
                    "layer": "S",
                    "title": "ledger reads the new index",
                    "derives_from": ["A-02"],
                    "depends_on": ["S-04"],
                    "supersedes": "S-03",
                })
            ],
        },
    )
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "payouts/ledger.py", "implements": ["S-05"]})
    _, payload = call(store, prompts, "GET", "/projects/m/plan?since=3")
    assert payload["diff"]["retired"] == ["S-01", "S-03"]
    assert [r["path"] for r in payload["write_set"]] == [
        "payouts/ledger.py",
        "search/index.py",
    ]


def test_planning_is_refused_while_the_graph_is_unsound(store, prompts):
    """Planning from a broken chain produces code derived from a lie."""
    mid = _implemented(store, prompts)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                comply({
                    "layer": "S",
                    "title": "a different index module",
                    "derives_from": ["A-01"],
                    "supersedes": "S-01",
                })
            ],
        },
    )
    status, payload = call(store, prompts, "GET", "/projects/m/plan?since=3")
    assert (status, payload["issued"]) == (409, False)


def test_the_audit_compares_touched_files_against_the_write_set(store, prompts):
    _implemented(store, prompts)
    _, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/audit",
        {
            "touched": ["search/index.py", "search/secret_helper.py"],
            "editable_paths": ["search/index.py"],
        },
    )
    assert payload["clean"] is False
    assert payload["undeclared"] == ["search/secret_helper.py"]


def test_the_audit_can_derive_the_write_set_itself(store, prompts):
    _implemented(store, prompts)
    _, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/audit",
        {"touched": ["search/index.py", "payouts/ledger.py"], "since": 0},
    )
    assert payload["clean"] is True


# -- lifecycle and analysis, end to end --------------------------------------


def test_the_raw_request_is_recorded_as_it_was_worded(store, prompts):
    """The only unprocessed human signal in the system. Everything below it
    is something an agent derived."""
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/events?kind=request")
    first = payload["events"][0]
    assert first["facts"]["title"] == "a marketplace"
    assert first["facts"]["type"] == "initiate"


def test_a_correction_records_the_layer_it_entered_at(store, prompts):
    """DESIGN.md §9's diagnostic. Once the fix has propagated the graph just
    looks correct and the evidence is gone."""
    seed(store, prompts)
    _, msg = legacy(store, prompts, "correction", "search ranking is wrong")
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [
                {
                    "layer": "B",
                    "title": "ranked by recency, not relevance",
                    "derives_from": ["I-01"],
                    "supersedes": "B-01",
                }
            ],
        },
    )
    _, payload = call(store, prompts, "GET", "/projects/m/events?kind=correction")
    assert payload["events"][0]["facts"]["entered_at"] == "behaviour"
    assert payload["events"][0]["refs"] == ["B-01"]


def test_a_refusal_is_recorded_even_though_it_changed_nothing(store, prompts):
    """A refusal leaves no trace in the graph it was refused from. If it is
    not recorded here it never happened."""
    mid = seed(store, prompts)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "A", "title": "orphan", "derives_from": ["B-99"]}
            ],
        },
    )
    _, payload = call(store, prompts, "GET", "/projects/m/events?kind=refusal")
    assert payload["events"][0]["facts"]["reason"] == "broken edge"


def test_an_assumption_is_kept_where_analysis_can_find_it(store, prompts):
    """§6 calls declaring what you could not derive the thing that makes
    gates real. Across projects these map where the pipeline is too thin."""
    _two_columns(store, prompts)
    _issue(store, prompts, "S-01", "additive", "no way to ask for its size")
    _, payload = call(store, prompts, "GET", "/projects/m/events?kind=issue_raised")
    assert payload["events"][0]["facts"]["assumption"] == "assumed the old shape holds"


def test_events_page_by_sequence(store, prompts):
    seed(store, prompts)
    _, first = call(store, prompts, "GET", "/projects/m/events")
    mark = first["next_since"]
    _, again = call(store, prompts, "GET", f"/projects/m/events?since={mark}")
    assert again["events"] == []


def test_insights_report_change_locality(store, prompts):
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/insights")
    assert payload["change_locality"]["mean"] == 1.0
    assert payload["change_locality"]["single_slice"] == 1


def test_insights_are_inputs_never_a_verdict(store, prompts):
    seed(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/insights")
    assert "verdict" not in payload
    assert "not a judgement" in payload["note"]


def test_candidates_expose_shared_parentage(store, prompts):
    mid = seed(store, prompts)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "filter", "derives_from": ["I-01"]}
            ],
        },
    )
    _, payload = call(store, prompts, "GET", "/projects/m/slicing/candidates")
    assert payload["shared_parentage"][0]["pair"] == ["B-01", "B-02"]


def test_a_proposal_can_be_scored_without_creating_it(store, prompts):
    _two_columns(store, prompts)
    before = set(store.load_manifest("m").slices)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/slicing/score",
        {"proposal": {"everything": ["S-01", "S-02"]}},
    )
    assert (status, payload["legal"]) == (200, True)
    assert set(store.load_manifest("m").slices) == before


def test_a_proposal_that_would_be_illegal_says_so_without_refusing(store, prompts):
    """Scoring never gates. It reports that the cut is illegal and returns
    200 -- refusing would make trialling impossible."""
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/slicing/score",
        {"proposal": {"a": ["S-01"], "b": ["S-02"], "c": ["S-03"]}},
    )
    assert status == 200
    assert any("probably not a slice" in w for w in payload["warnings"])


def test_a_pending_proposal_comes_back_already_scored(store, prompts):
    """The score is attached to the GET rather than left for a second call.

    The only caller needing both is deciding whether to ratify, and one of
    them is a human at a dashboard -- which can issue a GET and nothing
    else. Two round trips for one decision, the second of which is a POST
    the reader cannot make, is a shape worth not having.
    """
    _two_columns(store, prompts)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/slicing/proposal",
        {"proposal": {"a": ["S-01"], "b": ["S-02"]}, "note": "split by subject"},
    )
    status, payload = call(store, prompts, "GET", "/projects/m/slicing/proposal")
    assert (status, payload["status"]) == (200, "pending")
    score = payload["score"]
    # Everything a human needs to rule on the cut, not just its slice names.
    assert score["legal"] is True
    assert {s["slice"] for s in score["slices"]} == {"a", "b"}
    assert "waves" in score and "unassigned" in score
    # Still creates nothing.
    assert "a" not in store.load_manifest("m").slices


def test_nothing_pending_carries_no_score(store, prompts):
    """There is nothing to score, and an empty score object would read as a
    cut that scored empty rather than as no cut at all."""
    _two_columns(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/slicing/proposal")
    assert payload["status"] == "none"
    assert "score" not in payload


def test_an_illegal_pending_proposal_is_still_described(store, prompts):
    """A cut the gates would refuse must still be readable, and must say so.

    Hiding a pending decision because it scores badly hides the decision,
    not the problem -- and rejecting it is exactly what the human is there
    to do.
    """
    mid = _two_columns(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "ledger reads the index", "A-02",
             depends_on=["S-01"])
    call(
        store,
        prompts,
        "POST",
        "/projects/m/slicing/proposal",
        {"proposal": {"a": ["S-01"], "b": ["S-02"], "c": ["S-03"]}},
    )
    _, payload = call(store, prompts, "GET", "/projects/m/slicing/proposal")
    assert payload["status"] == "pending"
    assert payload["score"] is not None


def test_ratifying_is_still_not_reachable_as_a_tool(store, prompts):
    """The dashboard now has a Ratify button, which is a good moment to
    re-assert the thing it must not become. A slicing session that could
    ratify its own proposal would be the one thing its contract forbids."""
    _, payload = call(store, prompts, "GET", "/tools")
    paths = {t["path"] for t in payload["tools"]}
    assert not any(p.endswith("/ratify") or p.endswith("/reject") for p in paths)


def test_actions_declares_exactly_the_presses_a_person_makes(store, prompts):
    """This list is the whole surface a framed dashboard can write through,
    and nothing else bounds it. Growing it is a decision, so it is pinned.

    Grew from three to five on 2026-09-29, and not by choice: `set_repo` and
    `emit_tickets` were buttons on the page all along, so the node's proxy
    was refusing them with 405 before the unit was contacted. An undeclared
    button is not a smaller surface, it is a broken one."""
    status, payload = call(store, prompts, "GET", "/actions")
    assert (status, payload["unit"]) == (200, UNIT_NAME)
    assert {a["name"] for a in payload["actions"]} == {
        "ratify",
        "reject",
        "cut_units",
        "set_repo",
        "emit_tickets",
        "rollback_tickets",
        "set_labels",
        # M33, D2: the grant is a person's, so it is a press, never a tool.
        "set_delegation",
        # PU e1cef87b (12-27): the new-T harness rule is a person's switch too.
        "set_test_rules",
        # The spec view's two presses (12-23): regenerate and mark as read.
        "request_view_regenerate",
        "mark_view_read",
    }
    assert all(a["method"] == "POST" for a in payload["actions"])


def test_no_action_is_also_a_tool(store, prompts):
    """`/actions` exists for capabilities that must NOT be agent-callable.
    A path in both manifests would be offered to a model and presented to a
    person as something no model can reach -- the two statements disagreeing
    about the same capability.

    This is mu-spec's own invariant, not a rule the standard imposes:
    ratifying is the one caller a slicing session's contract forbids, so for
    this unit specifically the overlap must never happen.

    An OPERATION is a method and a path, not a path. Comparing paths alone
    was right only while no action shared one with a read tool, and it stopped
    being right the moment `set_repo` was declared: `GET /projects/{p}/repo`
    is `get_repo`, deliberately offered so an agent can confirm a project is
    configured before anything ships, and `POST` on that same path is the
    deployment decision, deliberately withheld. Same for `get_emission` and
    `emit_tickets`. That is the split this unit designed on purpose -- read
    offered, write withheld -- and a path-only comparison forbids it while
    letting the real danger through unremarked.
    """
    _, actions = call(store, prompts, "GET", "/actions")
    _, tools = call(store, prompts, "GET", "/tools")
    tool_ops = {(t["method"], t["path"].lstrip("/")) for t in tools["tools"]}
    # The one deliberate overlap (Andrey 12-23): asking for a spec-view
    # regeneration only records a request, so a person (the button) and an
    # agent (MCP, Telegram) may both ask. Adding to this set is his call.
    both = {"request_view_regenerate"}
    for action in actions["actions"]:
        op = (action["method"], action["path"].lstrip("/"))
        if action["name"] in both:
            assert op in tool_ops, f"{action['name']} is meant to be a tool too"
            continue
        assert op not in tool_ops, f"{action['name']} is reachable as a tool"


def test_every_declared_action_path_actually_routes(store, prompts):
    """The node matches a declared template against a real request. A path
    here that no route serves is a button that 405s on the first press,
    with a message pointing at the node rather than at this typo.
    """
    import re as _re

    from mu_spec.server import _ROUTES, _actions

    for action in _actions():
        concrete = "/" + _re.sub(r"\{[a-z_]+\}", "sample", action["path"].lstrip("/"))
        assert any(
            method == action["method"] and pattern.match(concrete)
            for method, pattern, _ in _ROUTES
        ), f"{action['name']} declares {action['path']}, which nothing serves"


def test_actions_is_not_reachable_as_a_tool_itself(store, prompts):
    """Discovery never reads this manifest. That is the whole point, and
    the one property to protect if any of this is refactored."""
    _, payload = call(store, prompts, "GET", "/tools")
    assert not any(t["path"].rstrip("/").endswith("/actions") for t in payload["tools"])


def test_every_declared_tool_path_actually_routes(store, prompts):
    """The manifest is hand-written, so it can drift from the routing table.
    A tool declaring a path nothing serves is a 404 that a model walks into
    while believing the unit told it to."""
    import re as _re

    from mu_spec.server import _ROUTES, _tools

    broken = []
    for tool in _tools():
        # Substitute each {placeholder} with something the route patterns
        # accept, then check some route of that method matches.
        # `id` and `entry` both name an identifier, and the route
        # patterns for those match [A-Z]·[0-9]+ rather than any word.
        concrete = _re.sub(r"\{(id|entry)\}", "S-01", tool["path"])
        concrete = _re.sub(r"\{[a-z_]+\}", "sample", concrete)
        if not any(
            method == tool["method"] and pattern.match(concrete)
            for method, pattern, _ in _ROUTES
        ):
            broken.append((tool["name"], tool["method"], concrete))
    assert broken == []


def test_every_route_an_agent_could_call_is_declared(store, prompts):
    """The other direction. /health and /tools are deliberately never
    declared; anything else undeclared is unreachable through the bridge,
    which makes it as good as unbuilt."""
    from mu_spec.server import _ROUTES, _tools

    declared = {t["name"] for t in _tools()}
    # Route name -> the tool that exposes it. Written out rather than
    # derived, because the mapping is deliberately not one-to-one.
    exposed = {
        "post_inbox": "post_request",
        "list_inbox": "list_requests",
        "get_message": "get_request",
        "resolve": "resolve_request",
        "create_project": "create_project",
        "fork_project": "fork_project",
        "amendment": "submit_amendment",
        "reaffirm": "reaffirm",
        "raise_issue": "raise_issue",
        "list_issues": "list_issues",
        "close_issue": "close_issue",
        "retarget_issue": "retarget_issue",
        "get_holds": "get_holds",
        "reconcile": "get_reconciliation",
        "waves": "get_waves",
        "candidates": "propose_slicing",
        "score_slicing": "score_slicing",
        "insights": "get_insights",
        "context": "get_context",
        "events": "list_events",
        "declare_module": "declare_module",
        "list_modules": "list_modules",
        "plan": "get_plan",
        "audit": "audit_diff",
        "slice_context": "get_slice_context",
        "acceptance_context": "get_acceptance_context",
        "review": "review_layer",
        "spine": "get_spine",
        "entry": "get_entry",
        "gates": "check_gates",
        "list_projects": "list_projects",
        "docs_index": "list_docs",
        "get_doc": "get_doc",
        "propose": "submit_proposal",
        "get_proposal": "get_proposal",
        "get_units": "get_units",
        "list_cuts": "list_cuts",
        "work_unit": "get_work_unit",
        # Cutting is a person's decision, like ratifying. Deliberately not a
        # tool: a session that could cut the project into work units on its
        # own authority would be deciding the author had finished.
        "cut_units": None,
        "split_slice": "split_slice",
        "place_entries": "place_entries",
        # Ratifying and rejecting are the human's decision. Deliberately not
        # offered as tools: a slicing session that could ratify its own
        # proposal would be the one thing its contract forbids.
        "ratify": None,
        "reject_proposal": None,
        "stats": None,
        # /stats' heavy half (11-10): structural aggregates for whoever reviews
        # the unit, like /stats itself. No agent needs it to do work.
        "structure": None,
        # The gateway's schedule poke (MS-71), like /stats: not agent work.
        "trigger": None,
        "get_repo": "get_repo",
        "get_labels": "get_labels",
        # Project-wide config, like set_repo: the read is offered so an agent
        # can see what a project's issues will carry, the write is not.
        "set_labels": None,
        # Which repository several hundred issues land in is a deployment
        # decision, so the write is withheld for the same reason cutting and
        # ratifying are. The read is offered: an agent confirming a project is
        # configured before anything ships is the use to encourage.
        "set_repo": None,
        "get_emission": "get_emission",
        # Andrey 11-22: the page's live token and repo check before a Ship.
        # Offered as a tool: an agent about to auto_ship has the same question.
        "check_ship_access": "check_ship_access",
        # The one operation here that cannot be undone from inside this unit.
        # Watching it is offered; starting it is not.
        "emit_tickets": None,
        # And its inverse, withheld for the same reason and harder: an agent
        # that could withdraw a batch could quietly unship work somebody is
        # already building against.
        "rollback_tickets": None,
        # M33, D2. Granting delegation is a person's; an agent that could
        # grant it would be delegating to itself. Reading and using it are
        # offered.
        "set_delegation": None,
        "get_delegation": "get_delegation",
        "set_test_rules": None,
        "get_test_rules": "get_test_rules",
        "auto_ship": "auto_ship",
        # The spec view: sessions read it and write generations; the read
        # mark is a person's ("I have read up to here"), so it is withheld.
        # Asking for a regeneration is the dashboard's press (/actions), and
        # an operation is never both a tool and an action.
        "view_overview": "get_view_overview",
        "view_coverage": "get_view_coverage",
        "view_request": "request_view_regenerate",
        "view_requests": "list_view_requests",
        "view_submit": "submit_view_generation",
        "view_generations": "list_view_generations",
        "view_pages": "get_view_pages",
        "view_read": None,
        "view_scope": "get_view_scope",
        "view_topic": "define_view_topic",
        "view_claim": "claim_view_work",
        # Unit-wide open items: the pu watch reads it over HTTP; a session
        # claims instead of listing.
        "view_work": None,
        "record_audit": "record_audit",
        # The unit-wide log exists for whoever traces a bad write afterwards,
        # a person reading the change log. No agent needs it to do work, and
        # the per-project read is already offered as list_events.
        "unit_events": None,
    }
    for _, _, name in _ROUTES:
        # health, tools, prompts and skills are the standard meta surface:
        # a peer reads them to learn what this unit is, not to do work.
        # dashboard is the same exemption for the other audience: it
        # serves a page to a human in a browser, and a model offered it
        # would fetch HTML in place of the data behind it. config is the
        # node's: which variables this unit reads is infrastructure about
        # the unit, and the gateway is the only caller that can act on it.
        if name in ("health", "tools", "prompts", "skills", "dashboard",
                    "actions", "config"):
            continue
        assert name in exposed, f"route {name!r} is exposed by no tool"
        if exposed[name]:
            assert exposed[name] in declared


def test_a_percent_encoded_identifier_resolves(store, prompts):
    """Every identifier contains U+00B7, so a correct client percent-encodes
    it. The path was never unquoted, which made get_entry -- retrieval by
    identifier, one of this unit's core operations -- unreachable over HTTP
    for every entry that has ever existed."""
    seed(store, prompts)
    raw = call(store, prompts, "GET", "/projects/m/entries/I-01")
    encoded = call(store, prompts, "GET", "/projects/m/entries/I%C2%B701")
    assert raw[0] == 200
    assert encoded == raw


def test_a_refused_amendment_burns_no_identifiers(store, prompts):
    """`allocate` ran before `append`, so an amendment that `append` then
    rejected had already committed the high-water mark. The first live
    derivation session permanently burned B-01-B-04 that way and filed an
    issue about it -- the code comment two lines above the bug says a
    rejected amendment does not burn identifiers."""
    mid = seed(store, prompts)
    # Architecture with no slice: refused by storage, not by a gate.
    status, _ = call(
        store, prompts, "POST", "/projects/m/amendments",
        {"in_response_to": mid,
         "entries": [{"layer": "A", "title": "no slice given",
                      "derives_from": ["B-01"]}]},
    )
    assert status >= 400

    # The next architecture entry must be A-02 -- A-01 already existed from
    # the seed, and the refused one must not have consumed A-03.
    status, payload = call(
        store, prompts, "POST", "/projects/m/amendments",
        {"slice": "listings", "in_response_to": mid,
         "entries": [{"layer": "A", "title": "a real one",
                      "derives_from": ["B-01"]}]},
    )
    assert status == 200, payload
    assert payload["created"] == ["A-02"]


def test_the_documented_tool_count_matches_the_manifest(store, prompts):
    """UNIT_CONTRACT.md states a number. It drifted twice already."""
    import re as _re

    from mu_spec.server import _tools

    text = Path("UNIT_CONTRACT.md").read_text(encoding="utf-8")
    # Generated rather than listed. The hand-written map ran out twice, and
    # a test that fails because its own vocabulary is short teaches nothing
    # about the thing it guards.
    tens = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty"}
    ones = ["", "-one", "-two", "-three", "-four", "-five",
            "-six", "-seven", "-eight", "-nine"]
    words = {
        tens[t] + ones[o]: t + o for t in tens for o in range(10)
    }
    match = _re.search(r"— ([a-z]+(?:-[a-z]+)?) of them", text)
    assert match, "UNIT_CONTRACT.md no longer states a tool count"
    assert words.get(match.group(1)) == len(_tools()), (
        f"UNIT_CONTRACT.md says {match.group(1)}, manifest has {len(_tools())}"
    )


def test_an_amendment_may_only_write_one_layer(store, prompts):
    """One session writes one layer. A repair session wrote B-25 and then
    A-07 deriving from it in the same amendment -- so the architecture entry
    derived from the session's own reasoning rather than from an entry it
    read, and every gate still passed. Enforced here rather than asked for in
    a prompt: a mechanical check needs a function, not an agent."""
    mid = seed(store, prompts)
    status, payload = call(
        store, prompts, "POST", "/projects/m/amendments",
        {"slice": "listings", "in_response_to": mid,
         "entries": [
             {"layer": "B", "title": "a behaviour", "derives_from": ["I-01"]},
             {"layer": "A", "title": "its architecture", "derives_from": ["B-02"]},
         ]},
    )
    assert status >= 400
    assert "one layer" in json.dumps(payload)


def test_many_entries_at_one_layer_are_still_fine(store, prompts):
    """The rule is one layer, not one entry -- a derivation session serving
    six parents writes six entries."""
    mid = seed(store, prompts)
    status, _ = call(
        store, prompts, "POST", "/projects/m/amendments",
        {"slice": "listings", "in_response_to": mid,
         "entries": [
             {"layer": "B", "title": "one", "derives_from": ["I-01"]},
             {"layer": "B", "title": "two", "derives_from": ["I-01"]},
         ]},
    )
    assert status == 200


# -- the skills declaration --------------------------------------------------


def test_skills_declares_what_a_caller_should_have(store, prompts):
    """Not a shipping mechanism. There is no standard for sharing skills
    across this system yet, so this says which ones an effort against this
    unit expects and why, and leaves obtaining them to the caller."""
    status, payload = call(store, prompts, "GET", "/skills")
    assert status == 200
    assert payload["unit"] == UNIT_NAME
    names = {s["name"] for s in payload["skills"]}
    assert {"wayfinder", "grilling", "research", "prototype"} <= names
    for skill in payload["skills"]:
        assert skill["why"], skill["name"]
        assert skill["shipped_by_this_unit"] is False


def test_skills_points_at_the_tier_that_explains_the_effort(store, prompts):
    _status, payload = call(store, prompts, "GET", "/skills")
    assert payload["prompt"] == "/prompts/wayfinding"


def test_the_wayfinding_tier_is_servable(store):
    status, body = call(store, Path("prompts"), "GET", "/prompts/wayfinding")
    assert status == 200
    assert "One map per layer" in body


def test_reference_is_the_authoring_contract_now(store):
    """It used to carry an intake interview. `grilling` owns that."""
    _status, body = call(store, Path("prompts"), "GET", "/prompts/reference")
    assert "one layer, not one entry" in body
    assert "intake interview" not in body.lower()


def test_docs_index_is_derived_from_the_files_this_repo_ships(store, prompts):
    status, payload = call(store, prompts, "GET", "/docs")
    assert status == 200
    assert payload["unit"] == UNIT_NAME
    names = [d["name"] for d in payload["docs"]]
    assert "unit_contract" in names and "readme" in names
    entry = next(d for d in payload["docs"] if d["name"] == "unit_contract")
    assert entry["bytes"] and entry["title"]


def test_get_doc_returns_markdown_and_refuses_anything_not_in_the_index(store, prompts):
    status, content_type, text = handle(
        "GET", "/docs/unit_contract", store, prompts, None
    )
    assert status == 200
    assert content_type.startswith("text/markdown")
    assert text.startswith("#")

    for name in ["nope", "..%2F..%2Funits.yaml", "pyproject"]:
        status, _ = call(store, prompts, "GET", f"/docs/{name}")
        assert status == 404


def test_every_declared_prompt_tier_ships_a_file():
    """A tier in PROMPT_TIERS with no file behind it serves a 404 to
    whoever asks for it -- and the caller that asks is another unit, so
    the failure is silent and remote. AU reads the insights tier."""
    from mu_spec.server import PROMPT_TIERS

    prompts_dir = Path(__file__).resolve().parent.parent / "prompts"
    missing = [t for t in PROMPT_TIERS if not (prompts_dir / f"{t}.md").is_file()]
    assert not missing, f"declared but not shipped: {missing}"


def test_analytics_tier_is_served():
    """MS-75 (R-Q11): deep analysis of mu-spec's tool calls happens in the log
    unit; this tier says how to aggregate them there."""
    from mu_spec.server import read_prompt

    text = read_prompt(Path(__file__).resolve().parent.parent / "prompts", "analytics")
    assert text and "tool_call" in text and "/aggregate" in text


# -- intra-amendment references ---------------------------------------------
#
# Identifiers are allocated at commit time, so a session writing a block of
# entries cannot name the ones it is creating. Before placeholders it had two
# options and both were wrong: guess (a guess landing on a real but different
# identifier is structurally sound and semantically false, and no gate can
# tell), or omit the horizontal edges and put the ordering in prose.


def test_a_staged_entry_can_be_referenced_by_position(store, prompts):
    mid = seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "A seller lists an item",
                 "derives_from": ["I-01"]},
                {"layer": "B", "title": "A listing can be withdrawn",
                 "derives_from": ["I-01"], "depends_on": ["#0"]},
            ],
        },
    )
    assert status == 200, payload
    created = payload["created"]
    assert len(created) == 2
    _, entry = call(store, prompts, "GET", f"/projects/m/entries/{created[1]}")
    assert entry["depends_on"] == [created[0]]


def test_a_placeholder_past_the_end_of_the_batch_is_refused(store, prompts):
    mid = seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "A seller lists an item",
                 "derives_from": ["I-01"], "depends_on": ["#7"]},
            ],
        },
    )
    assert status == 400
    assert "#7" in payload["error"]


def test_a_placeholder_may_not_be_used_for_a_vertical_edge(store, prompts):
    """derives_from points exactly one layer up, and every entry in one
    amendment sits at the same layer -- so a sibling is never a legal
    parent. Refused by name rather than left to the orphan gate, because the
    gate's message would describe a broken edge instead of the mistake."""
    mid = seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "A seller lists an item",
                 "derives_from": ["I-01"]},
                {"layer": "B", "title": "A listing can be withdrawn",
                 "derives_from": ["#0"]},
            ],
        },
    )
    assert status == 400
    assert "derives_from" in payload["error"]


def test_a_placeholder_may_not_point_at_itself(store, prompts):
    mid = seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "A seller lists an item",
                 "derives_from": ["I-01"], "depends_on": ["#0"]},
            ],
        },
    )
    assert status == 400
    assert "itself" in payload["error"]


# -- a slice is ratified into existence, never mentioned into it ------------


def test_an_amendment_naming_an_unratified_slice_is_refused(store, prompts):
    """A slice is expensive to get wrong -- slices split and never merge --
    so it comes from ratification or from a split, never from a session
    typing a name. Before this, a typo created an eighth slice and the first
    sign of it was the wave order."""
    mid = seed(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listingz",
            "in_response_to": mid,
            "entries": [
                {"layer": "B", "title": "A seller lists an item",
                 "derives_from": ["I-01"]},
            ],
        },
    )
    assert status == 400
    assert "listingz" in payload["error"]


# -- splitting a slice ------------------------------------------------------


def column(store, prompts, mid, slice_name="listings"):
    """One more complete vertical column inside an existing slice, so there
    is something a split can take out."""
    out = []
    parent = "I-01"
    for layer, title in (
        ("B", "A seller lists an item"),
        ("A", "Listings are written through one writer"),
        ("S", "Use the stdlib json module"),
    ):
        _, payload = call(
            store,
            prompts,
            "POST",
            "/projects/m/amendments",
            {
                "slice": slice_name,
                "in_response_to": mid,
                "entries": [
                    comply({"layer": layer, "title": title, "derives_from": [parent]})
                ],
            },
        )
        parent = payload["created"][0]
        out.append(parent)
    return out


def test_a_slice_splits_into_a_new_one_without_renumbering(store, prompts):
    mid = seed(store, prompts)
    moved = column(store, prompts, mid)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/slices/listings/split",
        {"into": "discovery", "members": moved},
    )
    assert status == 200, payload
    assert payload["source"] == "listings"
    assert payload["into"] == "discovery"
    assert payload["moved"] == sorted(moved)

    _, spine = call(store, prompts, "GET", "/projects/m/spine")
    owner = {r["id"]: r["slice"] for r in spine["spine"]}
    for identifier in moved:
        assert owner[identifier] == "discovery"
    assert owner["B-01"] == "listings"


def test_a_slice_may_not_be_split_into_an_existing_one(store, prompts):
    """That is a merge, and merging destroys identifier locality. There is
    deliberately no API for it, in either direction."""
    mid = seed(store, prompts)
    moved = column(store, prompts, mid)
    call(
        store,
        prompts,
        "POST",
        "/projects/m/slices/listings/split",
        {"into": "discovery", "members": moved},
    )
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/slices/listings/split",
        {"into": "discovery", "members": ["B-01"]},
    )
    assert status == 400
    assert "merge" in payload["error"]


def test_splitting_an_unknown_slice_is_refused(store, prompts):
    seed(store, prompts)
    status, _ = call(
        store,
        prompts,
        "POST",
        "/projects/m/slices/nope/split",
        {"into": "discovery", "members": ["B-01"]},
    )
    assert status == 400


def test_splitting_something_the_slice_does_not_own_is_refused(store, prompts):
    mid = seed(store, prompts)
    column(store, prompts, mid)
    status, _ = call(
        store,
        prompts,
        "POST",
        "/projects/m/slices/listings/split",
        {"into": "discovery", "members": ["I-01"]},
    )
    assert status == 400


def test_split_slice_is_declared_as_a_tool(store, prompts):
    _, payload = call(store, prompts, "GET", "/tools")
    names = {t["name"] for t in payload["tools"]}
    assert "split_slice" in names


def test_a_split_that_would_create_a_cycle_is_refused(store, prompts):
    """Two halves that referred to each other inside one slice become two
    slices referring to each other. The manifest is written only after the
    projected graph is checked, because the repair for a cycle introduced
    here would be a merge -- the one operation that does not exist."""
    mid = seed(store, prompts)

    def amend(entry):
        _, payload = call(
            store,
            prompts,
            "POST",
            "/projects/m/amendments",
            {"slice": "listings", "in_response_to": mid, "entries": [comply(entry)]},
        )
        return payload["created"][0]

    b2 = amend({"layer": "B", "title": "A seller is paid", "derives_from": ["I-01"]})
    # A-01 (staying) needs A-02 (leaving) -- listings will depend on discovery.
    a2 = amend({"layer": "A", "title": "Payouts run nightly", "derives_from": [b2]})
    amend({"layer": "A", "title": "Search reads the ledger",
           "derives_from": ["B-01"], "depends_on": [a2], "supersedes": "A-01"})
    # S-02 (leaving) needs S-01 (staying) -- discovery will depend on listings.
    s2 = amend({"layer": "S", "title": "ledger.py", "derives_from": [a2],
                "depends_on": ["S-01"]})

    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/slices/listings/split",
        {"into": "discovery", "members": [a2, s2]},
    )
    assert status == 409, payload
    assert payload["split"] is False
    assert payload["slice_findings"]

    # And nothing moved: the manifest is untouched by a refused split.
    _, spine = call(store, prompts, "GET", "/projects/m/spine")
    assert {r["slice"] for r in spine["spine"] if r["slice"]} == {"listings"}


def test_ratifying_files_behaviour_under_the_slice_it_was_given(store, prompts):
    """Behaviour is written before slicing exists, so it lands in a holding
    file. Ratification gives it an owner -- and must move it, or the file it
    sits in disagrees with the manifest that owns it. Latent until something
    rewrites a slice's file from membership, at which point the entry is in
    two files and the graph refuses to load at all."""
    _, msg = post(store, prompts, "initiate", "a marketplace", project="m")
    mid = msg["message_id"]
    call(store, prompts, "POST", "/projects", {"project": "m", "in_response_to": mid})
    call(store, prompts, "POST", "/projects/m/amendments",
         {"in_response_to": mid,
          "entries": [{"layer": "I", "title": "Buyers can find sellers"}]})
    call(store, prompts, "POST", "/projects/m/amendments",
         {"in_response_to": mid,
          "entries": [
              {"layer": "B", "title": "search", "derives_from": ["I-01"]},
              {"layer": "B", "title": "filter", "derives_from": ["I-01"]},
          ]})

    held = store.root() / "m" / "behaviour" / "_unassigned.jsonl"
    assert held.exists() and "B-01" in held.read_text(encoding="utf-8")

    call(store, prompts, "POST", "/projects/m/slicing/proposal",
         {"proposal": {"listings": ["B-01"], "filters": ["B-02"]}})
    assert call(store, prompts, "POST", "/projects/m/slicing/proposal/ratify", {})[0] == 200

    # The holding file no longer claims what now has an owner.
    assert "B-01" not in held.read_text(encoding="utf-8")
    assert "B-01" in (store.root() / "m" / "behaviour" / "listings.jsonl").read_text(encoding="utf-8")

    # And the graph still loads, with each entry exactly once.
    status, spine = call(store, prompts, "GET", "/projects/m/spine")
    assert status == 200, spine
    ids = [r["id"] for r in spine["spine"]]
    assert sorted(ids) == ["B-01", "B-02", "I-01"]


def test_a_split_after_ratification_does_not_duplicate_held_behaviour(store, prompts):
    """The path that made the bug above visible: split_slice rewrites a
    slice's files from membership, so an entry still sitting in the holding
    file ends up in both."""
    _, msg = post(store, prompts, "initiate", "a marketplace", project="m")
    mid = msg["message_id"]
    call(store, prompts, "POST", "/projects", {"project": "m", "in_response_to": mid})
    call(store, prompts, "POST", "/projects/m/amendments",
         {"in_response_to": mid,
          "entries": [{"layer": "I", "title": "Buyers can find sellers"}]})
    call(store, prompts, "POST", "/projects/m/amendments",
         {"in_response_to": mid,
          "entries": [
              {"layer": "B", "title": "search", "derives_from": ["I-01"]},
              {"layer": "B", "title": "filter", "derives_from": ["I-01"]},
          ]})
    call(store, prompts, "POST", "/projects/m/slicing/proposal",
         {"proposal": {"listings": ["B-01", "B-02"]}})
    call(store, prompts, "POST", "/projects/m/slicing/proposal/ratify", {})

    status, payload = call(store, prompts, "POST",
        "/projects/m/slices/listings/split", {"into": "filters", "members": ["B-02"]})
    assert status == 200, payload

    status, spine = call(store, prompts, "GET", "/projects/m/spine")
    assert status == 200, spine
    ids = [r["id"] for r in spine["spine"]]
    assert len(ids) == len(set(ids)), f"duplicated: {ids}"


# -- work units: cutting, reading, and being handed one ----------------------


def _unsound(store, prompts, mid):
    """Retire B-01, leaving A-01 derived from an entry that no longer lives.

    The same path the slice-context tests use: this is what "unsound" looks
    like when it happens for real, rather than a hand-built broken file.
    """
    _, msg = legacy(store, prompts, "correction", "ranking is wrong")
    call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "slice": "listings",
            "in_response_to": msg["message_id"],
            "entries": [
                {
                    "layer": "B",
                    "title": "ranked by rating",
                    "derives_from": ["I-01"],
                    "supersedes": "B-01",
                }
            ],
        },
    )
    return mid


def test_cutting_with_no_modules_declared_is_refused(store, prompts):
    """A cut with no write sets is not a cut -- it is a list of entries
    nobody can be handed. And the refusal has to say which entries have no
    module, because "declare some modules" without naming them leaves the
    person who cannot cut with nowhere to start."""
    seed(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/units/cut", {})
    assert status == 409
    assert payload["cut"] is False
    assert "module" in payload["reason"]
    assert payload["unimplemented"] == ["S-01"]


def test_cutting_an_unsound_graph_is_refused_before_the_module_check(
    store, prompts
):
    """The two refusals are not interchangeable. Modules are declared here,
    so the only thing left to object to is the broken chain -- and a cut
    taken from one would hand out work derived from a retired entry."""
    mid = seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "search/index.py", "implements": ["S-01"]})
    _unsound(store, prompts, mid)
    status, payload = call(store, prompts, "POST", "/projects/m/units/cut", {})
    assert status == 409
    assert payload["cut"] is False
    assert "unsound" in payload["reason"]
    assert payload["gates"]["sound"] is False


def test_a_successful_cut_returns_the_units_and_a_sequence_number(
    store, prompts
):
    """The sequence number is how a piece of work handed out later can be
    traced back to the projection it came from."""
    _implemented(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/units/cut",
                           {"note": "first"})
    assert status == 200
    assert payload["cut"] is True
    assert payload["seq"] == 1
    assert payload["note"] == "first"
    assert sorted(m for u in payload["units"] for m in u["modules"]) == [
        "payouts/ledger.py",
        "payouts/nightly.py",
        "search/index.py",
    ]


def test_re_cutting_with_nothing_changed_writes_no_unit_bodies(store, prompts):
    """The carry-forward rule, and the reason the log is a log rather than a
    series of snapshots: a cut names every unit it holds but stores a body
    only for the ones that moved, so re-cutting -- which is free and
    expected -- does not rewrite the whole projection every time."""
    _implemented(store, prompts)
    call(store, prompts, "POST", "/projects/m/units/cut", {"note": "first"})
    call(store, prompts, "POST", "/projects/m/units/cut", {"note": "again"})

    lines = store.units_path("m").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert set(first["units"]) == set(first["members"])
    assert second["members"] == first["members"]
    assert second["units"] == {}


def test_units_before_any_cut_still_shows_the_live_projection(store, prompts):
    """A person deciding whether to cut needs to see what a cut would
    contain. Refusing to answer until one has been taken would make the
    decision unmakeable."""
    _implemented(store, prompts)
    status, payload = call(store, prompts, "GET", "/projects/m/units")
    assert status == 200
    assert payload["cut"] is None
    assert payload["drift"] is None
    assert sorted(m for u in payload["live"]["units"] for m in u["modules"]) == [
        "payouts/ledger.py",
        "payouts/nightly.py",
        "search/index.py",
    ]


def test_units_after_a_cut_attaches_drift_and_reports_nothing_moved(
    store, prompts
):
    """Drift is attached rather than left to a second call, because the only
    caller that wants the cut wants to know whether it is still current."""
    _implemented(store, prompts)
    _, cut = call(store, prompts, "POST", "/projects/m/units/cut", {})
    _, payload = call(store, prompts, "GET", "/projects/m/units")
    assert payload["cut"]["seq"] == 1
    drift = payload["drift"]
    assert sorted(drift["unchanged"]) == sorted(u["key"] for u in cut["units"])
    assert drift["changed"] == []
    assert drift["edges_changed"] is False


def test_two_entries_in_one_file_are_two_units_over_one_write_set(store, prompts):
    """One file, two contracts, two tickets. They hand out the same write set
    and neither is an order on the other, so what stops them colliding is
    `overlap` -- which the unit view has to carry, or a dispatcher has no way
    to know not to run them together."""
    _one_column_two_specs(store, prompts)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "core.py", "implements": ["S-01", "S-02"]})
    status_a, by_first = call(store, prompts, "GET", "/projects/m/units/S-01")
    status_b, by_second = call(store, prompts, "GET", "/projects/m/units/S-02")
    assert (status_a, status_b) == (200, 200)
    assert by_first["unit"]["key"] == "S-01"
    assert by_second["unit"]["key"] == "S-02"
    assert by_first["write_set"] == by_second["write_set"] == ["core.py"]
    assert by_first["unit"]["entries"] == ["S-01"]
    assert by_first["overlap"] == ["S-02"]
    assert by_second["overlap"] == ["S-01"]
    assert by_first["follows"] == [] and by_second["follows"] == []


def test_no_tool_promises_that_units_never_share_a_file(store, prompts):
    """The grain changed and this sentence did not, for one commit: a caller
    reading `get_work_unit` was told its write set was disjoint from every
    other unit's by construction. That is now the opposite of true, and an
    agent trusting it runs two overlapping units at once and collides.

    A stale description is worse than a missing one, because a caller acts on
    it. The units tools are the ones that make claims about the grain, so
    they are the ones held to it -- `get_slice_context` still says a SLICE's
    files are not disjoint, which remains true and is the reason a slice is
    not a branch scope."""
    _, payload = call(store, prompts, "GET", "/tools")
    claims = [
        "disjoint from every other",
        "maximal connected",
        "cannot touch the same file",
        "no two units share",
    ]
    for entry in payload["tools"]:
        if not entry["name"].endswith(("work_unit", "units")):
            continue
        low = entry["description"].lower()
        for claim in claims:
            assert claim not in low, f"{entry['name']} still promises: {claim}"


def test_no_docstring_promises_that_units_never_share_a_file():
    """The same sentence, one layer down, survived the commit that fixed the
    manifest: `get_work_unit`'s own docstring went on calling its write set
    "disjoint from every other unit's" while the comment sixty lines below it
    explained why eight units write `server.py`. The test above only ever
    read `/tools`, so the contradiction sat in the file the next developer
    reads first.

    Held to the same claims, on the two docstrings that describe a unit's
    write set to whoever is about to build one. Two things are deliberately
    not caught. The slice wording: "a slice's files are not disjoint from
    other slices'" is still true, and is the reason a slice is not a branch
    scope. And `units.__doc__`, which names maximal-connected in order to
    record that it lost and why -- a module explaining the replaced grain is
    the opposite of a stale promise, and a guard that cannot tell the
    difference would pressure someone into deleting the explanation."""
    from mu_spec import service, storage

    claims = (
        "disjoint from every other",
        "maximal connected",
        "cannot touch the same file",
        "no two units share",
        "no file is in two units",
    )
    described = {
        "service.get_work_unit": service.get_work_unit.__doc__,
        "storage.set_module": storage.ProjectStore.set_module.__doc__,
    }
    for where, doc in described.items():
        low = (doc or "").lower()
        for claim in claims:
            assert claim not in low, f"{where} still promises: {claim}"


def test_the_unit_tool_names_what_it_actually_returns(store, prompts):
    """A model picks its next call from these descriptions and nothing else.
    Three fields carry the whole of the new model -- what may not run beside
    this, what else its files must hold, and how big it is -- and a field
    nobody is told about is a field nobody reads."""
    _implemented(store, prompts)
    _, payload = call(store, prompts, "GET", "/tools")
    entry = next(t for t in payload["tools"] if t["name"] == "get_work_unit")
    for field in ("overlap", "file_scope", "follows", "write_set", "size"):
        assert field in entry["description"], f"get_work_unit never mentions {field}"

    # The route accepts a unit key as well as a member entry, and a caller
    # only learns that from here. The fix is worth nothing undiscovered: a
    # consumer iterating the listing's keys would still reach for
    # `entries[0]`, or try the key, fail, and reason about the failure.
    described = entry["description"] + entry["input_schema"]["properties"][
        "entry"
    ].get("description", "")
    # `-T`, the current spelling. This asserted `:T` for a week after the
    # separator changed, so the manifest taught every agent a key the route
    # no longer writes.
    assert "-T`" in described, "the test-unit key form is undocumented"
    assert "`:T`" not in described, "the manifest still teaches the old key"
    assert "key" in described.lower(), "get_work_unit never mentions a unit key"

    _, unit = call(store, prompts, "GET", "/projects/m/units/S-01")
    for field in ("overlap", "file_scope", "follows", "write_set"):
        assert field in unit, f"the response lost {field}"


def test_a_unit_is_handed_the_other_contracts_its_files_must_serve(store, prompts):
    """A unit is one contract; a file is not. Whichever unit reaches a file
    while it is still empty decides its shape -- a class or loose functions,
    what it is called, what the constructor takes -- and none of that is in
    the one entry it holds. Without this the other claimants inherit an
    invention made from a fraction of the information, and their scenarios
    then pin it permanently."""
    _one_column_two_specs(store, prompts)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "core.py", "implements": ["S-01", "S-02"]})
    _, payload = call(store, prompts, "GET", "/projects/m/units/S-01")

    scope = payload["file_scope"]
    assert list(scope) == ["core.py"]
    (other,) = scope["core.py"]
    assert other["id"] == "S-02"
    assert other["unit"] == "S-02"
    # The body, not a stub: the shape has to serve this contract, so whoever
    # designs the file has to be able to read it.
    assert "body" in other


def test_a_file_this_unit_alone_claims_contributes_no_scope(store, prompts):
    """Empty rather than absent-or-noisy. A unit owning every file it holds
    has nothing to design around, and saying so with an empty map keeps the
    caller from having to tell "no co-claimants" from "not computed"."""
    _implemented(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/units/S-01")
    assert payload["file_scope"] == {}


def test_file_scope_never_includes_the_units_own_entries(store, prompts):
    """It answers "what else must this file serve", so the entries already in
    hand are not part of the answer. Including them would read as a second,
    disagreeing copy of the unit's own entry list."""
    _one_column_two_specs(store, prompts)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "core.py", "implements": ["S-01", "S-02"]})
    _, payload = call(store, prompts, "GET", "/projects/m/units/S-02")
    ids = [v["id"] for v in payload["file_scope"]["core.py"]]
    assert ids == ["S-01"]
    assert "S-02" not in ids


def test_a_work_units_write_set_is_module_paths_not_entry_ids(store, prompts):
    """The write set is what a branch may edit, so it has to be files. An
    entry identifier is not something a diff can be audited against."""
    _implemented(store, prompts)
    _, payload = call(store, prompts, "GET", "/projects/m/units/S-01")
    assert payload["write_set"] == ["search/index.py"]
    assert payload["audit"]["editable_paths"] == ["search/index.py"]


def test_an_entry_no_module_implements_has_no_work_unit(store, prompts):
    """A spec entry is stated and nothing was built for it. Inventing an empty
    unit would hand someone a branch with no files in it; the honest answer
    is that this entry is in no piece of work yet."""
    mid = _implemented(store, prompts)
    _spec_in(store, prompts, mid, "payouts", "not built yet", "A-02")  # S-04, no module
    status, payload = call(store, prompts, "GET", "/projects/m/units/S-04")
    assert status == 400
    assert "no work unit" in payload["error"]
    assert "nothing implements" in payload["error"]


def test_a_work_unit_is_refused_when_the_graph_is_unsound(store, prompts):
    """Same reason nothing else is issued from a broken chain: the code
    would be derived from a retired entry."""
    mid = _implemented(store, prompts)
    _unsound(store, prompts, mid)
    status, payload = call(store, prompts, "GET", "/projects/m/units/S-01")
    assert status == 409
    assert payload["issued"] is False
    assert payload["gates"]["sound"] is False


def test_listing_cuts_reports_each_cuts_header(store, prompts):
    """Which cut a piece of work came from is answerable later only because
    this log exists -- the graph cannot recover it."""
    _implemented(store, prompts)
    call(store, prompts, "POST", "/projects/m/units/cut", {"note": "first"})
    call(store, prompts, "POST", "/projects/m/units/cut", {"note": "second"})
    status, payload = call(store, prompts, "GET", "/projects/m/units/cuts")
    assert status == 200
    assert [(c["seq"], c["note"]) for c in payload["cuts"]] == [
        (1, "first"),
        (2, "second"),
    ]
    assert all(c["units"] == 3 for c in payload["cuts"])


def test_a_unit_that_depends_on_another_reports_it_in_follows(store, prompts):
    """Disjoint files are not independence. S-03 depends on S-01, so the
    ledger's unit waits for the index's -- and the direction matters: the
    index waits for nobody, and saying otherwise would serialise work that
    could have run at the same time."""
    _implemented(store, prompts)
    _, ledger = call(store, prompts, "GET", "/projects/m/units/S-03")
    _, index = call(store, prompts, "GET", "/projects/m/units/S-01")
    assert ledger["follows"] == [index["unit"]["key"]]
    assert index["follows"] == []


# -- tests as entries --------------------------------------------------------


def _scenario(store, prompts, mid, judges="S-01", title="the empty case",
              purpose="", **outer):
    """Write one scenario. `outer` goes on the amendment itself, which is how
    a test can try to hand one a slice it must not have."""
    return call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "in_response_to": mid,
            "entries": [
                {
                    "layer": "T",
                    "title": title,
                    "purpose": purpose,
                    "body": f"observe: {title}",
                    "derives_from": [judges],
                }
            ],
            **outer,
        },
    )


def test_a_scenario_is_admitted_at_the_test_layer(store, prompts):
    mid = _implemented(store, prompts)
    status, payload = _scenario(
        store, prompts, mid, purpose="the boundary nobody documents"
    )
    assert status == 200
    assert payload["created"] == ["T-01"]

    _, entry = call(store, prompts, "GET", "/projects/m/entries/T-01")
    assert entry["derives_from"] == ["S-01"]
    assert entry["purpose"] == "the boundary nobody documents"
    assert entry["layer"] == "test"


def test_a_scenario_takes_no_slice(store, prompts):
    """Its column is the column of the spec entry it derives from, resolved
    from the graph. A second copy here is what goes stale the first time a
    slice splits."""
    mid = _implemented(store, prompts)
    status, payload = _scenario(store, prompts, mid, slice="listings")
    assert status == 400
    assert "no slice" in payload["error"]


def test_a_scenario_may_not_judge_two_contracts(store, prompts):
    mid = _implemented(store, prompts)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/amendments",
        {
            "in_response_to": mid,
            "entries": [
                {
                    "layer": "T",
                    "title": "two at once",
                    "derives_from": ["S-01", "S-03"],
                }
            ],
        },
    )
    assert status == 409
    assert payload["admitted"] is False


def test_an_untested_spec_entry_is_reported_and_the_graph_stays_sound(
    store, prompts
):
    """The distinction the whole layer placement exists for: a spec entry
    with no scenario is INCOMPLETE, never unsound. Work is still issued."""
    _implemented(store, prompts)
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    kinds = {(f["kind"], f["id"]) for f in gates["findings"]}
    assert ("untested", "S-01") in kinds
    assert gates["sound"] is True

    status, _ = call(store, prompts, "GET", "/projects/m/units/S-01")
    assert status == 200


def test_a_module_may_not_implement_a_spec_and_a_test_entry(store, prompts):
    """The rule the separation rests on. One mixed file merges the test unit
    into the implementation unit and the disjoint write sets stop being a
    property of the grouping."""
    mid = _implemented(store, prompts)
    _scenario(store, prompts, mid)
    status, payload = call(
        store,
        prompts,
        "POST",
        "/projects/m/modules",
        {"path": "mixed.py", "implements": ["S-01", "T-01"]},
    )
    assert status == 400
    assert "both spec and test" in payload["error"]


def test_the_implementation_unit_follows_the_unit_holding_its_scenarios(
    store, prompts
):
    """Documentation first, tests second, code last -- ordered rather than
    asked for. The test unit is a root, so it lands in wave 0."""
    mid = _implemented(store, prompts)
    _scenario(store, prompts, mid)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "tests/test_index.py", "implements": ["T-01"]})

    _, impl = call(store, prompts, "GET", "/projects/m/units/S-01")
    _, tests = call(store, prompts, "GET", "/projects/m/units/T-01")

    assert tests["unit"]["tests"] is True
    assert impl["unit"]["tests"] is False
    assert tests["unit"]["key"] in impl["follows"]
    assert impl["unit"]["key"] in tests["followed_by"]
    assert tests["write_set"] == ["tests/test_index.py"]

    _, units_view = call(store, prompts, "GET", "/projects/m/units")
    wave_zero = units_view["live"]["waves"][0]["units"]
    assert tests["unit"]["key"] in wave_zero


def test_a_unit_carries_the_scenarios_to_run_and_the_ones_not_built_yet(
    store, prompts
):
    """The difference between a red suite everyone ignores and a signal. A
    scenario with no module is not yet expected to pass, so it is reported
    apart and orders nothing."""
    mid = _implemented(store, prompts)
    _scenario(store, prompts, mid, title="the empty case")
    _scenario(store, prompts, mid, title="the duplicate case")
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "tests/test_index.py", "implements": ["T-01"]})

    _, impl = call(store, prompts, "GET", "/projects/m/units/S-01")
    assert [t["id"] for t in impl["tests"]] == ["T-01"]
    assert impl["tests"][0]["modules"] == ["tests/test_index.py"]
    assert impl["tests"][0]["judges"] == "S-01"
    assert impl["tests_pending"] == ["T-02"]


def test_the_module_list_reports_both_halves_of_coverage(store, prompts):
    mid = _implemented(store, prompts)
    _scenario(store, prompts, mid)
    _, payload = call(store, prompts, "GET", "/projects/m/modules")
    assert payload["untested"] == ["S-02", "S-03"]
    assert payload["unimplemented_tests"] == ["T-01"]


def test_scenarios_can_be_asked_for_on_their_own(store, prompts):
    """Found by running it, not by reading it. Every other request type
    stops at spec, so a fresh ask for scenarios had nowhere to originate and
    'write the tests for S-01' was refused outright. Writing them as part
    of the feature that created the spec always worked -- once a request has
    produced entries, propagation is unrestricted -- but the standalone ask
    is the ordinary case for a contract specified before anyone said how it
    could fail.

    Originating at T is not a hole in the rule that a change may not enter
    below its cause: a scenario adds no claim to the derivation chain, so
    there is nothing above it that could then be contradicted.
    """
    _implemented(store, prompts)
    status, msg = legacy(store, prompts, "verification", "say how search fails")
    assert status == 201

    status, payload = _scenario(store, prompts, msg["message_id"])
    assert status == 200
    assert payload["created"] == ["T-01"]


def test_an_observation_still_creates_nothing(store, prompts):
    """The new type widens what may be asked for, not who may write. A
    comment originates nothing, at T or anywhere else."""
    _implemented(store, prompts)
    _, msg = legacy(store, prompts, "comment", "is the empty query handled?")
    status, payload = _scenario(store, prompts, msg["message_id"])
    assert status == 400
    assert "never creates entries" in payload["error"]


def _issue_on(store, prompts, target):
    _, iss = call(store, prompts, "POST", "/projects/m/issues",
                  {"target": target, "kind": "additive", "claim": "say how it fails"})
    return iss["id"]


def test_a_scenario_is_asked_for_by_an_issue_on_the_spec(store, prompts):
    """MS-50 retired `verification` for new posts; its door is now an
    additive issue against the S entry (IM-Q1). The fix starts at T, not at
    the target's layer, for the old type's reason: a scenario adds no claim."""
    _implemented(store, prompts)
    status, payload = _scenario(store, prompts, _issue_on(store, prompts, "S-01"))
    assert status == 200, payload
    assert payload["created"] == ["T-01"]


def test_a_scenario_from_an_issue_must_judge_its_target(store, prompts):
    _implemented(store, prompts)
    iid = _issue_on(store, prompts, "S-01")
    status, payload = _scenario(store, prompts, iid, judges="S-02")
    assert status == 400
    assert "S-01" in payload["error"]


def test_only_a_spec_issue_may_start_at_test(store, prompts):
    _implemented(store, prompts)
    status, payload = _scenario(store, prompts, _issue_on(store, prompts, "A-01"),
                                judges="S-01")
    assert status == 400


# -- the tool manifest -------------------------------------------------------


def _tools(store, prompts):
    _, payload = call(store, prompts, "GET", "/tools")
    return {t["name"]: t for t in payload["tools"]}


def _props(tool):
    return (tool.get("input_schema") or {}).get("properties", {})


def test_every_closed_vocabulary_reaches_the_manifest(store, prompts):
    """The bug this exists for: a `verification` request type was added and
    the manifest went on listing five types, so the one tool a caller uses to
    ask for anything could not tell them scenarios were askable. A retyped
    vocabulary drifts from the one that decides -- which is the argument this
    unit makes about its own graph, and the manifest is not exempt.

    Sourced from the defining module, so adding a value updates the manifest
    by construction and this test only fails if someone re-hardcodes one.
    """
    from mu_spec.identifiers import ALL_LAYERS
    from mu_spec.inbox import TYPES
    from mu_spec.issues import KINDS, STATUSES
    from mu_spec.lifecycle import KINDS as EVENT_KINDS

    t = _tools(store, prompts)
    expected = {
        ("post_request", "type"): sorted(t for t in TYPES if TYPES[t].accepts_new),
        ("list_requests", "type"): sorted(TYPES),
        ("raise_issue", "kind"): sorted(KINDS),
        # `all`: every status, the default before MS-83 flipped it to open.
        ("list_issues", "status"): sorted((*STATUSES, "all")),
        ("list_events", "kind"): sorted(EVENT_KINDS),
        ("get_spine", "layer"): sorted(ALL_LAYERS),
        ("review_layer", "layer"): sorted(ALL_LAYERS),
    }
    for (name, prop), values in expected.items():
        schema = _props(t[name]).get(prop, {})
        assert sorted(schema.get("enum", [])) == values, f"{name}.{prop}"


def test_the_request_types_are_described_not_just_enumerated(store, prompts):
    """An enum constrains the call; it does not say which value to pick. The
    prose is generated from the same source, so a new type arrives in both."""
    from mu_spec.inbox import TYPES

    desc = _tools(store, prompts)["post_request"]["description"]
    for name in TYPES:
        assert (f"{name} (" in desc) == TYPES[name].accepts_new, name


def test_a_human_ruling_is_never_offered_as_a_tool(store, prompts):
    """Ratifying a slicing, rejecting one, and cutting work units are all
    decisions a person makes. The routes exist and a human surface calls
    them; declaring them here would offer a model the ruling itself. Every
    gate can be green while the author is still revising, so a session that
    could cut would be deciding on someone's behalf that they had finished.
    """
    names = set(_tools(store, prompts))
    for withheld in ("ratify", "reject_proposal", "cut_units"):
        assert withheld not in names

    # ...and they are still reachable, because enclosure is a process
    # boundary rather than a secret.
    mid = seed(store, prompts)
    status, _ = call(store, prompts, "POST", "/projects/m/units/cut", {})
    assert status in (200, 409), "the route must exist"
    assert mid


def test_no_tool_leaves_a_writing_parameter_undescribed(store, prompts):
    """A caller builds the call from the description plus the schema. A
    parameter that appears in neither is one it has to invent."""
    for tool in _tools(store, prompts).values():
        desc = tool["description"]
        for prop, schema in _props(tool).items():
            if prop in ("project", "slice", "mid", "iid", "id", "entry", "name"):
                continue            # path substitutions, named by the path
            documented = prop in desc or "enum" in schema
            assert documented, f"{tool['name']}.{prop} is undocumented"


# -- the remote a project's tickets go to -----------------------------------


def test_the_repo_is_readable_and_absent_by_default(store, prompts):
    _two_columns(store, prompts)
    status, payload = call(store, prompts, "GET", "/projects/m/repo")
    assert (status, payload["repo"]) == (200, None)


def test_setting_the_repo_normalises_and_reports_what_was_stored(store, prompts):
    _two_columns(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/repo",
                           {"repo": "https://github.com/andrii-mazurchuk/dark.git"})
    assert (status, payload["repo"]) == (200, "andrii-mazurchuk/dark")

    _, read = call(store, prompts, "GET", "/projects/m/repo")
    assert read["repo"] == "andrii-mazurchuk/dark"


def test_a_repo_that_is_not_a_repository_is_refused_with_the_reason(store, prompts):
    _two_columns(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/repo",
                           {"repo": "not a repo"})
    assert status == 400
    assert "owner/name" in payload["error"]


def test_setting_the_repo_is_not_offered_to_an_agent(store, prompts):
    """Which repository a project ships to is a deployment decision, so the
    write is withheld from the manifest for the same reason `cut_units` and
    `ratify` are -- a session that could set it would be choosing on
    somebody's behalf where several hundred issues land.

    The read is offered: an agent verifying that a project is configured
    before anything is emitted is exactly the use this unit wants.
    """
    _, payload = call(store, prompts, "GET", "/tools")
    names = {t["name"] for t in payload["tools"]}
    assert "set_repo" not in names
    assert "get_repo" in names


# -- emitting tickets, as a tracked job -------------------------------------


def _emit_ready(store, prompts):
    """A sound project with a repo, a cut, and a token in the environment."""
    mid = _two_columns(store, prompts)
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "search/index.py", "implements": ["S-01"]})
    # MS-44: a cut refuses while any live spec entry has no module.
    call(store, prompts, "POST", "/projects/m/modules",
         {"path": "payouts/nightly.py", "implements": ["S-02"]})
    call(store, prompts, "POST", "/projects/m/repo", {"repo": "owner/name"})
    call(store, prompts, "POST", "/projects/m/units/cut", {"note": "ready"})
    return mid


class _Client:
    def __init__(self):
        self.created = []
        self.n = 0

    def create_issue(self, repo, title, body, labels=()):
        from mu_spec.github import Issue
        self.n += 1
        self.created.append(title)
        return Issue(id=900 + self.n, number=self.n, url=f"u/{self.n}")

    def add_blocked_by(self, repo, blocked_number, blocker_id):
        pass


def _emit_call(store, prompts, method, path, body=None, runs=None, client=None):
    from mu_spec.server import handle
    status, content_type, raw = handle(
        method, path, store, prompts, body, now_fn=lambda: 7.0,
        runs=runs, emit_client=client,
    )
    return status, (json.loads(raw) if content_type == "application/json" else raw)


def test_emitting_starts_a_job_and_returns_immediately(store, prompts, monkeypatch):
    """358 paced writes is about six minutes. A synchronous route would time out
    somewhere between the bridge and the browser, and a spinner is not the
    observability that was asked for."""
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    runs = Runs(spawn=lambda fn: fn())
    status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit",
                                 {}, runs=runs, client=_Client())
    assert status == 202, "accepted, not completed"
    assert payload["run_id"]
    assert payload["project"] == "m"


def test_a_press_naming_a_retired_id_is_a_400_before_any_job_starts(store, prompts, monkeypatch):
    """M27: refused synchronously -- a job that would only fail is not started."""
    from mu_spec import service
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    refused = [{"key": "S-01", "retired": "S-09", "successor": "S-10", "in": "S-01"}]
    monkeypatch.setattr(service, "_retired_citations", lambda *a, **k: refused)
    for runs in (Runs(spawn=lambda fn: fn()), None):
        client = _Client()
        status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit",
                                     {}, runs=runs, client=client)
        assert status == 400 and payload["refused"] == refused
        assert client.created == []


def test_units_whose_own_edges_loop_are_a_400_naming_the_cycle(store, prompts, monkeypatch):
    """The guard behind the gates: named, and no job is started for a press
    that would write nothing. (A merge-order loop never gets here.)"""
    from mu_spec import emit as emitting
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    monkeypatch.setattr(emitting, "merge_cycle", lambda *a: ["S-01", "S-02-T", "S-01"])
    for runs in (Runs(spawn=lambda fn: fn()), None):
        client = _Client()
        status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit",
                                     {}, runs=runs, client=client)
        assert status == 400 and payload["cycle"] == ["S-01", "S-02-T", "S-01"]
        assert "S-01 -> S-02-T -> S-01" in payload["reason"]
        assert client.created == []


def test_the_progress_of_a_run_is_readable(store, prompts, monkeypatch):
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    runs = Runs(spawn=lambda fn: fn())
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=runs,
               client=_Client())

    status, payload = _emit_call(store, prompts, "GET", "/projects/m/emit",
                                 runs=runs)
    assert status == 200
    assert payload["phase"] == "done"
    assert payload["total"] == payload["processed"]
    assert payload["created"] >= 1
    assert payload["result"]["emitted"] is True


def test_a_second_emission_while_one_runs_is_refused(store, prompts, monkeypatch):
    """Two runs would each read the emission log before the other wrote it and
    both create every issue."""
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    runs = Runs(spawn=lambda fn: None)  # never finishes
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=runs,
               client=_Client())
    status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit", {},
                                 runs=runs, client=_Client())
    assert status == 409
    assert "already running" in payload["error"]


def test_asking_for_progress_when_nothing_ran_says_so_rather_than_404(
    store, prompts
):
    """A run is in-process state, so after a restart there is none -- and the
    durable answer is the emission log. `running: false` says which."""
    from mu_spec.emit import Runs

    _emit_ready(store, prompts)
    status, payload = _emit_call(store, prompts, "GET", "/projects/m/emit?all=true",
                                 runs=Runs(spawn=lambda fn: fn()))
    assert status == 200
    assert payload["running"] is False
    assert payload["emissions"] == []


def test_progress_reports_what_previous_runs_emitted(store, prompts, monkeypatch):
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    runs = Runs(spawn=lambda fn: fn())
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=runs,
               client=_Client())
    # A fresh registry, as after a restart: the run is gone, the log is not.
    _, payload = _emit_call(store, prompts, "GET", "/projects/m/emit?all=true",
                            runs=Runs(spawn=lambda fn: fn()))
    assert payload["running"] is False
    assert payload["emissions"], "the log survives the run that wrote it"
    assert payload["emissions"][0]["issues"] >= 1


def test_emitting_is_not_offered_to_an_agent(store, prompts):
    """Several hundred issues appearing on a repository is a person's decision,
    withheld for exactly the reason `cut_units` and `ratify` are. Reading the
    progress is offered -- watching is not deciding."""
    _, payload = call(store, prompts, "GET", "/tools")
    names = {t["name"] for t in payload["tools"]}
    assert "emit_tickets" not in names
    assert "get_emission" in names


def test_config_declares_what_the_unit_reads(store, prompts):
    """`units.yaml` records what has been SET; it cannot record what the unit
    NEEDS, so a key nobody has set yet is invisible to the node. This endpoint
    is the missing half."""
    status, payload = call(store, prompts, "GET", "/config")
    assert status == 200
    assert payload["unit"] == UNIT_NAME
    by_name = {c["name"]: c for c in payload["config"]}
    token = by_name["MU_SPEC_GITHUB_TOKEN"]
    assert token["required"] is True
    assert token["secret"] is True
    assert token["default"] is None
    # A working default means the unit can do its job without it. Marking it
    # required makes the node's "required values missing" banner cry wolf.
    assert by_name["MU_SPEC_PORT"]["required"] is False
    assert by_name["MU_SPEC_PORT"]["default"] == "9006"
    for entry in payload["config"]:
        assert entry["description"], entry["name"]
        assert set(entry) == {"name", "description", "required", "secret", "default"}


def test_config_declares_every_variable_the_unit_reads(store, prompts):
    """A declaration that drifts from what the code reads tells the same lie
    forever. The list stays hand-written -- each entry needs a description a
    person can act on, and `required` is a judgement -- but completeness is
    mechanical, so it is checked mechanically."""
    read = set()
    for src in (Path("mu_spec")).glob("*.py"):
        read |= set(re.findall(r'os\.environ\.get\(\s*"([A-Z_]+)"', src.read_text()))
    read |= {service.TOKEN_ENV, main_mod.STATE_DIR_ENV}
    _status, payload = call(store, prompts, "GET", "/config")
    declared = {c["name"] for c in payload["config"]}
    assert read - declared == set(), "read but never declared"
    assert declared - read == set(), "declared but never read"


def test_config_never_carries_a_value(store, prompts, monkeypatch):
    """A declaration, not a delivery mechanism. Setting a value is the
    gateway's job; a unit that could read its own secret back out over HTTP
    has turned a declaration into a leak."""
    monkeypatch.setenv(service.TOKEN_ENV, "ghp_notasecretbutpretend")
    status, payload = call(store, prompts, "GET", "/config")
    assert status == 200
    assert "ghp_notasecretbutpretend" not in json.dumps(payload)
    for entry in payload["config"]:
        assert "value" not in entry and "set" not in entry


def test_config_is_not_offered_to_an_agent(store, prompts):
    """The node reads this to render its Settings page. It is infrastructure
    about the unit, not an operation on the graph."""
    _, payload = call(store, prompts, "GET", "/tools")
    assert "/config" not in {t["path"] for t in payload["tools"]}


def _page_post_paths() -> set[str]:
    """Every path the dashboard POSTs to, as an /actions path template.

    Extracted from the page rather than listed here: a list would be a second
    statement of the same fact, and the one that goes stale is the copy. Read
    from the page's source -- every write is a `post(...)` call in
    app/src/lib/api.ts (tests/test_dashboard.py holds it to one POST helper)
    -- because the built file is minified and its paths are no longer literal.
    """
    api = (Path(__file__).resolve().parent.parent / "app/src/lib/api.ts").read_text(encoding="utf-8")
    paths = set()
    for tpl in re.findall(r"\bpost\(\s*`([^`]*)`", api):
        # `projects/${enc(p)}/repo`  ->  projects/{project}/repo
        paths.add(re.sub(r"\$\{enc\(p\)\}", "{project}", tpl).rstrip("/"))
    return paths


def test_every_button_on_the_page_is_a_declared_action(store, prompts):
    """The node's proxy refuses an undeclared path with 405 BEFORE the unit is
    contacted, so an undeclared button is dead and this unit's own logs show
    nothing at all. Every POST the page makes must therefore be declared.

    Found the hard way: `set_repo` and `emit_tickets` were both undeclared,
    which made the Ship panel unpressable through the node while every test
    here passed and a direct call to the unit worked.
    """
    from mu_spec.server import _actions

    declared = {a["path"] for a in _actions()}
    for pressed in _page_post_paths():
        assert any(
            pressed == path or pressed.startswith(path.rstrip("/") + "/")
            or path.startswith(pressed + "/")
            for path in declared
        ), f"the page POSTs to {pressed!r}, which /actions does not declare"


def test_every_post_the_page_makes_names_the_dashboard_as_actor():
    """The change log reads `actor` from the body first, and the body is what
    the node's proxy forwards for sure. Without it every press logs as
    "unknown" and a person's write is indistinguishable from a lost one.

    Every write goes through the one `post` helper in app/src/lib/api.ts,
    which spreads `actor: "dashboard"` into the body after the caller's
    fields, so no caller can leave it out or overwrite it."""
    api = (Path(__file__).resolve().parent.parent / "app/src/lib/api.ts").read_text(encoding="utf-8")
    assert "JSON.stringify({ ...body, actor: \"dashboard\" })" in api
    assert len(_page_post_paths()) >= 7


def test_actions_declares_no_path_the_page_never_presses(store, prompts):
    """The other direction, and the one with teeth: every declared path is a
    path a framed page can write through, and the page renders text other
    agents wrote. A declaration nobody presses is surface for nothing."""
    from mu_spec.server import _actions

    pressed = _page_post_paths()
    for action in _actions():
        path = action["path"]
        assert any(
            p == path or p.startswith(path.rstrip("/") + "/") or path.startswith(p + "/")
            for p in pressed
        ), f"/actions declares {path!r}, which no button presses"


def _closing_client(states=None):
    client = _Client()
    client.closed = []
    client.states = dict(states or {})
    client.issue_state = lambda repo, number: client.states.get(
        number, {"state": "open", "state_reason": ""}
    )
    client.close_issue = lambda repo, number, reason="not_planned": (
        client.closed.append((number, reason))
    )
    return client


def test_a_rollback_withdraws_what_the_emission_created(store, prompts, monkeypatch):
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    client = _closing_client()
    runs = Runs(spawn=lambda fn: fn())
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=runs,
               client=client)
    created = client.n
    assert created >= 1

    status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit/rollback",
                                 {}, runs=Runs(spawn=lambda fn: fn()), client=client)
    assert status == 202
    assert len(client.closed) == created
    assert all(reason == "not_planned" for _n, reason in client.closed)


def test_a_rollback_makes_the_units_emittable_again(store, prompts, monkeypatch):
    """Otherwise the withdrawal is half an operation: the issues are closed on
    GitHub and this unit still believes they exist, so the re-emission that
    the withdrawal was FOR creates nothing."""
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    client = _closing_client()
    inline = lambda: Runs(spawn=lambda fn: fn())  # noqa: E731
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=inline(),
               client=client)
    first = client.n
    _emit_call(store, prompts, "POST", "/projects/m/emit/rollback", {},
               runs=inline(), client=client)
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=inline(),
               client=client)
    assert client.n == first * 2, "every unit was created a second time"


def test_a_rollback_cannot_run_while_an_emission_is(store, prompts, monkeypatch):
    """One registry for both. They write the same log, and the loser's writes
    would be invisible to the winner."""
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    runs = Runs(spawn=lambda fn: None)  # started, never finishes
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=runs,
               client=_closing_client())
    status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit/rollback",
                                 {}, runs=runs, client=_closing_client())
    assert status == 409
    assert "already running" in payload["error"]


def test_a_rollback_with_no_token_is_an_answer_not_a_crash(store, prompts, monkeypatch):
    monkeypatch.delenv("MU_SPEC_GITHUB_TOKEN", raising=False)
    _emit_ready(store, prompts)
    status, payload = _emit_call(store, prompts, "POST", "/projects/m/emit/rollback", {})
    assert status == 409
    assert payload["rolled_back"] is False
    assert "MU_SPEC_GITHUB_TOKEN" in payload["reason"]


def test_a_rollback_after_a_fresh_cut_still_withdraws_what_is_live(store, prompts, monkeypatch):
    """The case it exists for: by the time a batch is known to be wrong, the
    spec has moved and a newer cut is current. Identity is per repository, so
    a withdrawal covers every live issue whichever cut made it."""
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    client = _closing_client()
    inline = lambda: Runs(spawn=lambda fn: fn())  # noqa: E731
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=inline(),
               client=client)
    emitted = client.n
    # A fresh cut: the current cut_seq is now 2 and holds no issues.
    call(store, prompts, "POST", "/projects/m/units/cut", {"note": "again"})
    _emit_call(store, prompts, "POST", "/projects/m/emit/rollback", {},
               runs=inline(), client=client)
    assert len(client.closed) == emitted


def test_rolling_back_is_not_offered_to_an_agent(store, prompts):
    """Withheld for the same reason emitting is, and harder: an agent that
    could withdraw a batch could quietly unship work somebody is building."""
    _, payload = call(store, prompts, "GET", "/tools")
    names = {t["name"] for t in payload["tools"]}
    assert "rollback_tickets" not in names


def test_project_labels_land_on_every_issue(store, prompts, monkeypatch):
    """One label on every issue is what lets a consumer admit these and
    hand-filed issues by a single rule, instead of two code paths."""
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/labels",
                           {"labels": ["team:cto", " team:cto ", "area:core"]})
    assert status == 200
    assert payload["labels"] == ["team:cto", "area:core"], "trimmed, de-duplicated"

    seen = []

    class Client(_Client):
        def create_issue(self, repo, title, body, labels=()):
            seen.append(tuple(labels))
            return super().create_issue(repo, title, body, labels)

    _emit_call(store, prompts, "POST", "/projects/m/emit", {},
               runs=Runs(spawn=lambda fn: fn()), client=Client())
    assert seen, "nothing was emitted"
    for labels in seen:
        assert "team:cto" in labels and "area:core" in labels
        assert any(l.startswith("kind:") for l in labels), "per-unit labels remain"


def test_labels_are_replaced_not_merged(store, prompts):
    seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/labels", {"labels": ["a"]})
    _s, payload = call(store, prompts, "POST", "/projects/m/labels", {"labels": ["b"]})
    assert payload["labels"] == ["b"]
    _s, cleared = call(store, prompts, "POST", "/projects/m/labels", {"labels": []})
    assert cleared["labels"] == []


def test_a_label_github_would_reject_is_refused_once(store, prompts):
    """Refused where it is set, not once per issue: a 422 arriving several
    hundred writes into an emission names the unit, not the configuration
    that actually broke it."""
    seed(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/labels",
                           {"labels": ["x" * 51]})
    assert status == 400
    assert "50 characters" in payload["error"]
    status, payload = call(store, prompts, "POST", "/projects/m/labels",
                           {"labels": [""]})
    assert status == 400


def test_labels_survive_a_manifest_round_trip(store, prompts):
    seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/labels", {"labels": ["team:cto"]})
    _s, payload = call(store, prompts, "GET", "/projects/m/labels")
    assert payload["labels"] == ["team:cto"]


def test_pickup_labels_are_set_beside_the_labels_and_kept_when_omitted(store, prompts):
    """The consumer's "mine now" signal. Set on the same route, because both
    are one project's arrangement with one consumer -- and omitted means
    unchanged, so setting team labels never silently disarms the edit guard."""
    seed(store, prompts)
    _s, payload = call(store, prompts, "POST", "/projects/m/labels",
                       {"labels": ["team:cto"], "pickup": ["cto:admitted"]})
    assert payload["pickup"] == ["cto:admitted"]
    _s, payload = call(store, prompts, "POST", "/projects/m/labels",
                       {"labels": ["team:x"]})
    assert payload["pickup"] == ["cto:admitted"], "omitted is unchanged"
    _s, payload = call(store, prompts, "GET", "/projects/m/labels")
    assert payload == {"project": "m", "labels": ["team:x"], "pickup": ["cto:admitted"]}
    _s, payload = call(store, prompts, "POST", "/projects/m/labels",
                       {"labels": ["team:x"], "pickup": []})
    assert payload["pickup"] == []


def test_a_pickup_label_is_validated_like_any_other(store, prompts):
    seed(store, prompts)
    status, _ = call(store, prompts, "POST", "/projects/m/labels",
                     {"labels": [], "pickup": [""]})
    assert status == 400


def test_the_emitted_body_carries_the_repo_and_cut_it_came_from(store, prompts,
                                                                monkeypatch):
    """A consumer must not have to infer which repo or cut an issue belongs to
    from where it happened to land."""
    import json as _json
    from mu_spec.emit import Runs
    from mu_spec.render import MACHINE_FENCE

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    bodies = []

    class Client(_Client):
        def create_issue(self, repo, title, body, labels=()):
            bodies.append(body)
            return super().create_issue(repo, title, body, labels)

    _emit_call(store, prompts, "POST", "/projects/m/emit", {},
               runs=Runs(spawn=lambda fn: fn()), client=Client())
    start = bodies[0].index(MACHINE_FENCE) + len(MACHINE_FENCE)
    data = _json.loads(bodies[0][start:bodies[0].index("```", start)])
    assert data["repo"] == "owner/name"
    assert data["cut_seq"] == 1


def test_the_preflight_count_agrees_with_what_a_press_does(store, prompts,
                                                           monkeypatch):
    """The panel's number and the button's behaviour come from one function.

    They were two copies of one rule, and a withdrawal made them disagree: on
    the live project the panel said 144 already out and 0 new, while pressing
    Ship would have created all 144. Caught by driving the first real rollback,
    not by this suite -- which is why the suite now has this.
    """
    from mu_spec.emit import Runs

    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    client = _closing_client()
    inline = lambda: Runs(spawn=lambda fn: fn())  # noqa: E731

    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=inline(),
               client=client)
    emitted = client.n
    _s, before = _emit_call(store, prompts, "GET", "/projects/m/emit")
    assert len(before["already"]) == emitted, "everything is out"

    _emit_call(store, prompts, "POST", "/projects/m/emit/rollback", {},
               runs=inline(), client=client)

    _s, after = _emit_call(store, prompts, "GET", "/projects/m/emit")
    assert after["already"] == {}, (
        "a withdrawn unit is not still out -- the panel would promise a press "
        "that creates nothing while the press creates everything"
    )

    # And the press really does create them again, which is the other half.
    fresh = _closing_client()
    _emit_call(store, prompts, "POST", "/projects/m/emit", {}, runs=inline(),
               client=fresh)
    assert fresh.n == emitted


def test_the_identity_is_reported_so_a_consumer_can_authorize_on_it(
    store, prompts, monkeypatch
):
    """A label can be applied by anyone with triage rights; an issue's author
    cannot be forged. So a consumer deciding whether to hand an issue to an
    agent that writes code may reasonably authorize on the author -- which
    means the author has to be a fact it can CHECK, not assume."""
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)

    class Identity(_Client):
        def whoami(self):
            return {"login": "andrii-mazurchuk", "type": "User"}

    from mu_spec.server import handle
    status, _ct, raw = handle("GET", "/projects/m/emit", store, prompts, None,
                              now_fn=lambda: 7.0, identity_client=Identity())
    payload = json.loads(raw)
    assert status == 200
    assert payload["identity"] == {"login": "andrii-mazurchuk", "type": "User"}


def test_the_identity_never_carries_the_token(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "ghp_secretcanary")
    _emit_ready(store, prompts)

    class Identity(_Client):
        def whoami(self):
            return {"login": "someone", "type": "User"}

    from mu_spec.server import handle
    _s, _ct, raw = handle("GET", "/projects/m/emit", store, prompts, None,
                          now_fn=lambda: 7.0, identity_client=Identity())
    assert "ghp_secretcanary" not in raw
    assert json.loads(raw)["token"] is True, "presence still reported"


def test_an_unreachable_github_leaves_the_panel_renderable(store, prompts,
                                                           monkeypatch):
    """None means 'not known', never 'nobody'. Absence is normal everywhere in
    this unit and a failed identity lookup must not break the page."""
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)

    class Broken(_Client):
        def whoami(self):
            raise OSError("no route to host")

    from mu_spec.server import handle
    status, _ct, raw = handle("GET", "/projects/m/emit", store, prompts, None,
                              now_fn=lambda: 7.0, identity_client=Broken())
    assert status == 200
    assert json.loads(raw)["identity"] is None


def test_no_identity_lookup_ever_opens_a_socket_in_the_suite(store, prompts,
                                                             monkeypatch):
    """`service` never constructs a client -- the process that serves HTTP
    supplies one. Four tests were quietly making real 401 calls to
    api.github.com, visible only as the suite doubling in wall time."""
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    _s, payload = call(store, prompts, "GET", "/projects/m/emit")
    assert payload["identity"] is None, "no client was injected, so no lookup"


def test_an_interface_preserving_supersession_strands_nothing(store, prompts):
    """A-01 is reworded without changing what S-01 consumed. Declared
    interface-preserving, S-01 follows the successor -- read back from disk,
    so the flag survives storage -- and the graph stays sound."""
    mid = seed(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "A", "title": "Search runs through an index, reworded",
                     "derives_from": ["B-01"], "supersedes": "A-01",
                     # MS-30: an A preserves only when its body is unchanged.
                     "body": body_for("A", "Search runs through an index"),
                     "preserves_interface": True}],
    })
    assert status == 200 and payload["admitted"] is True
    assert payload["stale_references"] == []
    assert payload["gates_delta"]["sound"] is True
    _, entry = call(store, prompts, "GET", "/projects/m/entries/S-01")
    assert entry["derives_from"] == ["A-02"]
    _, old = call(store, prompts, "GET", "/projects/m/entries/A-02")
    assert old["preserves_interface"] is True


def test_preserves_interface_without_supersedes_is_refused(store, prompts):
    """The flag says what a supersession leaves intact. On a fresh entry it
    claims something about nothing, and a reader would trust it."""
    mid = seed(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "A", "title": "x", "derives_from": ["B-01"],
                     "preserves_interface": True}],
    })
    assert status in (400, 409)


# -- MS-50: only initiate/feature for new posts --------------------------------


@pytest.mark.parametrize("kind", ["correction", "verification", "comment", "question"])
def test_retired_type_post_refused_with_remedy(store, prompts, kind):
    """Four of the six request types became issues (IM-Q1, D29): a complaint
    about an entry is filed against that entry. The door names the tool to
    use instead, so a caller holding the old habit is redirected, not stuck."""
    status, payload = post(store, prompts, kind, "something")
    assert status == 400
    assert "raise_issue(project, target=<entry>, kind, claim)" in payload["error"]
    assert "type=feature" in payload["error"]
    _, listed = call(store, prompts, "GET", "/inbox")
    assert listed["messages"] == []


def test_list_filter_keeps_six(store, prompts):
    """Stored corpora hold all six types; reading them must not shrink."""
    from mu_spec.inbox import TYPES

    for kind in TYPES:
        if TYPES[kind].accepts_new:
            assert post(store, prompts, kind, "x")[0] == 201
        else:
            legacy(store, prompts, kind, "x")
    t = _tools(store, prompts)
    assert sorted(_props(t["list_requests"])["type"]["enum"]) == sorted(TYPES)
    assert sorted(_props(t["post_request"])["type"]["enum"]) == ["feature", "initiate"]
    for kind in TYPES:
        _, listed = call(store, prompts, "GET", f"/inbox?type={kind}")
        assert [m["type"] for m in listed["messages"]] == [kind], kind


# -- MS-81: descriptions and the manifest budget --------------------------------


def test_agent_manifest_under_budget():
    """D24: the tools a spec agent loads fit in 25k characters. Every char
    of a description is context in every session that loads it."""
    from mu_spec.server import AGENT_FLOOR, _tools

    floor = [t for t in _tools() if t["name"] in AGENT_FLOOR]
    assert {t["name"] for t in floor} == set(AGENT_FLOOR)
    assert len(json.dumps(floor)) <= 25_000


def test_prompts_mention_every_agent_tool():
    """MS-82 (E-Q2): an agent reading the default and reference tiers meets
    every tool on its floor by name -- a tool nobody is told about is unused."""
    from mu_spec.server import AGENT_FLOOR, read_prompt

    prompts_dir = Path(__file__).resolve().parent.parent / "prompts"
    text = read_prompt(prompts_dir, "default") + read_prompt(prompts_dir, "reference")
    missing = [t for t in AGENT_FLOOR if f"`{t}`" not in text]
    assert not missing, missing
    assert text.index("get_context") < text.index("get_spine") if "get_spine" in text else True


def test_no_description_names_dropped_kind():
    """A description naming a kind the gates no longer compute (MS-41/42) or
    a retired request type sends an agent after something that is gone."""
    from mu_spec.gates import DROPPED_KINDS
    from mu_spec.server import _tools

    for t in _tools():
        for word in (*DROPPED_KINDS, "`verification` request"):
            assert word not in t["description"], (t["name"], word)
