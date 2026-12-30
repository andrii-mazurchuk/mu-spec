"""The generated spec view: mu-spec's half (docs/SPEC_VIEW_CONTRACT.md).

mu-spec computes, stores and checks. It never writes a word of a page: the
authored slots come from sessions run elsewhere, through `submit_generation`,
and every number on a page is computed here on load (tier 1). The checks on a
submission are definitional -- a wrong shape, a missing cite, an unknown id,
an over-size field -- never a judgement of whether the page is any good.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

from mu_spec import kit_spec
from mu_spec.body import ID_RE, quoted
from mu_spec.graph import Graph
from mu_spec.identifiers import (
    ALL_LAYERS, ARCHITECTURE, BEHAVIOUR, INTENT, LEGACY_SEPARATOR, SEPARATOR, SPEC, TEST,
    InvalidIdentifier, parse, sort_key,
)
from mu_spec.inbox import PENDING
from mu_spec.issues import ESCALATED
from mu_spec.storage import Manifest, ProjectStore

GENERATIONS, REQUESTS, READS = "generations", "requests", "read"
SLICE_LAYERS = (BEHAVIOUR, ARCHITECTURE, SPEC)


class ViewError(ValueError):
    """A submission or request the contract refuses. The message names the
    slot and the rule, so the session can fix exactly that."""


# -- shared ----------------------------------------------------------------


def _live_slice_entries(graph: Graph, manifest: Manifest) -> dict[str, list]:
    return {name: [graph.get(i) for i in sorted(sl.members, key=sort_key) if i in graph]
            for name, sl in manifest.slices.items()}


def _tests_under(graph: Graph, roots) -> set:
    """Live T entries reachable down the derives_from tree from `roots`."""
    seen, out, todo = set(), set(), list(roots)
    while todo:
        node = todo.pop()
        for child in graph.children(node):
            if child in seen or child not in graph:
                continue
            seen.add(child)
            if child.layer == TEST:
                out.add(child)
            else:
                todo.append(child)
    return out


def _area(graph: Graph, manifest: Manifest, ident) -> str:
    owner = manifest.slice_of(ident)
    if owner is None and ident.layer == TEST:
        entry = graph.get(ident)
        for parent in (entry.derives_from if entry else ()):
            owner = manifest.slice_of(parent)
            if owner:
                break
    return owner or "project"


def _live_head(graph: Graph, ident):
    seen = {ident}
    while (nxt := graph.superseded_by(ident)) is not None and nxt not in seen:
        ident = nxt
        seen.add(ident)
    return ident


def _cites(value: Any) -> list[str]:
    """Every cite anywhere in a slot value: `cites` lists, and in a v4
    visual the parts' `entries` lists and each scenario's `entry`."""
    out: list[str] = []
    if isinstance(value, dict) and isinstance(value.get("html"), str):
        # v6 (12-28): a free page cites what its HTML names.
        return [m.group(0).replace(LEGACY_SEPARATOR, SEPARATOR) for m in ID_RE.finditer(value["html"])]
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("cites", "entries") and isinstance(inner, list):
                out.extend(str(c) for c in inner)
            elif key == "entry" and isinstance(inner, str):
                out.append(inner)
            else:
                out.extend(_cites(inner))
    elif isinstance(value, list):
        for inner in value:
            out.extend(_cites(inner))
    return out


def _html_cites(value: Any) -> set[str]:
    """The ids a value names only through v6 HTML (a page, or a list holding one)."""
    if isinstance(value, dict) and isinstance(value.get("html"), str):
        return set(_cites(value))
    if isinstance(value, list):
        return set().union(*(_html_cites(v) for v in value)) if value else set()
    return set()


def _high_water(graph: Graph) -> dict[str, int]:
    """Per layer, the highest id number the graph holds, live or retired. Ids
    are numbered in creation order, so this marks what existed at a moment."""
    out: dict[str, int] = {}
    for ident in [e.id for e in graph.entries()] + list(graph.superseded()):
        out[ident.layer] = max(out.get(ident.layer, 0), ident.number)
    return out


def _stale(graph: Graph, manifest: Manifest, value: Any, high: dict | None = None) -> list[dict]:
    """Each cite retired since, with its live successor. A v6 page names ids
    in free prose, so an id its HTML names that was already retired when the
    page was written (its successor within `high`, the generation's mark) is
    an example, not a cite that went stale (12-29). A generation stored
    without the mark reads as before."""
    out, seen = [], set()
    html = _html_cites(value) if high else set()
    for cite in _cites(value):
        if cite in seen:
            continue
        seen.add(cite)
        try:
            ident = parse(cite)
        except InvalidIdentifier:
            continue
        succ = graph.superseded_by(ident)
        if succ is not None and cite in html and succ.number <= high.get(succ.layer, 0):
            continue
        if succ is not None:
            now = _live_head(graph, ident)
            out.append({"cite": cite, "now": str(now), "area": _area(graph, manifest, now)})
    return out


def _latest_slots(store: ProjectStore, project: str, as_of: int | None = None) -> dict[str, dict]:
    """Per slot, the latest submission at or before generation `as_of`."""
    out: dict[str, dict] = {}
    for gen in store.read_view(project, GENERATIONS):
        if as_of is not None and gen["n"] > as_of:
            break
        for name, value in gen["slots"].items():
            out[name] = {"n": gen["n"], "value": value, "high": gen.get("high")}
    return out


def _read_mark(store: ProjectStore, project: str) -> dict:
    marks = store.read_view(project, READS)
    return marks[-1] if marks else {"n": 0, "at": None}


CLAIM_SECONDS = 3600  # a claim older than this was a session that died


def _runs(store: ProjectStore, project: str) -> dict[str, dict]:
    """Every regenerate run, folded from the append-only log: the run line,
    items added later (topics the slots session named), item claims and
    completions. A run is open while any item is not done."""
    runs: dict[str, dict] = {}
    for line in store.read_view(project, REQUESTS):
        rid = line["id"]
        if "items" in line:  # the run itself
            runs[rid] = {**line, "items": {i["id"]: {**i, "status": "open"} for i in line["items"]}}
        elif rid in runs and "add_items" in line:
            for i in line["add_items"]:
                runs[rid]["items"].setdefault(i["id"], {**i, "status": "open"})
        elif rid in runs and line.get("item") in runs[rid]["items"]:
            runs[rid]["items"][line["item"]].update(
                {k: line[k] for k in ("status", "session", "at") if k in line})
    for run in runs.values():
        run["status"] = ("complete" if all(i["status"] == "done" for i in run["items"].values())
                         else "open")
    return runs


TOPICS = "topics"


def _topic_defs(store: ProjectStore, project: str) -> dict[str, dict]:
    """The live custom topics, by id. Custom topics are defined on request
    (define_view_topic: title, line, the slice it sits under, the entries it
    is about); topics a slots session named before 12-23 keep serving as
    `generated` until retired. A slice's own topic is not here: it is the
    slice page, one per slice, computed."""
    out: dict[str, dict] = {}
    legacy = (_latest_slots(store, project).get("topics") or {}).get("value") or []
    for t in legacy:
        out[t["id"]] = {"id": t["id"], "title": t["title"], "line": t["line"], "slice": None,
                        "entries": list(t.get("cites") or []), "kind": "generated"}
    for line in store.read_view(project, TOPICS):
        if line.get("retired"):
            out.pop(line["id"], None)
        else:
            out[line["id"]] = {**{k: line.get(k) for k in ("id", "title", "line", "slice")},
                               "entries": list(line.get("entries") or []), "kind": "custom"}
    return out


def _topic_scope(graph: Graph, topic: dict, page: Any) -> set:
    """What a custom topic is about: its declared entries (at their live
    heads) and what the page cites. A change there regenerates it; nothing
    else does (Andrey 12-23: update that topic, not the others)."""
    out = set()
    for c in list(topic.get("entries") or []) + _cites(page):
        try:
            out.add(_live_head(graph, parse(c)))
        except InvalidIdentifier:
            continue
    return out


def define_topic(store: ProjectStore, project: str, body: dict,
                 now_fn: Callable[[], float] = time.time) -> dict:
    """Create, update or retire a custom topic -- only ever on request. The
    page itself is written by a page session on the next regenerate."""
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    tid = body.get("id")
    if not isinstance(tid, str) or not tid or not tid.replace("-", "").isalnum() \
            or tid != tid.lower():
        raise ViewError("'id' is lowercase letters, digits and '-'")
    if body.get("retire") is True:
        if tid not in _topic_defs(store, project):
            raise ViewError(f"no live topic {tid!r}")
        store.append_view(project, TOPICS, {"id": tid, "retired": True, "at": now_fn()})
        return {"project": project, "id": tid, "retired": True}
    # v4: a topic id is a link target (`#/topic?page=<id>`), so it is never
    # reused once retired and never shadows a slice's own topic. Ids re-made
    # before this rule keep serving.
    if tid in manifest.slices:
        raise ViewError(f"'id': {tid!r} is a slice; a slice's topic is its own page")
    if tid not in _topic_defs(store, project) and any(
            line["id"] == tid and line.get("retired") for line in store.read_view(project, TOPICS)):
        raise ViewError(f"'id': {tid!r} was retired; a topic id is never reused")
    chk = _Check(graph, manifest)
    chk.fields("topic", body, ("id", "title", "line", "entries"), ("slice", "retire"))
    chk.text("topic.title", body["title"], CAPS["topic_title"])
    chk.text("topic.line", body["line"], CAPS["topic_line"])
    chk.cites("topic.entries", body["entries"])
    if body.get("slice") is not None and body["slice"] not in manifest.slices:
        raise ViewError(f"'slice': {body['slice']!r} is not a slice")
    record = {"id": tid, "title": body["title"], "line": body["line"],
              "slice": body.get("slice"), "entries": list(body["entries"]), "at": now_fn()}
    store.append_view(project, TOPICS, record)
    return {"project": project, **record, "kind": "custom"}


def _open_run(store: ProjectStore, project: str) -> dict | None:
    return next((r for r in _runs(store, project).values() if r["status"] == "open"), None)


def _run_json(run: dict) -> dict:
    items = list(run["items"].values())
    return {**{k: v for k, v in run.items() if k != "items"}, "items": items,
            "done": sum(1 for i in items if i["status"] == "done"), "total": len(items)}


# -- 1. computed reads -------------------------------------------------------


def overview(store: ProjectStore, project: str, gate_report: dict,
             unassigned_tests: int, inbox, issues) -> dict:
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    layers = {k: 0 for k in ALL_LAYERS}
    for entry in graph.entries():
        layers[entry.id.layer] = layers.get(entry.id.layer, 0) + 1

    slots = _latest_slots(store, project)
    index = slots.get("slice_index", {}).get("value") or {}
    members = _live_slice_entries(graph, manifest)
    order = [s for s in index.get("order", []) if s in members]
    order += [s for s in manifest.slices if s not in order]

    targets = _live_targets(store, project, graph, manifest)
    back = _backlinks(slots)
    stale_pages = 0
    for slot in slots.values():
        if _stale(graph, manifest, slot["value"], slot.get("high")) or _removed_links(slot["value"], targets):
            stale_pages += 1

    def v4(page: Any) -> dict:
        """The v4 facts of a page: its shape (3 or 4, null when none) and
        its lead question (null on a v3 page)."""
        if not page:
            return {"shape": None, "question": None}
        if "html" in page:
            return {"shape": 6, "question": None}
        if "sections" in page:
            return {"shape": 4, "question": (page.get("lead") or {}).get("question")}
        return {"shape": 3, "question": None}

    slices = []
    for name in order:
        entries = members[name]
        per = {k: sum(1 for e in entries if e.id.layer == k) for k in SLICE_LAYERS}
        reached = next((k for k in reversed(SLICE_LAYERS) if per[k]), None)
        page = slots.get(f"slice:{name}", {}).get("value")
        line = (index.get("lines") or {}).get(name)
        slices.append({
            "name": name, "entries": len(entries), "layers": per, "reached": reached,
            "tests": len(_tests_under(graph, [e.id for e in entries if e.id.layer == SPEC])),
            "line": line["text"] if line else None,
            # `page`: "topic" (the slice's topic page, 12-23), "legacy" (the
            # v3 slice shape, still served) or null (not generated).
            "page": None if page is None else (
                "topic" if "blocks" in page or "sections" in page or "html" in page else "legacy"),
            "shape": v4(page)["shape"],
            "explained": None if page is None or "blocks" in page or "sections" in page or "html" in page else {
                "data_flow": bool(page.get("data_flow")), "info_flow": bool(page.get("info_flow")),
                "gates": bool(page.get("gates"))},
            "stale": _stale(graph, manifest, [line, page],
                            slots.get(f"slice:{name}", {}).get("high")),
        })

    intent = slots.get("intent", {}).get("value")
    glossary = slots.get("glossary", {}).get("value")
    # Every slice with entries is a topic (its page), then the custom topics.
    topics = []
    for s in slices:
        if not s["entries"]:
            continue
        page = slots.get(f"slice:{s['name']}", {}).get("value") or {}
        topics.append({"id": s["name"], "page": f"slice:{s['name']}", "kind": "slice",
                       "title": s["name"], "line": s["line"], "slice": s["name"],
                       "illustration": bool(page.get("illustration")),
                       "touches": [s["name"]], "stale": s["stale"], **v4(page),
                       "coverage": _coverage(graph, manifest, s["name"], page),
                       "backlinks": len({x["from"] for x in back.get(s["name"], [])}),
                       "removed_links": _removed_links(page, targets)})
    for t in _topic_defs(store, project).values():
        page = slots.get(f"topic:{t['id']}", {}).get("value") or {}
        touched = sorted({_area(graph, manifest, i) for i in _topic_scope(graph, t, page)}
                         - {"project"})
        topics.append({"id": t["id"], "page": f"topic:{t['id']}", "kind": t["kind"],
                       "title": t["title"], "line": t["line"], "slice": t["slice"],
                       "illustration": bool(page.get("illustration")), "touches": touched,
                       "stale": _stale(graph, manifest, page,
                                       slots.get(f"topic:{t['id']}", {}).get("high")),
                       **v4(page),
                       "backlinks": len({x["from"] for x in back.get(t["id"], [])}),
                       "removed_links": _removed_links(page, targets)})
    # C17, reported and never refused (no metric gates): pages whose visual
    # kinds run in the same sequence.
    by_kinds: dict[tuple, list[str]] = {}
    for name, s in slots.items():
        kinds = _visual_kinds(s["value"])
        if kinds and _page_id(name):
            by_kinds.setdefault(tuple(kinds), []).append(_page_id(name))
    same_kinds = sorted(sorted(ids) for ids in by_kinds.values() if len(ids) > 1)

    gens = _generations(store, project)
    mark = _read_mark(store, project)
    unread = [g for g in gens if g["n"] > mark["n"]]
    running = _open_run(store, project)
    waiting = (len(inbox.list(status=PENDING, project=project))
               + len(issues.list(project=project, status=ESCALATED)))
    findings = gate_report.get("findings", [])
    by_kind: dict[str, int] = {}
    for f in findings:
        by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
    return {
        "project": project,
        "status": {"sound": gate_report.get("sound"), "complete": gate_report.get("complete"),
                   "clean": gate_report.get("clean"), "findings": len(findings),
                   "cosmetic": len(gate_report.get("cosmetic", [])), "by_kind": by_kind,
                   "unserved": by_kind.get("unserved", 0), "unassigned_tests": unassigned_tests,
                   "waiting": waiting, "stale_pages": stale_pages,
                   "same_visual_kinds": same_kinds},
        "layers": layers,
        "intent_entries": [{"id": str(e.id), "title": e.display_title}
                           for e in graph.entries() if e.id.layer == INTENT],
        "slices": slices,
        "intent": None if intent is None else {**intent, "stale": _stale(graph, manifest, intent)},
        "glossary": None if glossary is None else {"terms": glossary,
                                                   "stale": _stale(graph, manifest, glossary)},
        "topics": topics,
        "generation": None if not gens else {k: gens[-1][k] for k in
                                             ("n", "at", "covered", "topics_covered", "complete")},
        "unread": {"generations": len(unread),
                   "changes": sum(len(g["changes"]) for g in unread)},
        "read_mark": mark,
        "pending": {"regenerate": running["id"] if running else None},
        "in_progress": None if running is None else _progress(running),
    }


def _progress(run: dict) -> dict:
    """Run progress, with the slots item apart from the pages, so a page
    can say "slots done · 1 of 7 pages" honestly."""
    items = list(run["items"].values())
    pages = [i for i in items if i["kind"] != "slots"]
    return {"n": run["n"], "done": sum(1 for i in items if i["status"] == "done"),
            "total": len(items),
            "slots_done": any(i["kind"] == "slots" and i["status"] == "done" for i in items),
            "pages_done": sum(1 for i in pages if i["status"] == "done"),
            "pages_total": len(pages)}


def coverage(store: ProjectStore, project: str, unassigned_tests: int) -> dict:
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    rows = [{"id": str(e.id), "title": e.display_title, "slice": manifest.slice_of(e.id),
             "tests": len(_tests_under(graph, [e.id]))}
            for e in graph.entries() if e.id.layer == BEHAVIOUR]
    rows.sort(key=lambda r: (r["tests"] > 0, sort_key(parse(r["id"]))))
    return {"project": project, "behaviours": rows, "total": len(rows),
            "untested": sum(1 for r in rows if not r["tests"]),
            "unassigned_tests": unassigned_tests}


# -- 2. requests ---------------------------------------------------------------


CHANGE_KINDS = ("derivation", "correction", "reaffirm")  # lifecycle kinds that move entries


def _changed_since(events, project: str, since: int) -> set:
    """Entry ids created or retired since lifecycle seq `since`."""
    out = set()
    for e in events.list(project=project, since=since):
        if e.kind in CHANGE_KINDS:
            for ref in e.refs:
                try:
                    out.add(parse(ref))
                except InvalidIdentifier:
                    continue
    return out


def _plan(store: ProjectStore, project: str, events, full: bool = False) -> tuple[list[dict], int]:
    """The work a regenerate needs, computed from the graph (contract v3).
    `slots` always; a slice item per slice with entries that has no page,
    has entries changed since the last run, or whose page cites a retired
    entry; a topic item per custom topic (defined on request) with no page, a
    change in its scope, or a stale cite. Pages nothing touched get no item."""
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    runs = _runs(store, project)
    # A targeted run (`only`) is not a sweep: it never moves the baseline.
    since = max((r["log_seq"] for r in runs.values() if not r.get("only")), default=None)
    changed = _changed_since(events, project, since) if since is not None else None
    slots = _latest_slots(store, project)
    targets = _live_targets(store, project, graph, manifest)

    def outdated(page) -> bool:
        # `full` (a person's ask, e.g. after the page prompts changed): every page is due.
        return full or bool(_stale(graph, manifest, page["value"], page.get("high"))
                    or _removed_links(page["value"], targets))

    items = [{"id": "slots", "kind": "slots", "target": None}]
    for name, entries in _live_slice_entries(graph, manifest).items():
        if not entries:
            continue  # nothing to explain yet; the page reads "not explained"
        page = slots.get(f"slice:{name}")
        moved = changed is None or any(
            _area(graph, manifest, _live_head(graph, i)) == name for i in changed)
        if page is None or moved or outdated(page):
            items.append({"id": f"slice:{name}", "kind": "slice", "target": name})
    for t in _topic_defs(store, project).values():
        page = slots.get(f"topic:{t['id']}")
        scope = _topic_scope(graph, t, page["value"] if page else None)
        moved = changed is not None and any(_live_head(graph, i) in scope for i in changed)
        if page is None or moved or outdated(page):
            items.append({"id": f"topic:{t['id']}", "kind": "topic", "target": t["id"]})
    return items, events._last_seq()


def _targeted(store: ProjectStore, project: str, graph, only: list[str]) -> list[dict]:
    """The items of a targeted run (Andrey 12-26): exactly the named pages,
    each a slice with entries or a live custom topic. Never the slots."""
    slices = {n for n, e in _live_slice_entries(graph, store.load_manifest(project)).items() if e}
    topics = set(_topic_defs(store, project))
    items = []
    for page_id in dict.fromkeys(only):
        kind, _, target = page_id.partition(":")
        if not ((kind == "slice" and target in slices) or (kind == "topic" and target in topics)):
            raise ViewError(f"'only' names {page_id!r}, which is no page: "
                            "use slice:<name> (a slice with entries) or topic:<id>")
        items.append({"id": page_id, "kind": kind, "target": target})
    return items


def regenerate(store: ProjectStore, project: str, body: dict, events,
               now_fn: Callable[[], float] = time.time) -> dict:
    """Plan one run and record it. While a run is open, asking again returns
    that run (`replayed`). No I entries: nothing to explain yet."""
    if body.get("kind", "regenerate") != "regenerate":
        raise ViewError("'kind' must be 'regenerate'")
    graph = store.load_graph(project)
    if not any(e.id.layer == INTENT for e in graph.entries()):
        raise ViewError("nothing to explain yet: the project has no intent entries")
    only, comment = body.get("only"), body.get("comment")
    if only is not None and (not isinstance(only, list) or not only
                             or not all(isinstance(i, str) for i in only)):
        raise ViewError("'only' must be a non-empty list of page ids (slice:<name>, topic:<id>)")
    if comment is not None and not isinstance(comment, str):
        raise ViewError("'comment' must be a string")
    if comment is not None and only is None:
        raise ViewError("'comment' needs 'only': name the page it is about")
    if only is not None and body.get("full") is True:
        raise ViewError("'only' and 'full' exclude each other")
    with store.view_lock():
        running = _open_run(store, project)
        if running and only is not None:
            # Never replay a targeted ask: the open run would drop its comment.
            raise ViewError(f"run {running['id']} is still open; ask again when it completes")
        if running:
            return {**_run_json(running), "replayed": True}
        if only is not None:
            items, seq = _targeted(store, project, graph, only), events._last_seq()
        else:
            items, seq = _plan(store, project, events, full=body.get("full") is True)
        runs = _runs(store, project)
        n = max((r["n"] for r in runs.values()), default=0) + 1
        record = {"id": f"vr-{n}", "kind": "regenerate", "n": n, "at": now_fn(),
                  "log_seq": seq, "items": items}
        if only is not None:
            record.update(only=[i["id"] for i in items], comment=comment)
        store.append_view(project, REQUESTS, record)
    return _run_json(_runs(store, project)[record["id"]])


def list_runs(store: ProjectStore, project: str, status: str | None) -> dict:
    rows = [_run_json(r) for r in _runs(store, project).values()]
    if status:
        rows = [r for r in rows if r["status"] == status]
    return {"project": project, "runs": rows}


def _claimable(item: dict, now: float) -> bool:
    return item["status"] == "open" or (
        item["status"] == "claimed" and now - item.get("at", 0) > CLAIM_SECONDS)


def open_work(store: ProjectStore) -> dict:
    """Unit-wide, for the pu watch: every open item of every open run. `key`
    is stable per item, so a watch fires once per item."""
    out = []
    for project in store.list_projects():
        for run in _runs(store, project).values():
            if run["status"] != "open":
                continue
            for item in run["items"].values():
                if item["status"] != "done":
                    out.append({"key": f"{project}/{run['id']}/{item['id']}",
                                "project": project, "run": run["id"], "item": item["id"],
                                "kind": "slots" if item["kind"] == "slots" else "page",
                                "status": item["status"]})
    return {"items": out}


def claim(store: ProjectStore, body: dict, events,
          now_fn: Callable[[], float] = time.time) -> dict:
    """A session takes the oldest open item of its kind (`slots` or `page`)
    across projects and gets its scope back. `{item: null}` when none."""
    kind = body.get("kind")
    if kind not in ("slots", "page"):
        raise ViewError("'kind' must be 'slots' or 'page'")
    session = str(body.get("session") or "")
    now = now_fn()
    with store.view_lock():
        for project in store.list_projects():
            for run in _runs(store, project).values():
                if run["status"] != "open":
                    continue
                for item in run["items"].values():
                    if (item["kind"] == "slots") != (kind == "slots") or not _claimable(item, now):
                        continue
                    store.append_view(project, REQUESTS, {"id": run["id"], "item": item["id"],
                                                          "status": "claimed",
                                                          "session": session, "at": now})
                    return {"project": project, "run": run["id"], "n": run["n"],
                            "item": item["id"], "kind": item["kind"], "target": item["target"],
                            "scope": scope(store, project, run["id"], item["id"], events)}
    return {"item": None}


def scope(store: ProjectStore, project: str, run_id: str, item_id: str, events) -> dict:
    """Exactly what one item's session reads (Andrey 12-23: scope per page
    carefully). `read` is the entry ids, by layer; `changed` the ids in that
    scope created or retired since the previous run; `stale` the page's
    cites retired since it was written; `page` the stored slot, if any."""
    runs = _runs(store, project)
    run = runs.get(run_id)
    if run is None or item_id not in run["items"]:
        raise ViewError(f"no work item {run_id}/{item_id}")
    item = run["items"][item_id]
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    previous = [r["log_seq"] for r in runs.values() if r["n"] < run["n"] and not r.get("only")]
    changed = _changed_since(events, project, max(previous)) if previous else None
    slots = _latest_slots(store, project)

    if item["kind"] == "slots":
        ids = [e.id for e in graph.entries() if e.id.layer in (INTENT, BEHAVIOUR)]
        page = {k: (slots.get(k) or {}).get("value")
                for k in ("intent", "slice_index", "glossary")}
        in_scope = None  # project-wide: the change lines need every area
        extra = {"slices": list(manifest.slices),
                 "first": not previous}
    elif item["kind"] == "slice":
        entries = _live_slice_entries(graph, manifest).get(item["target"], [])
        roots = [e.id for e in entries]
        ids = roots + sorted(_tests_under(graph, [i for i in roots if i.layer == SPEC]),
                             key=sort_key)
        page = (slots.get(item["id"]) or {}).get("value")
        in_scope = item["target"]
        extra = {}
    else:
        listed = _topic_defs(store, project).get(item["target"])
        page = (slots.get(item["id"]) or {}).get("value")
        cited = _topic_scope(graph, listed or {}, page)
        around = set(cited)
        for i in cited:  # one hop: what the cited entries stand on and need
            around.update(graph.parents(i))
            around.update(graph.dependencies(i))
        ids = sorted((i for i in around if i in graph), key=sort_key)
        in_scope = None
        extra = {"topic": listed}

    if item["kind"] != "slots":
        extra["comment"] = run.get("comment")  # a targeted run's request; None otherwise
        # v4: what a page may link to (checked at write) and the visual kinds
        # every other page already uses (C17: no two pages alike).
        members = _live_slice_entries(graph, manifest)
        topics = [{"id": s, "kind": "slice", "title": s,
                   "question": ((slots.get(f"slice:{s}") or {}).get("value") or {})
                   .get("lead", {}).get("question")}
                  for s, e in members.items() if e]
        topics += [{"id": t["id"], "kind": t["kind"], "title": t["title"],
                    "question": ((slots.get(f"topic:{t['id']}") or {}).get("value") or {})
                    .get("lead", {}).get("question")}
                   for t in _topic_defs(store, project).values()]
        extra["topics"] = [t for t in topics if f"{'slice' if t['kind'] == 'slice' else 'topic'}:"
                           f"{t['id']}" != item_id]
        extra["glossary"] = (slots.get("glossary") or {}).get("value") or []
        if item["kind"] == "slice":
            # v5: the slice's B and A entries its current page does not yet explain.
            extra["uncovered"] = _coverage(graph, manifest, item["target"], page)["missing"]
        extra["visual_kinds"] = {
            _page_id(n): k for n, s in slots.items()
            if n != item_id and _page_id(n) and (k := _visual_kinds(s["value"]))}

    read: dict[str, list[str]] = {}
    for i in ids:
        read.setdefault(i.layer, []).append(str(i))
    scope_set = set(ids)
    moved = sorted(
        (str(i) for i in (changed or set())
         if in_scope is None and (item["kind"] == "slots" or _live_head(graph, i) in scope_set)
         or in_scope is not None and _area(graph, manifest, _live_head(graph, i)) == in_scope),
        key=lambda s: sort_key(parse(s)))
    return {"project": project, "run": run_id, "item": item_id, "kind": item["kind"],
            "target": item["target"], "read": read,
            "changed": None if changed is None else [
                {"id": c, "now": str(_live_head(graph, parse(c))),
                 "area": _area(graph, manifest, _live_head(graph, parse(c)))} for c in moved],
            "stale": _stale(graph, manifest, page, (slots.get(item["id"]) or {}).get("high")),
            "page": page, **extra}


# -- 3. authored slots -----------------------------------------------------------

# intent_body 1200 -> 2400 (Andrey 12-26): room for a newcomer's story of the product.
CAPS = {"headline": 120, "intent_body": 2400, "change": 160, "changes": 1400,
        "term": 40, "means": 240, "terms": 16, "glossary": 3200,
        "line": 240, "responsibility": 1600, "diagram": 400, "gates": 600, "rules": 2400,
        "topic_title": 80, "topic_line": 160, "blocks": 4000, "block_title": 80,
        "controls": 200, "srcdoc": 60000}


class _Check:
    def __init__(self, graph: Graph, manifest: Manifest):
        self.graph, self.manifest = graph, manifest

    def fail(self, where: str, why: str):
        raise ViewError(f"{where}: {why}")

    def fields(self, where, value, required, optional=()):
        if not isinstance(value, dict):
            self.fail(where, "must be an object")
        missing = [k for k in required if k not in value]
        if missing:
            self.fail(where, f"missing {missing}")
        extra = sorted(set(value) - set(required) - set(optional))
        if extra:
            self.fail(where, f"unknown field(s) {extra}")

    def text(self, where, value, cap=None) -> int:
        if not isinstance(value, str) or not value.strip():
            self.fail(where, "must be non-empty text")
        if any(not quoted(m) for m in ID_RE.finditer(value)):
            self.fail(where, "an entry identifier is in the reading text; cites go in 'cites'")
        if cap is not None and len(value) > cap:
            self.fail(where, f"{len(value)} chars, over the cap of {cap}")
        return len(value)

    def paras(self, where, value, cap) -> int:
        if not isinstance(value, list) or not value:
            self.fail(where, "must be a non-empty list of paragraphs")
        n = sum(self.text(f"{where}[{i}]", p) for i, p in enumerate(value))
        if n > cap:
            self.fail(where, f"{n} chars, over the cap of {cap}")
        return n

    def cites(self, where, value):
        if not isinstance(value, list) or not value:
            self.fail(where, "needs at least one cite")
        for c in value:
            try:
                ident = parse(str(c))
            except InvalidIdentifier:
                self.fail(where, f"{c!r} is not an entry identifier")
            entry = self.graph.get(ident)
            if entry is None:
                self.fail(where, f"{c} does not exist")
            if self.graph.superseded_by(ident) is not None:
                self.fail(where, f"{c} is retired; cite its live head "
                                 f"{_live_head(self.graph, ident)}")

    def rule(self, where, value) -> int:
        self.fields(where, value, ("name", "says", "cites"))
        self.cites(f"{where}.cites", value["cites"])
        return self.text(f"{where}.name", value["name"]) + self.text(f"{where}.says", value["says"])

    def rules(self, where, value, cap) -> int:
        if not isinstance(value, list) or not value:
            self.fail(where, "must be a non-empty list of rule rows")
        n = sum(self.rule(f"{where}[{i}]", r) for i, r in enumerate(value))
        if n > cap:
            self.fail(where, f"{n} chars, over the cap of {cap}")
        return n

    def diagram(self, where, value, required=("nodes", "edges", "cites"), optional=()) -> int:
        self.fields(where, value, required, optional)
        nodes, edges = value["nodes"], value["edges"]
        if not isinstance(nodes, list) or len(nodes) < 2 or not isinstance(edges, list):
            self.fail(where, "needs at least two nodes and a list of edges")
        if len(edges) != len(nodes) - 1:
            self.fail(where, f"a diagram is a chain: {len(nodes)} nodes need "
                             f"{len(nodes) - 1} edges, not {len(edges)}")
        n = 0
        for kind, items in (("nodes", nodes), ("edges", edges)):
            for i, item in enumerate(items):
                self.fields(f"{where}.{kind}[{i}]", item, ("label",))
                n += self.text(f"{where}.{kind}[{i}].label", item["label"])
        self.cites(f"{where}.cites", value["cites"])
        if n > CAPS["diagram"]:
            self.fail(where, f"{n} chars, over the cap of {CAPS['diagram']}")
        return n


def _check_slot(chk: _Check, name: str, value: Any, topic_ids: set[str], first: bool,
                targets: frozenset = frozenset()):
    w = f"slots.{name}"
    if name == "intent":
        chk.fields(w, value, ("headline", "body", "cites"))
        chk.text(f"{w}.headline", value["headline"], CAPS["headline"])
        chk.paras(f"{w}.body", value["body"], CAPS["intent_body"])
        chk.cites(f"{w}.cites", value["cites"])
    elif name == "changes":
        if first:
            chk.fail(w, "the first generation has no changes: everything is new")
        if not isinstance(value, list) or not value:
            chk.fail(w, "must be a non-empty list of change lines")
        total = 0
        for i, line in enumerate(value):
            chk.fields(f"{w}[{i}]", line, ("area", "text", "cites"))
            if line["area"] != "project" and line["area"] not in chk.manifest.slices:
                chk.fail(f"{w}[{i}].area", f"{line['area']!r} is not a slice or 'project'")
            total += chk.text(f"{w}[{i}].text", line["text"], CAPS["change"])
            chk.cites(f"{w}[{i}].cites", line["cites"])
        if total > CAPS["changes"]:
            chk.fail(w, f"{total} chars, over the cap of {CAPS['changes']}")
    elif name == "glossary":
        # The project's core terms in plain words (Andrey 12-26), so every page can use
        # them the same way and a newcomer has one place to learn them.
        if not isinstance(value, list) or not 1 <= len(value) <= CAPS["terms"]:
            chk.fail(w, f"must be a list of 1-{CAPS['terms']} terms")
        seen, total = set(), 0
        for i, t in enumerate(value):
            chk.fields(f"{w}[{i}]", t, ("term", "means", "cites"))
            total += chk.text(f"{w}[{i}].term", t["term"], CAPS["term"])
            total += chk.text(f"{w}[{i}].means", t["means"], CAPS["means"])
            chk.cites(f"{w}[{i}].cites", t["cites"])
            key = t["term"].strip().lower()
            if key in seen:
                chk.fail(f"{w}[{i}].term", f"{t['term']!r} is defined twice")
            seen.add(key)
        if total > CAPS["glossary"]:
            chk.fail(w, f"{total} chars, over the cap of {CAPS['glossary']}")
    elif name == "slice_index":
        chk.fields(w, value, ("order", "lines"))
        if not isinstance(value["order"], list) or not isinstance(value["lines"], dict):
            chk.fail(w, "'order' is a list of slices and 'lines' an object by slice")
        for s in list(value["order"]) + list(value["lines"]):
            if s not in chk.manifest.slices:
                chk.fail(w, f"{s!r} is not a slice")
        for s, line in value["lines"].items():
            chk.fields(f"{w}.lines.{s}", line, ("text", "cites"))
            chk.text(f"{w}.lines.{s}.text", line["text"], CAPS["line"])
            chk.cites(f"{w}.lines.{s}.cites", line["cites"])
    elif name.startswith("slice:"):
        # Andrey 12-23: the slice page IS the slice's topic -- one visual
        # page per slice, in the topic shape. Pages stored in the old slice
        # shape still serve; new writes use this one.
        if name[len("slice:"):] not in chk.manifest.slices:
            chk.fail(w, f"{name[len('slice:'):]!r} is not a slice")
        _check_page(chk, w, value, topic_ids, targets, name[len("slice:"):])
    elif name.startswith("topic:"):
        if name[len("topic:"):] not in topic_ids:
            chk.fail(w, f"topic {name[len('topic:'):]!r} is not a defined topic; a custom "
                        "topic is created on request with define_view_topic")
        _check_page(chk, w, value, topic_ids, targets, name[len("topic:"):])
    else:
        chk.fail(w, "unknown slot; slots are intent, changes, slice_index, slice:<name>, "
                    "topic:<id>")


def _check_topic_page(chk: _Check, w: str, value: Any):
    chk.fields(w, value, ("blocks",), ("illustration",))
    if not isinstance(value["blocks"], list) or not value["blocks"]:
        chk.fail(f"{w}.blocks", "must be a non-empty list of blocks")
    total = 0
    for i, b in enumerate(value["blocks"]):
        bw = f"{w}.blocks[{i}]"
        kind = b.get("type") if isinstance(b, dict) else None
        if kind == "text":
            chk.fields(bw, b, ("type", "title", "body", "cites"))
            total += chk.paras(f"{bw}.body", b["body"], CAPS["blocks"])
            chk.cites(f"{bw}.cites", b["cites"])
        elif kind == "diagram":
            total += chk.diagram(bw, b, ("type", "title", "nodes", "edges", "cites"))
        elif kind == "rules":
            chk.fields(bw, b, ("type", "title", "rows"))
            total += chk.rules(f"{bw}.rows", b["rows"], CAPS["blocks"])
        else:
            chk.fail(bw, "'type' must be one of text, diagram, rules")
        total += chk.text(f"{bw}.title", b["title"], CAPS["block_title"])
    if total > CAPS["blocks"]:
        chk.fail(f"{w}.blocks", f"{total} chars, over the cap of {CAPS['blocks']}")
    ill = value.get("illustration")
    if ill is not None:
        chk.fields(f"{w}.illustration", ill, ("srcdoc", "controls"))
        if not isinstance(ill["srcdoc"], str) or not ill["srcdoc"].strip():
            chk.fail(f"{w}.illustration.srcdoc", "must be non-empty text")
        if len(ill["srcdoc"]) > CAPS["srcdoc"]:
            chk.fail(f"{w}.illustration.srcdoc",
                     f"{len(ill['srcdoc'])} chars, over the cap of {CAPS['srcdoc']}")
        chk.text(f"{w}.illustration.controls", ill["controls"], CAPS["controls"])


def _check_page(chk: _Check, w: str, value: Any, topic_ids, targets, self_id: str):
    """v4 (a lead and sections) by its keys; everything else is v3, which
    stays accepted so the live sessions keep working until their prompts
    move to v4 (the back-compat rule)."""
    if isinstance(value, dict) and "html" in value:
        _check_page_v6(chk, w, value)
    elif isinstance(value, dict) and "sections" in value:
        _check_topic_page_v4(chk, w, value, set(topic_ids), set(targets), self_id)
    else:
        _check_topic_page(chk, w, value)


# v6 "free pages" (Andrey 12-28, via frontend 4a30c423): one self-contained
# HTML page an agent writes from the run-6 prompt, plus its plan. Checked for
# shape and size only; what it cites is read off the HTML and reported as
# coverage, never refused.
V6_CAPS = {"html": 300_000, "plan": 50_000}


def _check_page_v6(chk: "_Check", w: str, value: dict):
    unknown = sorted(set(value) - {"html", "plan"})
    if unknown:
        chk.fail(w, f"a v6 page is {{html, plan?}}; unknown field(s) {unknown}")
    html = value.get("html")
    if not isinstance(html, str) or not html.strip():
        chk.fail(f"{w}.html", "must be a non-empty string: one self-contained HTML page")
    elif len(html) > V6_CAPS["html"]:
        chk.fail(f"{w}.html", f"{len(html)} chars, over the cap of {V6_CAPS['html']}")
    plan = value.get("plan")
    if plan is not None and (not isinstance(plan, str) or len(plan) > V6_CAPS["plan"]):
        chk.fail(f"{w}.plan", f"optional; a string of at most {V6_CAPS['plan']} chars")


# Andrey 12-26, provisional: "test your caps first".
V4_CAPS = {"lead_question": 240, "lead_answer": 240, "section_question": 120,
           "caption": 360, "caption_sentences": 3, "details": 1500, "why": 160,
           "reason": 160, "sections": 12, "links": 12, "visual": 24000,
           "intro_body": 1200, "intro_paras": 5}  # v5 (12-26): intro; sections 8 -> 12


def _sentences(text: str) -> int:
    return len([p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p])


def _question(chk: _Check, where: str, value: Any, cap: int):
    chk.text(where, value, cap)
    if not value.rstrip().endswith("?"):
        chk.fail(where, "a question must end in '?'")
    if _sentences(value) != 1:
        chk.fail(where, "a question is one sentence")


def _check_topic_page_v4(chk: _Check, w: str, value: dict, custom: set, targets: set,
                         self_id: str):
    chk.fields(w, value, ("lead", "sections"), ("links", "intro"))
    lead = value["lead"]
    chk.fields(f"{w}.lead", lead, ("question", "answer", "cites"))
    _question(chk, f"{w}.lead.question", lead["question"], V4_CAPS["lead_question"])
    chk.text(f"{w}.lead.answer", lead["answer"], V4_CAPS["lead_answer"])
    if _sentences(lead["answer"]) != 1:
        chk.fail(f"{w}.lead.answer", "the answer is one sentence")
    chk.cites(f"{w}.lead.cites", lead["cites"])

    def entry_ok(ident: str):
        try:
            chk.cites("", [ident])
        except ViewError as exc:
            return str(exc).lstrip(": ")
        return None

    if "intro" in value:
        # v5 (Andrey 12-26): the problem first, in a few short paragraphs, with one
        # picture of it. Any visual kind but a simulation (it has no place to fall back).
        intro = value["intro"]
        chk.fields(f"{w}.intro", intro, ("body", "cites"), ("visual",))
        if not isinstance(intro["body"], list) or not 1 <= len(intro["body"]) <= V4_CAPS["intro_paras"]:
            chk.fail(f"{w}.intro.body", f"must be a list of 1-{V4_CAPS['intro_paras']} paragraphs")
        chk.paras(f"{w}.intro.body", intro["body"], V4_CAPS["intro_body"])
        chk.cites(f"{w}.intro.cites", intro["cites"])
        if "visual" in intro:
            if isinstance(intro["visual"], dict) and intro["visual"].get("mode") == "sim":
                chk.fail(f"{w}.intro.visual", "the intro's picture may be any kind but a simulation")
            size = len(json.dumps(intro["visual"], ensure_ascii=False))
            if size > V4_CAPS["visual"]:
                chk.fail(f"{w}.intro.visual", f"{size} chars, over the cap of {V4_CAPS['visual']}")
            try:
                kit_spec.check(intro["visual"], f"{w}.intro.visual", entry_ok, targets.__contains__)
            except kit_spec.KitSpecError as exc:
                raise ViewError(str(exc)) from exc

    sections = value["sections"]
    if not isinstance(sections, list) or not 1 <= len(sections) <= V4_CAPS["sections"]:
        chk.fail(f"{w}.sections", f"must be a list of 1-{V4_CAPS['sections']} sections")
    bare = 0
    for i, s in enumerate(sections):
        sw = f"{w}.sections[{i}]"
        chk.fields(sw, s, ("question", "caption", "cites"),
                   ("details", "visual", "fallback", "deeper", "noVisual"))
        _question(chk, f"{sw}.question", s["question"], V4_CAPS["section_question"])
        chk.text(f"{sw}.caption", s["caption"], V4_CAPS["caption"])
        if _sentences(s["caption"]) > V4_CAPS["caption_sentences"]:
            chk.fail(f"{sw}.caption", f"at most {V4_CAPS['caption_sentences']} sentences")
        chk.cites(f"{sw}.cites", s["cites"])
        if "details" in s:  # optional: some sections need no fold (frontend 12-26)
            chk.text(f"{sw}.details", s["details"], V4_CAPS["details"])
        if ("visual" in s) == ("noVisual" in s):
            chk.fail(sw, "needs exactly one of 'visual' or 'noVisual'")
        if "noVisual" in s:
            bare += 1
            chk.fields(f"{sw}.noVisual", s["noVisual"], ("reason",))
            chk.text(f"{sw}.noVisual.reason", s["noVisual"]["reason"], V4_CAPS["reason"])
            if "fallback" in s:
                chk.fail(f"{sw}.fallback", "a fallback stands in for a visual; this section has none")
        else:
            for key in ("visual", "fallback"):
                if key not in s:
                    continue
                size = len(json.dumps(s[key], ensure_ascii=False))
                if size > V4_CAPS["visual"]:
                    chk.fail(f"{sw}.{key}", f"{size} chars, over the cap of {V4_CAPS['visual']}")
                try:
                    kit_spec.check(s[key], f"{sw}.{key}", entry_ok, targets.__contains__,
                                   static_only=key == "fallback")
                except kit_spec.KitSpecError as exc:
                    raise ViewError(str(exc)) from exc
            if s["visual"].get("mode") == "sim" and "fallback" not in s:
                chk.fail(sw, "a simulation needs a static fallback (a static diagram)")
        if "deeper" in s and (s["deeper"] not in custom or s["deeper"] == self_id):
            chk.fail(f"{sw}.deeper", f"{s['deeper']!r} is not another custom topic; define it "
                                     "first with define_view_topic")
    if bare * 5 > len(sections):
        chk.fail(f"{w}.sections", "at most 1 in 5 sections may have no visual")

    links = value.get("links", [])
    if not isinstance(links, list) or len(links) > V4_CAPS["links"]:
        chk.fail(f"{w}.links", f"must be a list of at most {V4_CAPS['links']} links")
    for i, link in enumerate(links):
        lw = f"{w}.links[{i}]"
        chk.fields(lw, link, ("target", "why"))
        if link["target"] not in targets or link["target"] == self_id:
            chk.fail(f"{lw}.target", f"no topic {link['target']!r} to link to")
        chk.text(f"{lw}.why", link["why"], V4_CAPS["why"])


# -- v4 reads: what links point where, and what moved under a page -------------


def _page_id(slot: str) -> str | None:
    for prefix in ("slice:", "topic:"):
        if slot.startswith(prefix):
            return slot[len(prefix):]
    return None


def _out_links(value: Any) -> list[tuple[str, str | None]]:
    """(target, why) for every forward pointer of a v4 page: its links, each
    section's `deeper`, and node hrefs (a node with its own topic)."""
    if not isinstance(value, dict) or "sections" not in value:
        return []
    out = [(lk["target"], lk.get("why")) for lk in value.get("links") or []]
    for s in value["sections"]:
        if s.get("deeper"):
            out.append((s["deeper"], None))
        for key in ("visual", "fallback"):
            for node in (s.get(key) or {}).get("nodes") or []:
                m = kit_spec.HREF.match(node.get("href") or "")
                if m:
                    out.append((m.group(1), None))
    return out


