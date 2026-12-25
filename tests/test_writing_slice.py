"""An amendment may say which slice is writing it, and a write into another
slice is reported -- never refused (Andrey 12-25, PU f33fc29c).

T3 (holonic-gateway) had 8 S supersessions made by a unit of a different
slice than the owner. All were good-faith fixes, none was ever reviewed by the
owning slice, and refusing them would have cost more than the harm they did.
So mu-spec records the writer, lists the cross-slice entries in the reply (the
driver queues the owner's review from it), and counts them in insights.
"""

from __future__ import annotations

from test_server import call, prompts, register_slice, seed, store  # noqa: F401  (fixtures)

B = {"layer": "B", "title": "a buyer can filter listings", "derives_from": ["I-01"]}


def amend(store, prompts, mid, entries, **top):
    return call(store, prompts, "POST", "/projects/m/amendments",
                {"in_response_to": mid, "entries": entries, **top})


def insights(store, prompts):
    status, out = call(store, prompts, "GET", "/projects/m/insights")
    assert status == 200, out
    return out["cross_slice_writes"]


def test_a_write_into_another_slice_is_admitted_and_reported(store, prompts):
    mid = seed(store, prompts)
    register_slice(store, "other")
    status, out = amend(store, prompts, mid, [{**B, "supersedes": "B-01"}],
                        writing_slice="other")
    assert status == 200, out
    (new,) = out["created"]
    # The replacement still lands in the owner's slice: ownership is unchanged.
    assert new in {str(i) for i in store.load_manifest("m").slices["listings"].members}
    assert out["cross_slice"] == [{"id": new, "slice": "listings", "supersedes": "B-01"}]
    report = insights(store, prompts)
    assert report["total"] == 1
    assert report["by_pair"] == [{"from": "other", "to": "listings", "entries": 1}]


def test_a_write_into_its_own_slice_reports_nothing(store, prompts):
    mid = seed(store, prompts)
    status, out = amend(store, prompts, mid, [{**B, "supersedes": "B-01"}],
                        writing_slice="listings")
    assert status == 200, out
    assert out["cross_slice"] == []
    assert insights(store, prompts)["total"] == 0


def test_no_writing_slice_behaves_as_before(store, prompts):
    """Backward compatible: callers that never send it see no new key and are
    not counted -- insights says so rather than reporting a false zero."""
    mid = seed(store, prompts)
    before = insights(store, prompts)["unattributed_amendments"]
    status, out = amend(store, prompts, mid, [{**B, "supersedes": "B-01"}])
    assert status == 200, out
    assert "cross_slice" not in out
    report = insights(store, prompts)
    assert report["total"] == 0
    assert report["unattributed_amendments"] == before + 1


def test_an_unknown_writing_slice_is_refused(store, prompts):
    mid = seed(store, prompts)
    status, out = amend(store, prompts, mid, [{**B, "supersedes": "B-01"}],
                        writing_slice="nope")
    assert status == 400
    assert "writing_slice" in out["error"]


def test_a_dry_run_names_the_cross_slice_entries_too(store, prompts):
    mid = seed(store, prompts)
    register_slice(store, "other")
    status, out = amend(store, prompts, mid, [{**B, "supersedes": "B-01"}],
                        writing_slice="other", dry_run=True)
    assert status == 200, out
    assert [c["slice"] for c in out["cross_slice"]] == ["listings"]
    assert insights(store, prompts)["total"] == 0
