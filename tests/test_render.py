"""Turning a work unit into a ticket: title, labels, body.

A pure function over the payload `get_work_unit` already returns, so the
assembly lives in one place and this module needs no store, no graph and no
socket to test.

What it deliberately does NOT do is resolve `blocked_by` to issue numbers.
Those do not exist until the issues do, so the ticket carries UNIT KEYS and
whoever creates the issues maps them. Keeping that out means rendering is
decided entirely by the graph, and can be read and reviewed before anything
is created anywhere.
"""

from __future__ import annotations

import pytest

from mu_spec.render import MACHINE_FENCE, MACHINE_HEADING, MAX_TITLE, render

IMPL = {
    "project": "dark",
    "issued": True,
    "unit": {
        "key": "S-01",
        "anchor": "S-01",
        "entries": ["S-01"],
        "modules": ["dark/config/declare.py"],
        "slices": ["legibility"],
        "size": {"entries": 1, "modules": 1, "body_bytes": 2649},
    },
    "write_set": ["dark/config/declare.py"],
    "entries": [
        {
            "id": "S-01",
            "layer": "spec",
            "title": "`declare.py` is the declaration primitive",
            "body": "Module: `dark/config/declare.py`. Stdlib only.",
        }
    ],
    "justification": [
        {"id": "I-12", "title": "Every artifact must be intelligible"},
        {"id": "A-02", "title": "A setting's meaning is declared where it is",
         "body": "the full parent body"},
    ],
    "read_set": [],
    "cross_cutting": [],
    "file_scope": {
        "dark/config/declare.py": [
            {"id": "S-02", "title": "`Provisional` is a declaration-site attribute"}
        ]
    },
    "follows": ["S-01-T"],
    "followed_by": [],
    "overlap": ["S-02"],
    "tests": [
        {"id": "T-30", "title": "A setting without its description is not constructible"}
    ],
    "tests_pending": [],
    "audit": {
        "editable_paths": ["dark/config/declare.py"],
        "rule": "any file touched outside editable_paths is a write this unit "
        "never declared",
    },
}


def _test_unit() -> dict:
    """The same unit's scenarios: a test unit, which follows nothing."""
    return {
        **IMPL,
        "unit": {**IMPL["unit"], "key": "S-01-T", "entries": ["T-30", "T-31"],
                 "modules": ["tests/test_config.py"]},
        "write_set": ["tests/test_config.py"],
        "entries": [
            {"id": "T-30", "layer": "test", "title": "not constructible",
             "purpose": "the omitted-description case", "body": "Declare a setting."},
            {"id": "T-31", "layer": "test", "title": "blank is rejected",
             "purpose": "the whitespace case", "body": "Declare with spaces."},
        ],
        "follows": [],
        "tests": [],
        "file_scope": {"tests/test_config.py": []},
    }


# -- the title --------------------------------------------------------------


def test_the_title_is_the_key_and_what_the_unit_writes():
    """Computable, which it was not under the old grain. A unit held several
    entries then, so `a12837b4` ruled naming was judgement. A unit is now one
    entry and its modules, and the module paths name the work better than the
    entry's title does -- `S-01`'s title is a 150-character sentence."""
    assert render(IMPL).title == "S-01 — dark/config/declare.py"


def test_the_title_stays_short_when_a_unit_writes_many_files():
    """`dark/S-73` writes five files. A title is a line in a list, not a
    manifest, and GitHub allows 256 characters -- neither is a reason to spend
    them."""
    many = {
        **IMPL,
        "write_set": [f"a/very/long/path/number_{n}.py" for n in range(9)],
    }
    title = render(many).title
    assert len(title) <= MAX_TITLE
    assert title.startswith("S-01 — a/very/long/path/number_0.py")
    assert "more" in title


def test_a_unit_writing_nothing_still_gets_a_usable_title():
    """Degradation: a module map mid-edit can leave a unit with no paths, and
    a ticket with an empty title is worse than an unhelpful one."""
    assert render({**IMPL, "write_set": []}).title == "S-01"


# -- labels -----------------------------------------------------------------


def test_labels_carry_the_anchor_the_slice_and_the_kind():
    assert render(IMPL).labels == (
        "mu-spec:S-01", "kind:implementation", "slice:legibility",
    )


