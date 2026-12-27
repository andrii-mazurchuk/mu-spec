"""Withdrawal issues (PU f1e29f85, Andrey 12-27): a unit that leaves the cut
after its work merged -- or while somebody holds it -- gets an issue asking for
its code and tests to be removed, so the codebase never keeps what the spec
dropped. Only when something is really left behind: a file no unit in the cut
declares, or an entry retired with no live successor. A test unit split into
parts that still carry its files is a rename, not a withdrawal."""

from __future__ import annotations

from test_sync import REPO, Tracker, payload, ship

from mu_spec.emit import WITHDRAWAL_SUFFIX, _machine_block, standing

SHORT = dict(order=["S-01-T", "S-01"], edges={"S-01": ("S-01-T",)}, waves=[["S-01-T"], ["S-01"]])


def merged(gh, number):
    gh.issues[number].update(state="closed", state_reason="completed")


def withdrawals(gh):
    return {n: i for n, i in gh.issues.items() if "withdrawn after" in i["title"]}


def test_a_merged_unit_the_spec_dropped_gets_a_withdrawal_issue(tmp_path):
    gh = Tracker()
    ship(tmp_path, gh)                       # S-01-T #1, S-01 #2, S-02 #3
    merged(gh, 3)
    result = ship(tmp_path, gh, retired={"S-02": None}, **SHORT)
    [(n, issue)] = withdrawals(gh).items()
    assert "S-02" in issue["title"] and "#3" in issue["title"]
    assert "`S-02.py`" in issue["body"] and "S-02" in issue["body"]
    assert "remove" in issue["body"].lower()
    block = _machine_block(issue["body"])
    assert block["kind"] == "withdrawal" and block["withdrawn_after"] == 3
    assert block["key"] == "S-02" + WITHDRAWAL_SUFFIX and block["remove"] == ["S-02.py"]
    assert block["retired"] == [{"id": "S-02", "successor": None}]
    assert "mu-spec:S-02" in issue["labels"]
    assert [w["withdrawn_after"] for w in result["withdrawals"]] == [3]
    assert result["orphan_paths"] == ["S-02.py"]
    assert gh.issues[3]["state_reason"] == "completed", "the merged issue is never touched"


def test_nothing_left_behind_means_no_withdrawal(tmp_path):
    """The entry lives on (moved to another unit) and S-01 now declares the
    file: nothing is orphaned, so nothing is asked for."""
    gh = Tracker()
    ship(tmp_path, gh)
    merged(gh, 3)

    def fetch(k):
        p = payload(k, SHORT["edges"].get(k, ()))
        if k == "S-01":
            p["write_set"] = ["S-01.py", "S-02.py"]
        return p

    result = ship(tmp_path, gh, fetch=fetch, **SHORT)
    assert withdrawals(gh) == {} and result["withdrawals"] == [] and result["orphan_paths"] == []
    gh.calls.clear()
    ship(tmp_path, gh, fetch=fetch, **SHORT)            # checked once, never re-read
    assert ("state", 3) not in gh.calls


def test_a_withdrawal_is_opened_once_and_never_closed_by_ship(tmp_path):
    gh = Tracker()
    ship(tmp_path, gh)
    merged(gh, 3)
    ship(tmp_path, gh, retired={"S-02": None}, **SHORT)
    [n] = withdrawals(gh)
    result = ship(tmp_path, gh, retired={"S-02": None}, **SHORT)
    assert list(withdrawals(gh)) == [n] and gh.issues[n]["state"] == "open"
    assert result["withdrawals"] == [] and result["swept"] == []


def test_a_claimed_unit_the_spec_dropped_gets_a_linked_withdrawal(tmp_path):
    gh = Tracker()
    ship(tmp_path, gh)
    gh.issues[3]["labels"].append("cto:admitted")
    result = ship(tmp_path, gh, retired={"S-02": None}, **SHORT)
    assert gh.issues[3]["state"] == "open"
    [issue] = withdrawals(gh).values()
    assert "#3" in issue["title"] and "still open" in issue["body"]
    assert [t["key"] for t in result["touched"]] == ["S-02"]


def test_an_untouched_withdrawal_closes_when_its_unit_returns(tmp_path):
    gh = Tracker()
    ship(tmp_path, gh)
    merged(gh, 3)
    ship(tmp_path, gh, retired={"S-02": None}, **SHORT)
    [n] = withdrawals(gh)
    ship(tmp_path, gh)                                  # S-02 is back in the cut
    assert gh.issues[n]["state_reason"] == "not_planned"
    live, _ = standing(tmp_path / "emissions.jsonl", REPO)
    assert "S-02" + WITHDRAWAL_SUFFIX not in live


def test_an_untouched_unit_that_leaves_is_still_just_closed(tmp_path):
    gh = Tracker()
    ship(tmp_path, gh)
    result = ship(tmp_path, gh, retired={"S-02": None}, **SHORT)
    assert gh.issues[3]["state_reason"] == "not_planned"
    assert withdrawals(gh) == {} and result["withdrawals"] == []