def _live_targets(store: ProjectStore, project: str, graph: Graph, manifest: Manifest) -> set:
    members = _live_slice_entries(graph, manifest)
    return {s for s, e in members.items() if e} | set(_topic_defs(store, project))


def _backlinks(slots: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for name, s in slots.items():
        src = _page_id(name)
        if src is None:
            continue
        seen = set()
        for target, why in _out_links(s["value"]):
            if target != src and (target, why) not in seen:
                seen.add((target, why))
                out.setdefault(target, []).append({"from": src, "why": why})
    return out


def _removed_links(value: Any, targets: set) -> list[str]:
    return sorted({t for t, _ in _out_links(value) if t not in targets})


def _section_stale(graph: Graph, manifest: Manifest, value: Any) -> list[list[dict]] | None:
    if not isinstance(value, dict) or "sections" not in value:
        return None
    return [_stale(graph, manifest, s) for s in value["sections"]]


def _coverage(graph: Graph, manifest: Manifest, slice_name: str, page: Any) -> dict:
    """Which of a slice's live B and A entries its page cites (v5, Andrey 12-26).
    Reported, never a gate: a page that explains less is still a page."""
    cited = set()
    for c in _cites(page):
        try:
            cited.add(_live_head(graph, parse(c)))
        except InvalidIdentifier:
            continue
    members = [e.id for e in _live_slice_entries(graph, manifest).get(slice_name, [])]
    out: dict = {}
    missing = []
    for key, layer in (("behaviour", BEHAVIOUR), ("architecture", ARCHITECTURE)):
        ids = [i for i in members if i.layer == layer]
        out[key] = {"cited": sum(1 for i in ids if i in cited), "total": len(ids)}
        missing += [i for i in ids if i not in cited]
    out["missing"] = [str(i) for i in sorted(missing, key=sort_key)]
    return out


def _visual_kinds(value: Any) -> list[str] | None:
    """The sequence of visual kinds down a v4 page (C17: no two pages alike)."""
    if not isinstance(value, dict) or "sections" not in value:
        return None
    out = []
    for s in value["sections"]:
        v = s.get("visual")
        if not v:
            out.append("none")
        elif v.get("mode") == "diagram":
            out.append("dynamic" if v.get("scenarios") else "diagram")
        else:
            out.append(v.get("mode"))
    return out


# The slots session no longer names topics (Andrey 12-23: custom topics only
# on request). A `topics` slot stored before that still serves.
SLOTS_ITEM_MAY_WRITE = ("intent", "changes", "slice_index", "glossary")


def submit_generation(store: ProjectStore, project: str, body: dict,
                      now_fn: Callable[[], float] = time.time) -> dict:
    """One work item's slots, into its run's generation. A slots item writes
    only the overview slots; a slice or topic item writes only its own page.
    Naming a topic with no page adds a topic item to the run."""
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    run_id, item_id = body.get("run"), body.get("item")
    slots = body.get("slots")
    if not isinstance(slots, dict) or not slots:
        raise ViewError("'slots' must be a non-empty object of slot name -> value")
    with store.view_lock():
        runs = _runs(store, project)
        run = runs.get(run_id)
        if run is None or run["status"] != "open" or item_id not in run["items"]:
            raise ViewError(f"'run'/'item' must name an item of an open run, not {run_id}/{item_id}")
        item = run["items"][item_id]
        if item["status"] == "done":
            raise ViewError(f"{run_id}/{item_id} is already done")
        allowed = SLOTS_ITEM_MAY_WRITE if item["kind"] == "slots" else (item_id,)
        stray = sorted(set(slots) - set(allowed))
        if stray:
            raise ViewError(f"{item_id} may write only {list(allowed)}, not {stray}")
        topic_ids = set(_topic_defs(store, project))
        first = not any(r["n"] < run["n"] for r in runs.values())
        chk = _Check(graph, manifest)
        targets = frozenset(_live_targets(store, project, graph, manifest))
        for name in slots:
            _check_slot(chk, name, slots[name], topic_ids, first=first, targets=targets)
        at = now_fn()
        store.append_view(project, GENERATIONS, {"n": run["n"], "at": at, "run": run_id,
                                                 "item": item_id, "slots": slots,
                                                 "high": _high_water(graph)})
        added: list[dict] = []
        store.append_view(project, REQUESTS, {"id": run_id, "item": item_id,
                                              "status": "done", "at": at})
    after = _run_json(_runs(store, project)[run_id])
    return {"project": project, "n": run["n"], "item": item_id, "slots": sorted(slots),
            "added_items": [i["id"] for i in added], "run_status": after["status"],
            "done": after["done"], "total": after["total"]}


# -- 4. reading authored slots ------------------------------------------------------


def _generations(store: ProjectStore, project: str) -> list[dict]:
    """Generations oldest first, one per run that has written anything: the
    submissions of a run grouped under its `n`."""
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    runs = {r["n"]: r for r in _runs(store, project).values()}
    by_n: dict[int, dict] = {}
    for sub in store.read_view(project, GENERATIONS):
        g = by_n.setdefault(sub["n"], {"n": sub["n"], "at": sub["at"], "run": sub.get("run"),
                                       "changes": [], "covered": [], "topics_covered": []})
        names = sub["slots"]
        g["changes"] += [{**c, "scope": _change_scope(graph, manifest, c["cites"])}
                         for c in names.get("changes") or []]
        g["covered"] += [k[len("slice:"):] for k in names if k.startswith("slice:")]
        g["topics_covered"] += [k[len("topic:"):] for k in names if k.startswith("topic:")]
    for g in by_n.values():
        run = runs.get(g["n"])
        g["complete"] = run is None or run["status"] == "complete"
    return [by_n[n] for n in sorted(by_n)]


def pages(store: ProjectStore, project: str, as_of: Any = None) -> dict:
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    gens = _generations(store, project)
    if as_of in (None, ""):
        n = gens[-1]["n"] if gens else 0
    else:
        try:
            n = int(as_of)
        except (TypeError, ValueError) as exc:
            raise ViewError("'as_of' must be a generation number") from exc
    slots = _latest_slots(store, project, n)
    targets = _live_targets(store, project, graph, manifest)
    back = _backlinks(slots)
    out = {}
    for name, s in slots.items():
        rec = {"n": s["n"], "value": s["value"],
               "stale": _stale(graph, manifest, s["value"], s["high"])}
        pid = _page_id(name)
        if pid is not None:
            # v4 reads (contract §3b); empty or null on a v3 page.
            rec["section_stale"] = _section_stale(graph, manifest, s["value"])
            rec["removed_links"] = _removed_links(s["value"], targets)
            rec["backlinks"] = back.get(pid, [])
        out[name] = rec
    return {"project": project, "as_of": n, "slots": out}


def _change_scope(graph: Graph, manifest: Manifest, cites: list[str]) -> dict:
    idents = []
    for c in cites:
        try:
            idents.append(parse(c))
        except InvalidIdentifier:
            continue
    return {"layers": sorted({i.layer for i in idents}, key=ALL_LAYERS.index),
            "entries": len(set(idents)),
            "areas": sorted({_area(graph, manifest, _live_head(graph, i)) for i in idents})}


def generations(store: ProjectStore, project: str) -> dict:
    marks = store.read_view(project, READS)
    out = []
    for g in reversed(_generations(store, project)):
        read_at = next((m["at"] for m in marks if m["n"] >= g["n"]), None)
        out.append({**g, "in_response_to": g["run"], "read_at": read_at})
    return {"project": project, "generations": out}


def mark_read(store: ProjectStore, project: str, body: dict,
              now_fn: Callable[[], float] = time.time) -> dict:
    n = body.get("n")
    gens = store.read_view(project, GENERATIONS)
    last = gens[-1]["n"] if gens else 0
    if not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= last:
        raise ViewError(f"'n' must be a generation number from 1 to {last}")
    mark = _read_mark(store, project)
    if n <= mark["n"]:
        return {"project": project, "read_mark": mark}
    record = {"n": n, "at": now_fn()}
    store.append_view(project, READS, record)
    return {"project": project, "read_mark": record}