def test_a_test_unit_is_labelled_as_one():
    assert "kind:test" in render(_test_unit()).labels


def test_a_unit_straddling_slices_gets_one_label_each():
    """`slices` is a list because a file can straddle. One label per slice
    rather than a comma-joined one, so filtering by either works."""
    straddle = {**IMPL, "unit": {**IMPL["unit"], "slices": ["legibility", "record"]}}
    labels = render(straddle).labels
    assert "slice:legibility" in labels and "slice:record" in labels


# -- ordering ---------------------------------------------------------------


def test_blocked_by_is_unit_keys_and_never_issue_numbers():
    """Issue numbers do not exist until the issues do. Rendering is decided by
    the graph alone, so it can be reviewed before anything is created."""
    assert render(IMPL).blocked_by == ("S-01-T",)
    assert render(_test_unit()).blocked_by == ()


# -- the body ---------------------------------------------------------------


def test_the_body_carries_the_contract_verbatim():
    body = render(IMPL).body
    assert "## Contract" in body
    assert "Module: `dark/config/declare.py`. Stdlib only." in body


def test_a_scenario_carries_its_purpose():
    """`purpose` exists on test entries only, and says why the scenario is
    worth having rather than what it checks."""
    body = render(_test_unit()).body
    assert "the omitted-description case" in body


def test_the_write_set_and_the_audit_rule_travel_together():
    body = render(IMPL).body
    assert "dark/config/declare.py" in body
    assert "never declared" in body, "the audit rule is the point of the list"


def test_overlap_is_stated_as_not_at_the_same_time_never_as_an_order():
    """The one thing a reader must not conclude from `overlap` is a direction.
    Neither unit waits for the other."""
    body = render(IMPL).body
    assert "S-02" in body
    assert "same time" in body.lower()


def test_file_scope_names_the_other_contracts_a_file_must_serve():
    body = render(IMPL).body
    assert "`Provisional` is a declaration-site attribute" in body


def test_empty_sections_are_omitted_rather_than_rendered_blank():
    """An empty heading reads as "nothing to say here", which is a claim. On
    `S-01` three of the nine sections are empty."""
    body = render(IMPL).body
    assert "Read-only context" not in body
    assert "not yet implemented" not in body


def test_a_section_appears_as_soon_as_it_has_content():
    with_reads = {
        **IMPL,
        "read_set": [{"id": "S-09", "title": "the ledger reads the index"}],
        "tests_pending": ["T-44"],
    }
    body = render(with_reads).body
    assert "S-09" in body and "T-44" in body


def test_the_sections_come_in_a_fixed_order():
    """A builder reads top-down and stops when it has enough. What to build
    comes before why it exists, and what may be written comes before both --
    an agent that reads only the first screen must still know its scope."""
    body = render(IMPL).body
    order = [body.index(h) for h in (
        "## Contract", "## Files you may write", "## Blocked by",
        "## Must not run", "## Other contracts", "## Why this exists",
    )]
    assert order == sorted(order)


# -- refusing to render nonsense --------------------------------------------


def test_an_unissued_payload_is_refused_rather_than_rendered():
    """`get_work_unit` answers `{issued: false, reason: ...}` on an unsound
    graph. Rendering that produces a ticket whose contract section is an error
    message, which is the kind of thing nobody notices until an agent tries to
    build it."""
    with pytest.raises(ValueError, match="not issued"):
        render({"project": "dark", "issued": False, "reason": "graph is unsound"})


def test_a_payload_missing_its_unit_is_refused():
    with pytest.raises(ValueError):
        render({"project": "dark", "issued": True})


# -- the size ceiling -------------------------------------------------------


def test_an_oversized_body_is_reported_and_never_truncated():
    """Measured on `dark`: largest real body 44,741 characters against
    GitHub's 65,536. Comfortable, and not so comfortable that nobody should
    check -- a project with a scenario-heavy test unit half again as large
    would cross it.

    Truncating is the wrong answer: a contract cut off mid-sentence still
    looks like a contract, and an agent builds from what it was given. So the
    ticket says it is oversized and whoever creates issues skips it with a
    reason, instead of taking a 422 that names nothing.
    """
    from mu_spec.render import BODY_LIMIT

    assert render(IMPL).oversized is False
    huge = {
        **IMPL,
        "entries": [{**IMPL["entries"][0], "body": "x" * (BODY_LIMIT + 1)}],
    }
    ticket = render(huge)
    assert ticket.oversized is True
    assert len(ticket.body) > BODY_LIMIT, "the body is intact, not shortened"
    # The run itself, not a count of the letter -- "exists" and "scope" carry
    # their own x's from the section prose.
    assert "x" * (BODY_LIMIT + 1) in ticket.body


