"""The generated spec view: mu-spec's half (docs/SPEC_VIEW_CONTRACT.md).

mu-spec computes, stores and checks. It never writes a word of a page: the
authored slots come from sessions run elsewhere, through `submit_generation`,
and every number on a page is computed here on load (tier 1). The checks on a
submission are definitional -- a wrong shape, a missing cite, an unknown id,
an over-size field -- never a judgement of whether the page is any good.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from mu_spec.body import ID_RE, quoted
from mu_spec.graph import Graph
from mu_spec.identifiers import (
    ALL_LAYERS, ARCHITECTURE, BEHAVIOUR, INTENT, SPEC, TEST, InvalidIdentifier, parse, sort_key,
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
    """Every cite anywhere in a slot value."""
    out: list[str] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "cites" and isinstance(inner, list):
                out.extend(str(c) for c in inner)
            else:
                out.extend(_cites(inner))
    elif isinstance(value, list):
        for inner in value:
            out.extend(_cites(inner))
    return out


def _stale(graph: Graph, manifest: Manifest, value: Any) -> list[dict]:
    out, seen = [], set()
    for cite in _cites(value):
        if cite in seen:
            continue
        seen.add(cite)
        try:
            ident = parse(cite)
        except InvalidIdentifier:
            continue
        if graph.superseded_by(ident) is not None:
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
            out[name] = {"n": gen["n"], "value": value}
    return out


def _read_mark(store: ProjectStore, project: str) -> dict:
    marks = store.read_view(project, READS)
    return marks[-1] if marks else {"n": 0, "at": None}


def _requests(store: ProjectStore, project: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for line in store.read_view(project, REQUESTS):
        out[line["id"]] = {**out.get(line["id"], {}), **line}
    return out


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

    stale_pages = 0
    for slot in slots.values():
        if _stale(graph, manifest, slot["value"]):
            stale_pages += 1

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
            "explained": None if page is None else {
                "data_flow": bool(page.get("data_flow")), "info_flow": bool(page.get("info_flow")),
                "gates": bool(page.get("gates"))},
            "stale": _stale(graph, manifest, [line, page]),
        })

    intent = slots.get("intent", {}).get("value")
    topic_list = slots.get("topics", {}).get("value") or []
    topics = []
    for t in topic_list:
        page = slots.get(f"topic:{t['id']}", {}).get("value") or {}
        touched = sorted({_area(graph, manifest, _live_head(graph, parse(c)))
                          for c in _cites([t, page])} - {"project"})
        topics.append({"id": t["id"], "title": t["title"], "line": t["line"],
                       "illustration": bool(page.get("illustration")), "touches": touched,
                       "stale": _stale(graph, manifest, [t, page])})

    gens = store.read_view(project, GENERATIONS)
    mark = _read_mark(store, project)
    unread = [g for g in gens if g["n"] > mark["n"]]
    pending = next((r["id"] for r in _requests(store, project).values()
                    if r["kind"] == "regenerate" and r["status"] == "pending"), None)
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
                   "waiting": waiting, "stale_pages": stale_pages},
        "layers": layers,
        "intent_entries": [{"id": str(e.id), "title": e.display_title}
                           for e in graph.entries() if e.id.layer == INTENT],
        "slices": slices,
        "intent": None if intent is None else {**intent, "stale": _stale(graph, manifest, intent)},
        "topics": topics,
        "generation": None if not gens else {"n": gens[-1]["n"], "at": gens[-1]["at"],
                                             "covered": gens[-1]["covered"]},
        "unread": {"generations": len(unread),
                   "changes": sum(len(g["slots"].get("changes") or []) for g in unread)},
        "read_mark": mark,
        "pending": {"regenerate": pending},
    }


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


def post_request(store: ProjectStore, project: str, body: dict,
                 now_fn: Callable[[], float] = time.time) -> dict:
    kind = body.get("kind")
    if kind != "regenerate":
        raise ViewError("'kind' must be 'regenerate' (comments arrive later, as their own route)")
    store.load_manifest(project)  # 404 on an unknown project
    known = _requests(store, project)
    for r in known.values():
        if r["kind"] == kind and r["status"] == "pending":
            return {**r, "replayed": True}
    record = {"id": f"vr-{len(known) + 1}", "kind": kind, "status": "pending", "at": now_fn()}
    store.append_view(project, REQUESTS, record)
    return record


def list_requests(store: ProjectStore, project: str, status: str | None) -> dict:
    rows = list(_requests(store, project).values())
    if status:
        rows = [r for r in rows if r["status"] == status]
    return {"project": project, "requests": rows}


# -- 3. authored slots -----------------------------------------------------------

CAPS = {"headline": 120, "intent_body": 1200, "change": 160, "changes": 1400,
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


def _check_slot(chk: _Check, name: str, value: Any, topic_ids: set[str], first: bool):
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
        if name[len("slice:"):] not in chk.manifest.slices:
            chk.fail(w, f"{name[len('slice:'):]!r} is not a slice")
        chk.fields(w, value, ("responsibility", "rules"), ("data_flow", "info_flow", "gates"))
        chk.fields(f"{w}.responsibility", value["responsibility"], ("body", "cites"))
        chk.paras(f"{w}.responsibility.body", value["responsibility"]["body"],
                  CAPS["responsibility"])
        chk.cites(f"{w}.responsibility.cites", value["responsibility"]["cites"])
        for flow in ("data_flow", "info_flow"):
            if value.get(flow) is not None:
                chk.diagram(f"{w}.{flow}", value[flow])
        if value.get("gates") is not None:
            chk.rules(f"{w}.gates", value["gates"], CAPS["gates"])
        chk.rules(f"{w}.rules", value["rules"], CAPS["rules"])
    elif name == "topics":
        if not isinstance(value, list) or not value:
            chk.fail(w, "must be a non-empty list of topics")
        for i, t in enumerate(value):
            chk.fields(f"{w}[{i}]", t, ("id", "title", "line", "cites"))
            if not isinstance(t["id"], str) or not t["id"].replace("-", "").isalnum():
                chk.fail(f"{w}[{i}].id", "letters, digits and '-' only")
            chk.text(f"{w}[{i}].title", t["title"], CAPS["topic_title"])
            chk.text(f"{w}[{i}].line", t["line"], CAPS["topic_line"])
            chk.cites(f"{w}[{i}].cites", t["cites"])
    elif name.startswith("topic:"):
        if name[len("topic:"):] not in topic_ids:
            chk.fail(w, f"topic {name[len('topic:'):]!r} is not in 'topics'")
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
    else:
        chk.fail(w, "unknown slot; slots are intent, changes, slice_index, slice:<name>, "
                    "topics, topic:<id>")


def submit_generation(store: ProjectStore, project: str, body: dict,
                      now_fn: Callable[[], float] = time.time) -> dict:
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    cited = body.get("in_response_to")
    requests = _requests(store, project)
    if cited not in requests or requests[cited]["status"] != "pending":
        raise ViewError(f"'in_response_to' must name a pending view request, not {cited!r}")
    slots, covered = body.get("slots"), body.get("covered", [])
    if not isinstance(slots, dict) or not slots:
        raise ViewError("'slots' must be a non-empty object of slot name -> value")
    if not isinstance(covered, list) or any(c not in manifest.slices for c in covered):
        raise ViewError("'covered' must be a list of slice names")
    gens = store.read_view(project, GENERATIONS)
    stored_topics = (_latest_slots(store, project).get("topics") or {}).get("value") or []
    topic_ids = {t["id"] for t in (slots.get("topics") or stored_topics)
                 if isinstance(t, dict) and "id" in t}
    chk = _Check(graph, manifest)
    for name in slots:
        _check_slot(chk, name, slots[name], topic_ids, first=not gens)
    n = (gens[-1]["n"] if gens else 0) + 1
    at = now_fn()
    store.append_view(project, GENERATIONS, {"n": n, "at": at, "covered": covered,
                                             "in_response_to": cited, "slots": slots})
    store.append_view(project, REQUESTS, {"id": cited, "status": "resolved", "by": n,
                                          "resolved_at": at})
    return {"project": project, "n": n, "slots": sorted(slots), "resolved": cited}


# -- 4. reading authored slots ------------------------------------------------------


def pages(store: ProjectStore, project: str, as_of: Any = None) -> dict:
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    gens = store.read_view(project, GENERATIONS)
    if as_of in (None, ""):
        n = gens[-1]["n"] if gens else 0
    else:
        try:
            n = int(as_of)
        except (TypeError, ValueError) as exc:
            raise ViewError("'as_of' must be a generation number") from exc
    slots = _latest_slots(store, project, n)
    return {"project": project, "as_of": n,
            "slots": {name: {**s, "stale": _stale(graph, manifest, s["value"])}
                      for name, s in slots.items()}}


def _scope(graph: Graph, manifest: Manifest, cites: list[str]) -> dict:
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
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    marks = store.read_view(project, READS)
    out = []
    for g in reversed(store.read_view(project, GENERATIONS)):
        read_at = next((m["at"] for m in marks if m["n"] >= g["n"]), None)
        out.append({"n": g["n"], "at": g["at"], "covered": g["covered"],
                    "in_response_to": g["in_response_to"], "read_at": read_at,
                    "changes": [{**c, "scope": _scope(graph, manifest, c["cites"])}
                                for c in (g["slots"].get("changes") or [])]})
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
