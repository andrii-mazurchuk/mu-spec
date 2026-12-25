"""A supersession strands an importer that cites an OLDER label of the entry
it retires -- and stranding is admitted, never refused (PU 46f82244).

project mu-spec, 12-25: a patch retiring S-779 was refused 409 because its
13 importers cite S-640/S-602/... (older labels in S-779's chain). Their
`bad_import` reads "S-640 is superseded by <new id>", which names no id the
amendment retires, so the stranded-by-this-supersession check classed it as
a broken edge.
"""

from __future__ import annotations

import json

from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)

FENCE = "```py\ndef pay(x: int) -> str: ...\n```"


def amend(store, prompts, mid, *entries):
    return call(store, prompts, "POST", "/projects/m/amendments",
                {"in_response_to": mid, "slice": "listings", "entries": list(entries)})


def _legacy_imports(store, ident, imports_line):
    """Rewrite a stored entry into the older style whose Imports cite ids."""
    path = next(p for p in (store._root / "m").rglob("*.jsonl")
                if f'"id": "{ident}"' in p.read_text(encoding="utf-8"))
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["id"] == ident:
            first, _, rest = rec["body"].partition("\n")
            rec["body"] = imports_line + "\n" + rest
            rec.pop("rules", None)
        out.append(json.dumps(rec))
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def test_an_importer_citing_an_older_label_is_stranded_not_refused(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "S", "title": "pay", "derives_from": ["A-01"],
                                         "body": "Imports:\n\nv1.\n\n" + FENCE})
    (old_label,) = out["created"]
    # Non-preserving: the label no longer carries, it resolves by live successor.
    _, out = amend(store, prompts, mid, {
        "layer": "S", "title": "pay", "derives_from": ["A-01"], "supersedes": old_label,
        "body": "Imports:\n\nv2.\n\n```py\ndef pay(x: int, c: str) -> str: ...\n```"})
    (live,) = out["created"]
    _, out = amend(store, prompts, mid, {"layer": "S", "title": "user", "derives_from": ["A-01"],
                                         "depends_on": [live],
                                         "body": "Imports: pay\n\n```py\nY = 1\n```"})
    (user,) = out["created"]
    _legacy_imports(store, user, f"Imports: {old_label} pay")

    status, out = amend(store, prompts, mid, {
        "layer": "S", "title": "pay", "derives_from": ["A-01"], "supersedes": live,
        "body": "Imports:\n\nv3.\n\n```py\ndef pay(x: int, c: str, d: str) -> str: ...\n```"})
    assert status == 200, out
    assert out["admitted"] is True
    assert user in {r["id"] for r in out["stale_references"]}


def test_an_import_of_something_never_retired_here_still_refuses(store, prompts):
    """The widening is exact: only "superseded by <a successor this amendment
    creates>" is this amendment's stranding."""
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "S", "title": "pay", "derives_from": ["A-01"],
                                         "body": "Imports:\n\nv1.\n\n" + FENCE})
    (pay,) = out["created"]
    status, out = amend(store, prompts, mid, {
        "layer": "S", "title": "user", "derives_from": ["A-01"],
        "body": "Imports: pay\n\n```py\nY = 1\n```"})
    assert status == 409, out