def test_a_ticket_just_under_the_limit_leaves_room_for_a_follow_up():
    """DARK's S-264-T rendered at 65,522 characters, inline, fourteen under the
    ceiling -- and its follow-up, which is that body plus a note pointing back,
    took a 422. Near the ceiling the other contracts go as titles instead."""
    from mu_spec.emit import _follow_up
    from mu_spec.render import BODY_LIMIT, _render

    def scoped(body):
        return {**IMPL, "file_scope": {"dark/config/declare.py": [
            {"id": "S-02", "title": "neighbour", "body": body}]}}

    base = len(_render(scoped("y"), None, None, (), None, level=0).body)
    near = scoped("y" * (BODY_LIMIT - base - 20))
    assert len(_render(near, None, None, (), None, level=0).body) < BODY_LIMIT
    ticket = render(near)
    assert "y" * 100 not in ticket.body, "the neighbour went as a title"
    assert len(_follow_up(ticket, 385)[1]) <= BODY_LIMIT


def test_list_items_are_single_spaced():
    """Parts are joined with a blank line, which is right between blocks and
    wrong between list items -- markdown renders those as a loose list, and it
    costs real bytes across 144 tickets with a 16 KB median."""
    body = render({**IMPL, "write_set": ["a.py", "b.py", "c.py"]}).body
    assert "- `a.py`\n- `b.py`\n- `c.py`" in body


# -- the machine-readable block ----------------------------------------------


def _block(body: str) -> dict:
    """The JSON a consumer parses out of the body."""
    import json as _json
    start = body.index(MACHINE_FENCE) + len(MACHINE_FENCE)
    end = body.index("```", start)
    return _json.loads(body[start:end])


def test_the_body_carries_a_machine_readable_block():
    """A consumer that parsed `## Files you may write` with a regex is one
    heading rename away from a disarmed path-guard. The block is the contract;
    the prose is for the agent."""
    ticket = render(IMPL, repo="owner/name", cut_seq=7)
    data = _block(ticket.body)
    assert data["key"] == "S-01"
    assert data["kind"] == "implementation"
    assert data["repo"] == "owner/name"
    assert data["cut_seq"] == 7
    assert data["write_set"] == ["dark/config/declare.py"]
    assert data["blocked_by"] == ["S-01-T"]
    assert data["mutex"] == ["S-02"]
    assert data["slices"] == ["legibility"]


def test_the_block_names_the_write_set_once():
    """`audit.editable_paths` is the same list under a second name. Carrying
    both would invite a consumer to wonder which one wins."""
    data = _block(render(IMPL, repo="o/n", cut_seq=1).body)
    assert "write_set" in data
    assert "editable_paths" not in data
    assert "audit" not in data


def test_the_block_carries_file_scope_without_the_bodies():
    """A machine deciding what may be touched does not need the other
    contracts' text -- the agent does, and has it in full above."""
    data = _block(render(IMPL, repo="o/n", cut_seq=1).body)
    assert data["file_scope"] == {"dark/config/declare.py": ["S-02"]}


def test_a_test_unit_says_so_in_the_block():
    data = _block(render(_test_unit(), repo="o/n", cut_seq=1).body)
    assert data["kind"] == "test"
    assert data["anchor"] == "S-01"


def test_the_block_is_last():
    """The first screen belongs to the contract and the write set."""
    body = render(IMPL, repo="o/n", cut_seq=1).body
    assert body.index("## Contract") < body.index(MACHINE_HEADING)
    assert body.index("## Files you may write") < body.index(MACHINE_HEADING)
    assert body.rstrip().endswith("```")


def test_the_block_is_valid_json_when_a_body_contains_a_fence():
    """Entry bodies are prose written by people and may contain code fences.
    The block is appended after them, so it must still be findable."""
    fenced = dict(IMPL["entries"][0])
    fenced["body"] = 'Use this:\n\n```json\n{"not": "the block"}\n```'
    body = render({**IMPL, "entries": [fenced]}, repo="o/n", cut_seq=1).body
    tail = body[body.index(MACHINE_HEADING):]
    import json as _json
    start = tail.index(MACHINE_FENCE) + len(MACHINE_FENCE)
    assert _json.loads(tail[start:tail.index("```", start)])["key"] == "S-01"


# -- project-wide labels -----------------------------------------------------


def test_extra_labels_are_added_to_the_per_unit_ones():
    ticket = render(IMPL, repo="o/n", cut_seq=1, extra_labels=("team:cto",))
    assert "team:cto" in ticket.labels
    assert "kind:implementation" in ticket.labels
    assert "mu-spec:S-01" in ticket.labels


def test_no_extra_labels_changes_nothing():
    plain = render(IMPL, repo="o/n", cut_seq=1)
    assert all(not l.startswith("team:") for l in plain.labels)


# -- the other contracts a file serves, in full (option A, 2026-10-06) ------


def _with_scope_body(body: str = "`Provisional(value, reason)` is a frozen dataclass.") -> dict:
    scope = {"dark/config/declare.py": [
        {"id": "S-02", "title": "`Provisional` is a declaration-site attribute",
         "body": body}
    ]}
    return {**IMPL, "file_scope": scope}


def test_another_contract_on_the_same_file_arrives_in_full():
    """The one real run: S-01-T knew `Provisional` only by its title and read
    nine other issues to find its shape. Under a wave horizon those issues
    often do not exist yet, so the text has to travel with the ticket."""
    body = render(_with_scope_body()).body
    assert "`Provisional(value, reason)` is a frozen dataclass." in body


def test_a_contract_serving_two_files_is_written_out_once():
    one = {"id": "S-02", "title": "Provisional", "body": "THE-BODY"}
    payload = {**IMPL, "write_set": ["a.py", "b.py"],
               "file_scope": {"a.py": [one], "b.py": [one]}}
    assert render(payload).body.count("THE-BODY") == 1


def test_inlined_contracts_leave_nothing_to_fetch():
    data = _block(render(_with_scope_body(), repo="o/n", cut_seq=1).body)
    assert data["context_ids"] == []


def test_contracts_that_would_overflow_the_ticket_fall_back_to_titles_and_ids():
    """Four of dark's 144 units do not fit with their neighbours inlined. A
    ticket GitHub refuses helps nobody, so those keep the titles and name the
    ids for whoever can fetch them."""
    from mu_spec.render import BODY_LIMIT

    ticket = render(_with_scope_body("y" * BODY_LIMIT), repo="o/n", cut_seq=1)
    assert not ticket.oversized
    assert "y" * 100 not in ticket.body
    assert "`Provisional` is a declaration-site attribute" in ticket.body
    assert _block(ticket.body)["context_ids"] == ["S-02"]


# -- what a consumer reads to place the ticket ----------------------------


def test_the_block_names_the_project_and_the_batch():
    """`project` is what a finding is filed against; `batch` is the Ship press
    that created or last edited the issue, and what a wave review waits on."""
    data = _block(render(IMPL, repo="o/n", cut_seq=1, batch=4).body)
    assert data["project"] == "dark"
    assert data["batch"] == 4


def test_the_fingerprint_ignores_which_cut_and_press_it_came_from():
    """A new cut that says the same thing about a unit must not edit its
    issue. Hashing the cut number would rewrite every open issue on every
    cut."""
    a = render(IMPL, repo="o/n", cut_seq=1, batch=1).fingerprint
    b = render(IMPL, repo="o/n", cut_seq=9, batch=5).fingerprint
    assert a == b


def test_the_fingerprint_moves_when_the_contract_does():
    changed = {**IMPL, "entries": [{**IMPL["entries"][0], "body": "different"}]}
    assert render(IMPL).fingerprint != render(changed).fingerprint


def test_the_fingerprint_moves_when_the_labels_do():
    assert (render(IMPL).fingerprint
            != render(IMPL, extra_labels=("team:cto",)).fingerprint)


def test_a_renamed_blocker_carries_its_old_keys_in_the_dependents_block():
    """A superseded anchor keeps its issue (docs/TICKETS.md section 1), but a
    touched one is never edited -- so #301 still says S-107-T while S-127's
    block says it waits on S-127-T. A consumer resolving blockers by the key in
    each closed issue's block then waits forever. The alias goes on the side
    that is still written: the dependent's block names the old keys."""
    payload = {**IMPL, "follows_was": {"S-01-T": ["S-00-T"]}}
    data = _block(render(payload, repo="o/n", cut_seq=1).body)
    assert data["blocked_by"] == ["S-01-T"]
    assert data["blocked_by_was"] == {"S-01-T": ["S-00-T"]}


def test_a_block_with_no_renamed_blocker_carries_an_empty_map():
    data = _block(render(IMPL, repo="o/n", cut_seq=1).body)
    assert data["blocked_by_was"] == {}


# -- M27: no provenance, no superseded id, shared files once they exist ------


PROV = "*(Supersedes S-90, which named the wrong call. Raised as iss-0022. Verbatim.)*"


def test_provenance_lines_leave_every_rendered_body():
    """Fixed-shape history lines are about how an entry came to be, not what
    to build, and they name retired ids by construction."""
    payload = {
        **_with_scope_body(f"Shared.\n\n{PROV}"),
        "entries": [{**IMPL["entries"][0], "body": f"Build it.\n\n{PROV}"}],
        "justification": [{"id": "A-02", "title": "parent", "body": f"Why.\n\n{PROV}"}],
    }
    body = render(payload).body
    assert "Supersedes" not in body and "iss-0022" not in body
    # "Why." was the parent's body: since MS-65 the chain above is titles only.
    assert "Build it." in body and "Shared." in body and "Why." not in body


def test_a_ticket_says_which_entries_its_text_cites_and_where():
    payload = {**IMPL, "entries": [{**IMPL["entries"][0],
                                    "body": f"Calls `make` (S-09).\n\n{PROV}"}]}
    cites = render(payload).cites
    assert ("S-09", "S-01") in cites
    assert ("S-90", "S-01") not in cites, "a stripped provenance line cites nothing"
    assert ("A-02", "A-02") in cites, "an entry line cites its own entry"


def test_unit_keys_are_names_not_citations():
    """Under D1 a unit key is a lineage root: a retired id used as a NAME. The
    title, blockers, overlap and the machine block are keys, never cited."""
    payload = {**IMPL, "follows": ["S-07-T"], "follows_was": {"S-07-T": ["S-05-T"]},
               "overlap": ["S-08"], "unit": {**IMPL["unit"], "key": "S-04", "anchor": "S-04"}}
    ids = {i for i, _ in render(payload).cites}
    assert not ids & {"S-04", "S-05", "S-07", "S-08"}


def _shared(existing=frozenset()):
    scope = {"dark/config/declare.py": [
        {"id": "S-02", "title": "`Provisional` is a declaration-site attribute",
         "body": "S02-FULL-BODY", "unit": "S-02"},
        {"id": "S-03", "title": "`Required` is the other attribute",
         "body": "S03-FULL-BODY", "unit": "S-03"},
    ]}
    return render({**IMPL, "file_scope": scope}, repo="o/n", cut_seq=1, existing=existing)


def test_a_shared_file_that_exists_shows_its_other_contracts_as_titles():
    """Once a unit writing the file closed `completed`, the file is on main and
    its shape is decided: the code is what to read, the titles say what else
    it serves (docs/TICKETS.md section 7)."""
    ticket = _shared(existing=frozenset({"S-02"}))
    assert "S02-FULL-BODY" not in ticket.body and "S03-FULL-BODY" not in ticket.body
    assert "`Provisional` is a declaration-site attribute" in ticket.body
    assert "`Required` is the other attribute" in ticket.body
    assert _block(ticket.body)["context_ids"] == [], "nothing was left out for size"


def test_a_shared_file_nobody_finished_still_carries_its_contracts_in_full():
    ticket = _shared(existing=frozenset({"S-77"}))
    assert "S02-FULL-BODY" in ticket.body and "S03-FULL-BODY" in ticket.body


def test_the_units_own_contract_is_never_shortened_by_an_existing_file():
    ticket = _shared(existing=frozenset({"S-01", "S-02"}))
    assert IMPL["entries"][0]["body"] in ticket.body


# -- a retired citation is rewritten to its live successor (D3 ruling (b)) ---


RETIRED = {"S-09": "S-19", "A-02": "A-12", "S-50": None}


def _citing():
    return {**IMPL,
            "entries": [{**IMPL["entries"][0], "title": "after S-09",
                         "body": "Calls `make` (S-09). The S-09-T unit is a name. Also S·09."}],
            "justification": [{"id": "A-02", "title": "parent", "body": "Extends A-02's rule."}]}


def test_a_retired_citation_names_its_live_successor_then_itself():
    ticket = render(_citing(), retired=RETIRED)
    assert "Calls `make` (S-19 (was S-09))." in ticket.body
    assert "### S-01 — after S-19 (was S-09)" in ticket.body
    assert "Also S-19 (was S-09)." in ticket.body, "either spelling"
    assert ("S-09", "S-19", "S-01") in ticket.rewritten
    # The parent's body ("Extends A-02's rule.") no longer renders (MS-65,
    # titles-only chain), so nothing of it is rewritten.
    assert "Extends A-" not in ticket.body


def test_a_quoted_id_is_test_data_and_is_never_rewritten():
    """T-382's literal 'S-1' rendered as 'S-10 (was S-01)', and T-381's bytes
    {"id": "I-1"} as {"id": "I-28 (was I-01)"}: the ticket changed the test's
    data (issue #280, 11-28). Wrapped in matching quotes, an id is a value."""
    body = """assert key('S-09') == 1; write b'{"id": "S-09"}'; cites S-09."""
    payload = {**IMPL, "entries": [{**IMPL["entries"][0], "body": body}]}
    ticket = render(payload, retired=RETIRED)
    assert """assert key('S-09') == 1; write b'{"id": "S-09"}'; cites S-19 (was S-09).""" \
        in ticket.body


def test_an_id_inside_a_longer_string_literal_is_fixture_data():
    """spec 12-28, cut 60: T-1045's fixture 'Exercises: S-04, ...' shipped
    as 'Exercises: S-396 (was S-04), ...' -- the test asserts that text. An
    id anywhere inside a quoted literal is data: not rewritten, and not a
    citation, so a retired one with no successor refuses nothing."""
    body = "texts['S-8-T'] = ['Exercises: S-09, S-50 and more']; cites S-09."
    payload = {**IMPL, "entries": [{**IMPL["entries"][0], "body": body}]}
    ticket = render(payload, retired=RETIRED)
    assert "['Exercises: S-09, S-50 and more']; cites S-19 (was S-09)." in ticket.body
    assert not any(c == "S-50" for c, _ in ticket.cites), "a literal-only id is no citation"


def test_an_unpadded_id_is_a_literal_and_is_never_rewritten():
    """T-357's step 'S-1 does not exist' rendered as 'S-10 (was S-01) does not
    exist' on S-26-T6's issue (forge, 12-23): the test's deliberately bad id,
    unquoted. mu-spec never writes an id unpadded, so 'S-9' is text, not a
    citation of S-09; the canonical spelling still is (MS-98)."""
    body = "Send S-9 and expect 'unknown'; the shape comes from S-09."
    payload = {**IMPL, "entries": [{**IMPL["entries"][0], "body": body}]}
    ticket = render(payload, retired=RETIRED)
    assert "Send S-9 and expect 'unknown'; the shape comes from S-19 (was S-09)." \
        in ticket.body


def test_an_id_shaped_token_that_is_no_id_renders_as_written():
    """T-641's example 'S-0' raised "identifier numbers start at 1" in the
    rewrite and cost unit S-645-T its issue (cut 15, 12-05). Text, not a crash."""
    body = "P(B, [S-0], {}) holds (S-0 is live outside the cut); S-09 moved."
    payload = {**IMPL, "entries": [{**IMPL["entries"][0], "body": body}]}
    ticket = render(payload, retired=RETIRED)
    assert "P(B, [S-0], {}) holds (S-0 is live outside the cut); S-19 (was S-09) moved." \
        in ticket.body


def test_keys_title_blockers_and_the_machine_block_are_never_rewritten():
    payload = {**_citing(), "follows": ["S-09-T"], "overlap": ["S-09"],
               "unit": {**IMPL["unit"], "key": "S-09", "anchor": "S-09"}}
    ticket = render(payload, retired=RETIRED, repo="o/n", cut_seq=1)
    assert ticket.title.startswith("S-09 —")
    assert "The S-09-T unit is a name." in ticket.body
    assert "- `S-09-T`" in ticket.body and "- `S-09`" in ticket.body
    data = _block(ticket.body)
    assert data["key"] == "S-09" and data["blocked_by"] == ["S-09-T"] and data["mutex"] == ["S-09"]


def test_a_dead_end_is_left_as_written_for_the_press_to_refuse():
    payload = {**IMPL, "entries": [{**IMPL["entries"][0], "body": "Uses S-50."}]}
    ticket = render(payload, retired=RETIRED)
    assert "Uses S-50." in ticket.body and ticket.rewritten == ()
    assert ("S-50", "S-01") in ticket.cites


def test_the_rewrite_does_not_move_the_contract_fingerprint():
    """A rewrite alone must never open a follow-up on a closed issue."""
    from mu_spec.emit import contract_of

    assert contract_of(render(_citing(), retired=RETIRED).body) == contract_of(render(_citing()).body)


# -- degrading past titles (DARK S-351-T, 85,756 characters) -----------------


def _shared_test_files(files: int = 11, entries: int = 140) -> dict:
    """A test unit writing big shared test files: every file serves the same
    scenarios. Even as titles, listed under each file, that overflows."""
    others = [{"id": f"T-{900 + i}", "title": f"scenario {i} " + "t" * 100,
               "body": "B" * 400, "unit": f"S-{i}-T"} for i in range(entries)]
    paths = [f"tests/test_{n}.py" for n in range(files)]
    return {**_test_unit(), "write_set": paths,
            "file_scope": {path: others for path in paths},
            "read_set": [{"id": "S-77", "title": "a dependency"}]}


def test_co_served_contracts_that_overflow_even_as_titles_go_one_line_each():
    from mu_spec.emit import contract_of
    from mu_spec.render import BODY_LIMIT, FOLLOW_UP_ROOM, _render

    payload = _shared_test_files()
    titled = _render(payload, None, None, (), None, level=1).body
    assert len(titled) > BODY_LIMIT, "the old fallback is what overflowed"

    ticket = render(payload, repo="o/n", cut_seq=1)
    assert len(ticket.body) <= BODY_LIMIT - FOLLOW_UP_ROOM
    assert "## Other contracts these files must also serve" in ticket.body
    assert "get_entry" not in ticket.body  # self-contained since MS-65
    # Each co-served entry once, with the file it lives in.
    assert ticket.body.count("`T-905` — scenario 5 ") == 1
    assert "`tests/test_0.py` (+10 more)" in ticket.body
    assert "B" * 400 not in ticket.body
    # The unit's own contract, scenarios and write set are intact, and so is
    # everything optional: compacting the one section was enough.
    assert "Declare a setting." in ticket.body and "Declare with spaces." in ticket.body
    assert "*Why this case:* the whitespace case" in ticket.body
    assert "- `tests/test_10.py`" in ticket.body
    assert "## Read-only context" in ticket.body and "Omitted" not in ticket.body
    assert contract_of(ticket.body) == contract_of(
        _render(payload, None, None, (), None, level=0).body)
    assert _block(ticket.body)["context_ids"][:2] == ["T-900", "T-901"]


def test_past_the_compact_section_optional_sections_drop_in_order():
    """Still too large: the read set, justification and scenario lists go
    before the contract ever would, and the ticket says what it left out."""
    from mu_spec.emit import contract_of
    from mu_spec.render import BODY_LIMIT, FOLLOW_UP_ROOM, _render

    payload = _shared_test_files(entries=320)
    ticket = render(payload)
    assert len(ticket.body) <= BODY_LIMIT - FOLLOW_UP_ROOM
    assert "## Contract" in ticket.body and "Declare with spaces." in ticket.body
    assert "## Files you may write" in ticket.body
    assert "## Read-only context" not in ticket.body
    assert "Omitted to fit the tracker" in ticket.body
    assert contract_of(ticket.body) == contract_of(
        _render(payload, None, None, (), None, level=0).body)


def test_read_context_goes_to_titles_before_it_is_dropped():
    """MS (12-24, spec self-rebuild S-335): read-only interfaces alone push a
    body past the ceiling. They go as id + title first, never straight from
    ~49k of interfaces to no context at all."""
    from mu_spec.emit import contract_of
    from mu_spec.render import BODY_LIMIT, FOLLOW_UP_ROOM, _render

    face = "```python\n" + "def f(): ...\n" * 300 + "```"
    payload = {**IMPL, "read_set": [{"id": f"S-{100 + i}", "title": f"dependency {i}",
                                    "body": face} for i in range(20)]}
    assert len(_render(payload, None, None, (), None, level=0).body) > BODY_LIMIT

    ticket = render(payload)
    assert len(ticket.body) <= BODY_LIMIT - FOLLOW_UP_ROOM
    reads = ticket.body.split("## Read-only context")[1].split("\n## ")[0]
    assert "`S-100` — dependency 0" in reads and "`S-119` — dependency 19" in reads
    assert "def f()" not in reads
    assert "*Omitted to fit the tracker:* Read-only context interfaces" in ticket.body
    assert contract_of(ticket.body) == contract_of(
        _render(payload, None, None, (), None, level=0).body)


def test_a_small_unit_renders_exactly_as_before():
    from mu_spec.render import _render

    for payload in (IMPL, _test_unit(), _with_scope_body()):
        body = render(payload).body
        assert body == _render(payload, None, None, (), None, level=0).body
        assert "get_entry" not in body and "Omitted" not in body


# -- MS-65: issue content restated (S-Q1, S-Q2) ---------------------------------

FENCED = "Prose about the store.\n\n```python\nclass Store:\n    def get(self, k): ...\n```"


def _restated() -> dict:
    return {
        **IMPL,
        "justification": [
            {"id": "I-12", "title": "Every artifact must be intelligible"},
            {"id": "A-02", "title": "A setting's meaning is declared where it is",
             "body": "the full parent body"},
        ],
        "read_set": [{"id": "S-09", "title": "the store", "body": FENCED}],
        "file_scope": {"dark/config/declare.py": [
            {"id": "S-02", "title": "Provisional", "body": FENCED.replace("Store", "Prov")}]},
    }


def test_issue_sections_and_order():
    body = render(_restated()).body
    heads = ("## Contract", "## Files you may write", "## Blocked by", "## Must not run",
             "## Other contracts", "## Why this exists", "## Read-only context",
             "## Scenarios that judge this")
    order = [body.index(h) for h in heads]
    assert order == sorted(order)
    other = body.split("## Other contracts")[1].split("\n## ")[0]
    assert "class Prov:" in other and "Prose about the store." not in other
    why = body.split("## Why this exists")[1].split("\n## ")[0]
    assert "A setting's meaning" in why and "the full parent body" not in why
    reads = body.split("## Read-only context")[1].split("\n## ")[0]
    assert "class Store:" in reads and "Prose about the store." not in reads
    # Boilerplate: at most one line between a heading and its content.
    for section in body.split("\n## ")[1:]:
        lines = [l for l in section.split("\n")[1:] if l.strip()]
        prose = [l for l in lines if not l.startswith(("-", "#", "`", "*", ">", " "))]
        assert len(prose) <= 1 or section.startswith(("Contract", "Read-only", "Other",
                                                       "Machine")), section[:40]


def test_no_get_entry_fallback():
    """S-Q1: an issue is self-contained -- it never sends the reader back to
    mu-spec, not even when it had to shrink to fit."""
    for payload in (_restated(), _shared_test_files(), _shared_test_files(entries=320)):
        body = render(payload).body
        assert "get_entry" not in body and "get_work_unit" not in body


def test_test_issue_has_anchor_body():
    """A test issue carries its anchor S in full (read-only), and the chain
    above it as titles."""
    payload = {**_test_unit(), "justification": [
        {"id": "A-02", "title": "parent"},
        {"id": "S-01", "title": "`declare.py` is the declaration primitive",
         "body": "ANCHOR BODY in full."}]}
    body = render(payload).body
    reads = body.split("## Read-only context")[1].split("\n## ")[0]
    assert "ANCHOR BODY in full." in reads
    assert "ANCHOR BODY" not in body.split("## Why this exists")[1].split("\n## ")[0]


def test_a_legacy_contract_without_a_fence_still_travels_in_full():
    """Backward compat: an old S stated its shape in prose. With no interface
    to extract, the co-served contract goes as before rather than as a bare
    title."""
    assert "`Provisional(value, reason)` is a frozen dataclass." in render(_with_scope_body()).body
