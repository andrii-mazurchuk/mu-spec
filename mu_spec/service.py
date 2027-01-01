"""The operations the unit actually offers, as plain functions over a store.

Two doors, with deliberately different powers.

**The inbox** is the outside world's only way in. It records requests, never
writes. What a request may reach is decided by its type, so a caller cannot
express "edit the spec" at all.

**Amendments** are the pipeline's own write path, used by the agent doing
propagation. They reach any layer -- but every amendment must cite the inbox
message it serves, so nothing enters the graph that nobody asked for, and
every entry traces out past the graph to the human who wanted it.

Neither door is raw CRUD over entries. That would let a caller assemble a
graph that does not hold together, which is the thing this unit exists to
prevent.

No HTTP in this module. Every function takes a store and returns a plain
dict, so the whole surface is testable without a socket.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import os
import re
import threading
import time
import weakref
from pathlib import Path
from typing import Any, Callable

from mu_spec.gates import (
    BAD_DEPENDENCY,
    BAD_IMPORT,
    DEPENDENCY_CYCLE,
    MISSING_SECTION,
    NAMES_EPOCH,
    ORPHAN,
    SECTIONS_EPOCH,
    STRAND_EPOCH,
    DROPPED_KINDS,
    RETIRED_MENTION,
    STRANDED,
    TWO_SUCCESSORS,
    admission_gates,
    change_state,
    judged_layer,
    untested_ids,
    live_successor,
    remedy,
    retired_mentions,
    two_successors,
)
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import (
    ALL_LAYERS,
    ARCHITECTURE,
    BEHAVIOUR,
    INTENT,
    LAYER_NAMES,
    SPEC,
    TEST,
    Identifier,
    InvalidIdentifier,
    parse,
    sort_key,
)
from mu_spec.inbox import ACCEPTED, PENDING, TYPES, Inbox, InboxError
from mu_spec.issues import LIVE as LIVE_ISSUE, DEFERRED, OPEN, RESOLVED, IssueError, IssueLog
from mu_spec.issues import SEMANTIC as SEMANTIC_KIND
from mu_spec import lifecycle as lc
from mu_spec.lifecycle import Lifecycle
from mu_spec.metrics import change_locality, corrections_by_layer, structural
from mu_spec.planning import audit, plan, spec_diff, word_hunks
from mu_spec.reconcile import route
from mu_spec.slice_gates import (
    BAD_MODULE_IMPORT,
    SPLIT_OWNERSHIP,
    UNDECLARED_PATH,
    entry_slice,
    module_gates,
    no_module,
    slice_gates,
    t_path_gaps,
    undeclared_test_paths,
    unplaced,
)
from mu_spec.slicing import candidates, score
from mu_spec import body as bodies
from mu_spec import emit as emitting
from mu_spec import github
from mu_spec.render import render as render_ticket
from mu_spec import units
from mu_spec.storage import CarveRefused, Manifest, ProjectStore, Slice, scratch_dir
from mu_spec.waves import same_wave_edges, schedule

COMMENTS_FILE = "comments.jsonl"

# What makes a graph unsound. Three of these mean it is wrong NOW; the
# fourth means a correction is half-finished, which withholds work packages
# for a different reason and is not a defect.
#
# Deliberately absent: `unserved` and `untested`, which are the to-do list.
#
# The last three are read from bodies and the module map (M2, M3).
# `module_gates` kinds block the cut through `sound` but are not checked on
# the amendment path -- see its docstring.
#
# `two_successors` is absent too: the amendment that would fork a history is
# refused on its own check in `submit_amendment`, but a fork already in the
# history is reported, never blocking (Andrey, 10-25). Append-only makes it
# unrepairable, so blocking on it froze DARK forever (T-640, T-643).
#
# `split_ownership` is deliberately absent: reported, never refused (Andrey,
# 10-24). DESIGN 4a expects one file written from several slices, and the
# slice audit catches it before ratify. A questionable call -- revisit after
# the audit pilot; promoting it is adding it back here.
_BLOCKING = (
    ORPHAN, BAD_DEPENDENCY, STRANDED, BAD_IMPORT,
    BAD_MODULE_IMPORT, UNDECLARED_PATH, DEPENDENCY_CYCLE, MISSING_SECTION,
)
# Reported in their own list and never counted against `complete`
# (retired 11-14, unlinked 11-15).
COSMETIC = (RETIRED_MENTION,)  # opt-in since MS-41 (check_gates kinds=)
# Stamped on every entry an amendment creates. A ticket adding a rule for new
# amendments bumps this, and the rule applies only to entries at or above the
# epoch that introduced it (CLAUDE.md: every update is backward compatible).
# 2: epochs exist (MS-01). 3: caps (MS-20). 4: required sections (MS-21).
# 5: the Imports name rule (MS-22). 6: depends_on stranding (MS-31).
RULES_EPOCH = STRAND_EPOCH
# review_layer's default page size, under the 100k-character tool results
# that clients refused (11-15).
REVIEW_MAX_CHARS = 60_000


class ServiceError(ValueError):
    """A caller error -- bad layer, unknown entry, a write that would break
    the graph. Carries a message meant to be read by whoever called."""


class StatusError(ServiceError):
    """A caller error that is not a 400: the status and any fields the
    caller needs to act (a used draft names the ids it created)."""

    def __init__(self, message: str, status: int, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.extra = extra


class Drafts:
    """MS-34 (C-Q8, D5): dry-run bodies kept for a later commit by id. One
    per process, in memory under a lock; a restart forgets them. Single
    use: a committed draft answers 409 with what it created, so a timed-out
    commit is never retried blind. The clock is the caller's."""

    TTL = 3600.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}

    def put(self, project: str, body: dict, now: float) -> str:
        import secrets

        with self._lock:
            self._items = {k: v for k, v in self._items.items()
                           if now <= v["expires"] or v["created"] is not None}
            draft = "d-" + secrets.token_hex(4)
            self._items[draft] = {"project": project, "body": dict(body),
                                  "expires": now + self.TTL, "created": None, "busy": False}
            return draft

    def take(self, draft: str, project: str, now: float) -> dict:
        with self._lock:
            item = self._items.get(draft)
            if item is not None and item["project"] == project and item["created"] is not None:
                raise StatusError(
                    f"draft {draft} was already committed -- it created "
                    f"{', '.join(item['created'])}; do not send it again", 409,
                    created=item["created"])
            if item is None or item["project"] != project or now > item["expires"]:
                raise StatusError(f"draft {draft} is unknown or expired -- send the body", 410)
            if item["busy"]:
                raise StatusError(f"draft {draft} is being committed right now", 409)
            item["busy"] = True
            return dict(item["body"])

    def finish(self, draft: str, created: list[str] | None) -> None:
        with self._lock:
            item = self._items.get(draft)
            if item is not None:
                item["busy"] = False
                if created is not None:
                    item["created"] = created


DRAFT_EXTRAS = ("closes_issue", "idempotency_key", "full", "actor")


# -- helpers ----------------------------------------------------------------


def _entry_view(entry: Entry, full: bool) -> dict[str, Any]:
    view = {
        "id": str(entry.id),
        "layer": entry.id.layer_name,
        "title": entry.display_title,
        "derives_from": [str(d) for d in entry.derives_from],
        "depends_on": [str(d) for d in entry.depends_on],
    }
    # Only a test entry carries one, so it is omitted rather than sent empty
    # on every other entry in the graph.
    if entry.purpose:
        view["purpose"] = entry.purpose
    if entry.preserves_interface:
        view["preserves_interface"] = True
    if entry.retired:
        view["retired"] = True
    if full:
        view["body"] = entry.body
    return view


# Computed once per graph object (11-22). store.load_graph hands back the same
# Graph until a project file changes, so the 16 requests of one dashboard
# refresh share one gate run instead of each doing its own. A graph built for
# a prospective amendment is a new object and is computed fresh; entries drop
# out when their graph is collected.
_BY_GRAPH: "weakref.WeakKeyDictionary[Graph, dict]" = weakref.WeakKeyDictionary()


_PER_GRAPH_LOCK = threading.RLock()


def _per_graph(graph: Graph, key, compute):
    # ponytail: one lock for every graph, so two projects' first gate runs
    # queue; fine while the GIL serialises that work anyway.
    with _PER_GRAPH_LOCK:
        slot = _BY_GRAPH.setdefault(graph, {})
        if key not in slot:
            slot[key] = compute()
        return slot[key]


def _gate_report(graph: Graph, manifest: Manifest) -> dict[str, Any]:
    # A shallow copy: callers build new lists rather than edit these.
    return dict(_per_graph(graph, ("gates", manifest.to_json()),
                           lambda: _compute_gate_report(graph, manifest)))


def _change_state(graph: Graph) -> dict:
    """gates.change_state, computed once per graph like the gate report."""
    return _per_graph(graph, "change_state", lambda: change_state(graph))


def _compute_gate_report(graph: Graph, manifest: Manifest) -> dict[str, Any]:
    """Two different questions, reported separately because they have
    different consequences.

    `sound` -- no orphans, no broken horizontal edge, nothing stranded by a
    supersession, no slice-level finding. A graph containing a claim that
    derives from nothing, that needs something retired or nonexistent, or
    that is cut into slices which need each other, is broken now. This
    blocks: amendments are refused and work packages are not issued.

    A *stranded* entry blocks for a different reason and is worth telling
    apart. Nothing about it is malformed -- a parent retired and the
    successor is named in the finding. What it means is that a correction is
    half-finished, and issuing work packages from a spec whose scenarios
    judge a retired contract is exactly what the blast radius exists to
    prevent. Same consequence, different event, and a reader needs to know
    which one they are looking at.

    `complete` -- no findings at all: nothing unserved, nothing untested,
    and none of the blocking kinds either. Knowledge has been carried all
    the way down to spec on every branch and every contract can be caught
    failing. This does NOT block; being incomplete is the ordinary state of
    a project mid-propagation, and it is the report of what is left to do
    rather than a defect.

    The two lists stay apart because they are about different things: an
    entry-level finding names an identifier, a slice-level one names a slice,
    and flattening them would mean one of the two carried a null where the
    other carries the thing you need to go and fix.
    """
    findings = sorted(
        admission_gates(graph, acceptance_on(manifest))
        + module_gates(manifest, graph)
        + no_module(manifest, graph)
        + undeclared_test_paths(manifest, graph)
        + unplaced(manifest, graph),
        key=lambda f: (sort_key(f.id), f.kind),
    )
    slice_findings = slice_gates(manifest, graph)
    # Cosmetic (Andrey, 11-14): stored prose citing a retired id. Ship renders
    # it "X (was Y)", so nothing reads it wrong, and counting it against
    # `complete` made sessions re-issue whole layers to clear it.
    cosmetic = [f for f in findings if f.kind in COSMETIC]
    findings = [f for f in findings if f.kind not in COSMETIC]
    # D6: a stranded finding says whether it can be worked now, top-down.
    stranded = _change_state(graph)["stranded"] if any(
        f.kind == STRANDED for f in findings) else {}

    def row(f):
        out = {"kind": f.kind, "id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
        if f.kind == STRANDED:
            out["ready"] = stranded.get(str(f.id), {}).get("ready", True)
        return out

    return {
        "sound": not any(f.kind in _BLOCKING for f in findings)
        and not slice_findings,
        "complete": not findings,
        "clean": not findings and not slice_findings,
        "findings": [row(f) for f in findings],
        "cosmetic": [
            {"kind": f.kind, "id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)} for f in cosmetic
        ],
        "slice_findings": [
            {"kind": f.kind, "slice": f.slice, "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
            for f in slice_findings
        ],
    }


def _parse_ids(raw: Any, field: str) -> tuple[Identifier, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ServiceError(f"{field} must be a list of identifiers")
    try:
        return tuple(parse(str(x)) for x in raw)
    except InvalidIdentifier as exc:
        raise ServiceError(f"{field}: {exc}") from exc


# -- the single external door: the inbox ------------------------------------


def post_to_inbox(
    inbox: Inbox,
    body: dict,
    now_fn: Callable[[], float],
    events: Lifecycle | None = None,
) -> dict:
    """Record what someone wants. Nothing in the graph changes here."""
    spec = TYPES.get(body.get("type"))
    if spec is not None and not spec.accepts_new:
        raise ServiceError(
            f"{spec.name!r} requests are no longer posted: file it against "
            "the entry it is about with raise_issue(project, target=<entry>, "
            "kind, claim). Nothing to target? type=feature"
        )
    return record_request(inbox, body, now_fn, events)


def record_request(
    inbox: Inbox,
    body: dict,
    now_fn: Callable[[], float],
    events: Lifecycle | None = None,
) -> dict:
    """Store a request of any of the six types, below the door's type check.
    Not routed: the door is post_to_inbox. Tests use it to stand in for the
    retired types that stored corpora still hold."""
    message = inbox.post(body, now_fn)
    spec = TYPES[message.type]
    if events is not None:
        # The only unprocessed human signal in the system. Everything below
        # this point is something an agent derived.
        events.record(
            lc.REQUEST,
            message.project,
            now_fn,
            refs=[message.id],
            type=message.type,
            origin=message.origin,
            title=message.title,
            may_originate_at=list(spec.originates_at),
        )
    return {
        "message_id": message.id,
        "status": message.status,
        "type": message.type,
        "may_originate_at": list(spec.originates_at),
        "next": (
            "an agent will read this from the inbox and decide what changes"
            if spec.originates_at
            else "recorded; this type never changes the graph on its own"
        ),
    }


def list_inbox(inbox: Inbox, query: dict) -> dict:
    messages = inbox.list(
        status=_status_filter(query, "pending"),
        project=query.get("project"),
        kind=query.get("type"),
        target=query.get("target"),
    )
    return {"messages": [m.to_json() for m in messages]}


def get_message(inbox: Inbox, message_id: str) -> dict:
    message = inbox.get(message_id)
    if message is None:
        raise ServiceError(f"unknown message {message_id!r}")
    return message.to_json()


def resolve_message(
    inbox: Inbox,
    message_id: str,
    body: dict,
    now_fn: Callable[[], float] = lambda: 0.0,
    actor: str = "unknown",
) -> dict:
    """Close a request: accepted (and here is what it produced) or rejected
    (and here is why). Leaving it pending is what keeps the queue honest.
    The resolution carries when and by whom, beside the pending line it
    follows."""
    try:
        message = inbox.resolve(
            message_id,
            body.get("status", ACCEPTED),
            body.get("note", ""),
            body.get("produced", []),
            at=now_fn(),
            by=actor,
        )
    except InboxError as exc:
        raise ServiceError(str(exc)) from exc
    return message.to_json()


def create_project(store: ProjectStore, inbox: Inbox, body: dict) -> dict:
    """Create an empty project. Only an `initiate` message authorises this,
    and the intent entries themselves arrive as a normal amendment -- the
    agent has to interview and derive them, not lift them verbatim out of
    whatever the requester happened to type."""
    project = body.get("project")
    if not isinstance(project, str) or not project.strip():
        raise ServiceError("'project' is required")
    message = _require_message(inbox, body, expected_types=("initiate",))
    store.create_project(project)
    inbox.record_produced(message.id, [f"project:{project}"])
    return {
        "project": project,
        "in_response_to": message.id,
        "next": "submit intent entries as an amendment citing the same message",
    }


def fork_project(
    store: ProjectStore,
    inbox: Inbox,
    issues: IssueLog,
    project: str,
    body: dict,
    events: Lifecycle,
    now_fn: Callable[[], float],
) -> dict:
    """Copy a project to a new name, so a run works on a corpus of its own.

    Nothing rolls back afterwards: each fork keeps what its run did, and the
    source stays frozen. Requests and issues are keyed by project, so a fork
    starts with none. That is what makes every run start the same, and
    `left_behind` reports what stayed on the source. The shared logs are
    never copied.
    """
    message = _require_message(inbox, body, expected_types=("initiate",))
    name = body.get("name")
    carve = _carve_of(store.load_manifest(project), body.get("carve"))

    def sound(graph: Graph, manifest: Manifest) -> str | None:
        report = _gate_report(graph, manifest)
        if report["sound"]:
            return None
        blocking = [f"{f['kind']} {f.get('id')}: {f['detail']}" for f in report["findings"]
                    if f["kind"] in _BLOCKING]
        return ("the carve would leave the graph unsound, so nothing was created: "
                + "; ".join(blocking[:20]))

    as_of = _as_of(body.get("as_of"))
    drop = None
    if as_of is not None:
        drop = set()
        for event in events.list(project=project):
            if event.kind in (lc.DERIVATION, lc.REAFFIRM) and event.at > as_of:
                for ref in event.refs:
                    try:
                        drop.add(parse(ref))
                    except InvalidIdentifier:
                        continue

    try:
        dropped = store.fork_project(project, name, carve=carve,
                                     accept=sound if carve else None, drop=drop)
    except CarveRefused as exc:
        return {"refused": True, "project": name, "source": project, "reason": str(exc)}
    # MS-95: the founding request produced the copied intent, so the fork's
    # own initiate may be cited below I -- propagation, not a second origin.
    intent = sorted((str(e.id) for e in store.load_graph(name).entries()
                     if e.id.layer == INTENT), key=lambda i: parse(i).number)
    inbox.record_produced(message.id, [f"project:{name}", *intent])
    entries = len(store.load_all(name))
    events.record(lc.FORKED, name, now_fn, refs=[project],
                  source=project, entries=entries)
    return {
        "project": name,
        "source": project,
        "entries": entries,
        **({"carve": {"slice": carve[0], "through": carve[1], "dropped": dropped["carve"]}}
           if carve else {}),
        **({"as_of": {"at": as_of, "dropped": dropped["as_of"],
                      "sound": _gate_report(store.load_graph(name), store.load_manifest(name))["sound"]}}
           if as_of is not None else {}),
        "in_response_to": message.id,
        "left_behind": {
            "open_issues": len(issues.list(project=project, status=OPEN)),
            "pending_requests": len(inbox.list(status=PENDING, project=project)),
        },
        "next": "a fork has no repo: set one before a Ship, and take a cut of its own",
    }


def _as_of(raw) -> "float | None":
    """MS-93: a moment, as epoch seconds or an ISO-8601 time (UTC if no zone)."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ServiceError("'as_of' is epoch seconds or an ISO-8601 time")
    if isinstance(raw, (int, float)):
        if raw < 0:
            raise ServiceError("'as_of' is epoch seconds or an ISO-8601 time")
        return float(raw)
    if isinstance(raw, str):
        try:
            moment = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ServiceError(f"'as_of' {raw!r} is not an ISO-8601 time") from exc
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=datetime.timezone.utc)
        return moment.timestamp()
    raise ServiceError("'as_of' is epoch seconds or an ISO-8601 time")


# MS-92: the layers a carve may stop at -- the sliced layers above spec.
CARVE_LAYERS = (BEHAVIOUR, ARCHITECTURE)


def _carve_of(manifest: Manifest, raw) -> "tuple[str, str] | None":
    """MS-92: `carve: {slice, through}` -- through is one of CARVE_LAYERS
    (default the deepest)."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("slice") not in manifest.slices:
        raise ServiceError(f"'carve' is {{slice, through}} with slice one of {sorted(manifest.slices)}")
    through = raw.get("through", CARVE_LAYERS[-1])
    if through not in CARVE_LAYERS:
        raise ServiceError(f"'carve.through' is one of {list(CARVE_LAYERS)}: the deepest layer "
                           "kept, for that slice only")
    return raw["slice"], through


def _require_message(inbox: Inbox, body: dict, expected_types=None):
    """Every write cites the request that authorised it. An amendment nobody
    asked for is refused -- this is the mechanical brake on an autonomous
    agent quietly adding scope."""
    message_id = body.get("in_response_to")
    if not message_id:
        raise ServiceError(
            "'in_response_to' is required -- every change must cite the inbox "
            "message that asked for it"
        )
    message = inbox.get(str(message_id))
    if message is None:
        raise ServiceError(f"unknown message {message_id!r}")
    if expected_types and message.type not in expected_types:
        raise ServiceError(
            f"{message.id} is a {message.type!r} message; expected one of "
            f"{expected_types}"
        )
    return message


def _require_live_issue(issues: IssueLog | None, project: str, issue_id: str):
    """An issue cited as authority: it must exist here and not have ended.
    A resolved or rejected issue is a ruling already made; repairing under
    it again is scope nobody asked for."""
    issue = issues.get(issue_id) if issues is not None else None
    if issue is None:
        raise ServiceError(f"unknown issue {issue_id!r}")
    if issue.project != project:
        raise ServiceError(
            f"{issue_id} belongs to project {issue.project!r}, not {project!r}"
        )
    if issue.status not in LIVE_ISSUE:
        raise ServiceError(
            f"{issue_id} is {issue.status}, so it no longer authorises a "
            "change -- cite a live issue or an inbox message"
        )
    try:
        parse(issue.target)
    except InvalidIdentifier as exc:
        raise ServiceError(
            f"{issue_id} targets {issue.target!r}, which is not an "
            "identifier, so there is no layer to originate at"
        ) from exc
    return issue


# -- the propagation write path ---------------------------------------------


PLACEHOLDER = "#"


def _substitute(
    values: object, field: str, position: int, allocated: list[Identifier]
) -> list[str]:
    """Resolve `#N` references to entries being created in this same batch.

    Identifiers are allocated at commit time, so before this a session
    writing a block of entries could not name the ones it was creating. It
    had two options and both were wrong. Guessing looks like it works and
    occasionally does: a guess naming an identifier that does not exist is
    caught as a broken edge, but a guess landing on a real identifier
    belonging to a *different* entry is structurally perfect and false, and
    no gate can tell the difference. Omitting the edges instead pushes the
    ordering into prose, which is the "two statements, one unenforced"
    pattern refused everywhere else in this design.

    So the batch gets to refer to itself by position, and guessing is never
    necessary. Only the horizontal edges may use it -- `derives_from` points
    one layer up and an amendment writes one layer, so a sibling is never a
    legal parent there.
    """
    out: list[str] = []
    for value in values or []:
        text = str(value)
        if not text.startswith(PLACEHOLDER):
            out.append(text)
            continue
        if field == "derives_from":
            raise ServiceError(
                f"{text} in 'derives_from': a vertical edge points exactly "
                "one layer up, and every entry in one amendment sits at the "
                "same layer, so an entry in this batch is never a legal "
                "parent. Cite an identifier that already exists"
            )
        try:
            index = int(text[1:])
        except ValueError:
            raise ServiceError(
                f"{text!r} is not a position in this amendment -- a "
                "placeholder is '#' followed by a zero-based index into "
                "'entries'"
            ) from None
        if not 0 <= index < len(allocated):
            raise ServiceError(
                f"{text} names position {index}, but this amendment has "
                f"{len(allocated)} entries (0..{len(allocated) - 1})"
            )
        if index == position:
            raise ServiceError(
                f"{text} makes an entry depend on itself, which is a cycle "
                "of one"
            )
        out.append(str(allocated[index]))
    return out


class IdempotencyConflict(ServiceError):
    """An idempotency key already answered a different body. A 409: the key
    is the caller's claim that this is the same write, and it is not."""


def _idempotent(store: ProjectStore, project: str, kind: str, body: dict,
                run: Callable[[], dict], keep: Callable[[dict], bool]) -> dict:
    """Run a write once per `idempotency_key` (M18). A repeat of the key with
    the same body answers what the first call answered and writes nothing;
    with a different body it is refused. Only a result that wrote (`keep`) is
    remembered, so a refused call leaves its key free for the retry.

    Who sent it (`actor`) is not part of the body: a retry from a restarted
    session is the same write.

    ponytail: the result is remembered after the write, not in its journal --
    a death between the two lets one retry repeat the write. Journal the key
    with `append` if that window ever matters.
    """
    key = body.get("idempotency_key")
    if key is None:
        return run()
    if not isinstance(key, str) or not key.strip():
        raise ServiceError("'idempotency_key' must be a non-empty string")
    # `full` shapes the reply, not the write.
    content = {k: v for k, v in body.items() if k not in ("idempotency_key", "actor", "full")}
    digest = hashlib.sha256(json.dumps({"kind": kind, "body": content},
                                       sort_keys=True, default=str).encode()).hexdigest()
    with store.lock:
        seen = store.recall(project, key)
        if seen is not None:
            if seen.get("digest") != digest:
                raise IdempotencyConflict(
                    f"idempotency_key {key!r} was already used in {project!r} for a "
                    f"different {seen.get('kind', kind)} -- a key names one write. "
                    "Send a new key for a new write"
                )
            return {**seen["result"], "replayed": True}
        result = run()
        if keep(result):
            store.remember(project, key, {"kind": kind, "digest": digest, "result": result})
        return result


ENTRY_FIELDS = frozenset({
    "layer", "title", "body", "purpose", "derives_from", "depends_on",
    "supersedes", "preserves_interface", "edits",
    # PU 7d744849 (12-28): retire one test entry with no successor.
    "retire",
    # Still read, so that a caller using it hears why it is refused.
    "emits_into",
})


def submit_amendment(
    store: ProjectStore,
    inbox: Inbox,
    project: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
    issues: IssueLog | None = None,
    actor: str = "unknown",
    drafts: Drafts | None = None,
) -> dict:
    if body.get("draft") is not None:
        return _commit_draft(store, inbox, project, body, events, now_fn, issues, actor, drafts)
    if body.get("dry_run") is True:
        result = preview_amendment(store, inbox, project, body, issues, now_fn)
        # MS-34: an admitted preview can be committed by id, re-gated then.
        if drafts is not None and result.get("admitted"):
            result["draft"] = drafts.put(
                project, {k: v for k, v in body.items() if k != "dry_run"}, now_fn())
        return result
    # Read, decide and write under the store lock, so a cut taken meanwhile
    # sees the graph before this amendment or after it -- never the entries
    # landed and the modules still on the retired ids (M14).
    with store.lock:
        return _idempotent(
            store, project, "amendment", body,
            lambda: _submit_amendment(store, inbox, project, body, events, now_fn, issues, actor),
            keep=lambda r: bool(r.get("admitted")),
        )


def reaffirm(
    store: ProjectStore,
    inbox: Inbox,
    project: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
    issues: IssueLog | None = None,
    actor: str = "unknown",
) -> dict:
    """MS-38 (C-Q5, D4): write each stranded entry again -- same body,
    title, purpose, slice and epoch -- with every retired parent or
    dependency moved to its live head (`onto` picks one when an id has two
    successors). The body is identical, so the replacement preserves and
    the cascade stops there. One transaction through the amendment path:
    normal gates, caps skipped, nothing cited."""
    ids = body.get("entries")
    if not isinstance(ids, list) or not ids:
        raise ServiceError("'entries' must be a non-empty list of stranded entry ids")
    onto = body.get("onto")
    graph = store.load_graph(project)
    manifest = store.load_manifest(project)
    stranded = _change_state(graph)["stranded"]
    contested = graph.contested()
    olds = []
    for raw in ids:
        ident = _parse_ids([raw], "entries")[0]
        if str(ident) not in stranded:
            raise ServiceError(f"{ident} is not stranded -- nothing to reaffirm; it is live and sound")
        olds.append(graph.get(ident))

    def head(x: Identifier) -> str:
        if graph.superseded_by(x) is None:
            return str(x)
        twins = contested.get(x)
        if twins and len(twins) > 1:
            if onto and onto in {str(t) for t in twins}:
                return str(onto)
            raise ServiceError(
                f"{x} has two successors ({', '.join(map(str, twins))}) -- pass 'onto' naming one")
        return str(live_successor(graph, x))

    items = [{"layer": o.id.layer, "title": o.display_title, "body": o.body, "purpose": o.purpose,
              "derives_from": [head(p) for p in o.derives_from],
              "depends_on": [head(d) for d in o.depends_on],
              "supersedes": str(o.id)} for o in olds]
    owners = {manifest.slice_of(o.id) for o in olds if o.id.layer != TEST}
    request = {"entries": items, **({"slice": owners.pop()} if len(owners) == 1 and None not in owners else {})}
    for key in ("idempotency_key", "actor"):
        if key in body:
            request[key] = body[key]
    with store.lock:
        result = _idempotent(
            store, project, "reaffirm", request,
            lambda: _submit_amendment(store, inbox, project, request, events, now_fn, issues,
                                      actor, reaffirm_rules=[o.rules for o in olds]),
            keep=lambda r: bool(r.get("admitted")))
    if result.get("admitted") and events is not None:
        events.record(lc.REAFFIRM, project, now_fn, refs=result["created"],
                      reaffirmed=[str(o.id) for o in olds], actor=actor)
    return result


def _check_cascade(parent: Identifier, staged: list[Entry], existing: list[Entry]) -> None:
    """MS-37 (D3, item 7): citing an entry is accepted only for its cascade.
    The id must be retired; each staged entry either supersedes a direct
    dependent of it (derives_from or depends_on) or, new, derives from or
    depends on its live successor."""
    by_id = {e.id: e for e in existing}
    if parent not in by_id:
        raise ServiceError(f"in_response_to: {parent} does not exist")
    successor = {e.supersedes: e.id for e in existing if e.supersedes is not None}
    if parent not in successor:
        raise ServiceError(
            f"in_response_to: {parent} is live -- an entry is cited only as the "
            "retired parent of a cascade; cite the request or issue instead")
    head, seen = parent, {parent}
    while head in successor and successor[head] not in seen:
        head = successor[head]
        seen.add(head)
    for entry in staged:
        if entry.supersedes is not None:
            old = by_id.get(entry.supersedes)
            if old is None or parent not in (*old.derives_from, *old.depends_on):
                raise ServiceError(
                    f"in_response_to {parent}: {entry.supersedes} is not a direct "
                    f"dependent of {parent}, so its restatement is not this cascade")
        elif head not in (*entry.derives_from, *entry.depends_on):
            raise ServiceError(
                f"in_response_to {parent}: a new entry in its cascade builds on "
                f"its live successor {head}")


def _expand_patch(position: int, item: dict, existing: list[Entry]) -> dict:
    """MS-33 (C-Q7, D5): `{supersedes, edits: [{old, new}]}` -> a full entry.
    Each `old` must occur exactly once in the body as it stands after the
    edits before it. Layer and omitted edges come from the old entry, a
    retired parent or dependency re-pointed to its live head (item 7)."""
    where = f"entries[{position}]"
    if not item.get("supersedes"):
        raise ServiceError(f"{where}: a patch ('edits') needs 'supersedes' -- the entry it edits")
    if "body" in item:
        raise ServiceError(f"{where}: a patch carries 'edits' or a 'body', not both")
    old = next((e for e in existing if str(e.id) == str(item["supersedes"])), None)
    if old is None:
        raise ServiceError(f"{where}: {item['supersedes']} does not exist")
    edits = item["edits"]
    if not isinstance(edits, list) or not edits:
        raise ServiceError(f"{where}: 'edits' must be a non-empty list of {{old, new}}")
    text = old.body
    for i, edit in enumerate(edits):
        if not (isinstance(edit, dict) and isinstance(edit.get("old"), str)
                and edit["old"] and isinstance(edit.get("new"), str)):
            raise ServiceError(f"{where}.edits[{i}]: needs a non-empty 'old' and a 'new' string")
        n = text.count(edit["old"])
        if n != 1:
            raise ServiceError(
                f"{where}.edits[{i}]: 'old' matches {n} times in {old.id}'s body -- "
                "it must match exactly once; quote more of the surrounding text")
        text = text.replace(edit["old"], edit["new"], 1)
    successor = {e.supersedes: e.id for e in existing if e.supersedes is not None}

    def head(ident: Identifier) -> str:
        seen = {ident}
        while ident in successor and successor[ident] not in seen:
            ident = successor[ident]
            seen.add(ident)
        return str(ident)

    out = {k: v for k, v in item.items() if k != "edits"}
    out["body"] = text
    out.setdefault("layer", old.id.layer)
    out.setdefault("derives_from", [head(p) for p in old.derives_from])
    out.setdefault("depends_on", [head(d) for d in old.depends_on])
    if old.purpose:
        out.setdefault("purpose", old.purpose)
    return out


def _preserves(by_id: dict, entry: Entry) -> bool:
    old = by_id.get(entry.supersedes) if entry.supersedes is not None else None
    if old is None:
        return False
    if entry.body == old.body:
        return True
    if entry.id.layer not in (SPEC, TEST):
        return False
    iface = bodies.interface_text(entry.body, entry.id.layer)
    return bool(iface) and iface == bodies.interface_text(old.body, old.id.layer)


def _amendment_hints(store: ProjectStore, issues: Any, project: str,
                     staged: list[Entry], after: Graph) -> list[dict]:
    """MS-23: body hints for each new entry, then the read-size hint
    (grilling Q11): the default author read of every entry the amendment
    touches -- the new entries, their parents, their dependencies -- and
    any that would come back `reduced`. A fresh corpus must have none."""
    out = []
    for entry in staged:
        parents = [after.get(p).body for p in entry.derives_from if after.get(p) is not None]
        for kind, detail in bodies.hints(entry.body, entry.id.layer, parents):
            out.append({"id": str(entry.id), "kind": kind, "detail": detail})
    touched: list[Identifier] = []
    for entry in staged:
        for ident in (entry.id, *entry.derives_from, *entry.depends_on):
            if ident not in touched and ident in after:
                touched.append(ident)
    log = issues if isinstance(issues, IssueLog) else None
    for ident in touched:
        try:
            reduced = get_context(store, log, project, {"ids": str(ident)}).get("reduced")
        except ServiceError:
            continue
        if reduced:
            parts = ", ".join(f"{k} {v['asked']}->{v['given']} ({v['count']})" for k, v in reduced.items())
            out.append({"id": str(ident), "kind": "read_size",
                        "detail": f"its default read would be reduced: {parts} -- split the entry "
                                  "(one contract per S) or narrow what it pulls in"})
    return out


def _commit_draft(store, inbox, project, body, events, now_fn, issues, actor, drafts) -> dict:
    """Commit a dry run by its draft id: every gate re-runs against the
    graph as it is now and ids are re-allocated. A refused commit leaves
    the draft usable; an admitted one spends it."""
    extra = sorted(set(body) - {"draft", *DRAFT_EXTRAS})
    if extra:
        raise ServiceError(
            f"a commit by draft takes only 'draft' and {list(DRAFT_EXTRAS)}; got {extra}. "
            "To change the entries, send the body")
    draft = str(body["draft"])
    if drafts is None:
        raise StatusError(f"draft {draft} is unknown or expired -- send the body", 410)
    stored = drafts.take(draft, project, now_fn())
    merged = {**stored, **{k: body[k] for k in DRAFT_EXTRAS if k in body}}
    try:
        result = submit_amendment(store, inbox, project, merged, events, now_fn, issues, actor)
    except Exception:
        drafts.finish(draft, None)
        raise
    drafts.finish(draft, result.get("created") if result.get("admitted") else None)
    return result


class _ReadOnly:
    """An inbox or issue log a dry run may read and never write: the one
    write the amendment path makes to either is `record_produced`."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def get(self, ident: str):
        return self._inner.get(ident) if self._inner is not None else None

    def record_produced(self, *_args) -> None:
        pass

    def list(self, *args, **kwargs):
        return self._inner.list(*args, **kwargs) if self._inner is not None else []


def preview_amendment(
    store: ProjectStore,
    inbox: Inbox,
    project: str,
    body: dict,
    issues: IssueLog | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict:
    """What `submit_amendment` WOULD answer, with nothing written (M11).

    Not a second implementation: the real path runs, unchanged, against a
    scratch copy of the project, so the preview cannot drift from the commit
    -- same gates, same refusals, same identifiers it would allocate. The
    inbox and issue log are read through and never written, and no lifecycle
    event is recorded. A refusal the commit would raise as a 400 comes back
    here as `admitted: false` with its `reason`.

    One thing only a preview adds, `would_ship`: the shipped units whose
    contract fingerprint the amendment moves, so the next Ship would edit
    their open issue or, closed `completed`, open a follow-up. Null when the
    graph would be unsound, because no unit is issued from one until the
    stranded entries are re-derived.
    """
    body = {k: v for k, v in body.items() if k not in ("dry_run", "idempotency_key")}
    with scratch_dir() as tmp:
        scratch = store.scratch(project, Path(tmp) / "after")
        shipped = _shipped(scratch, project)
        # The world before is the live store itself, not a second copy: its
        # parses are memoised across calls, so an author's run of dry runs
        # pays for "before" once (MS-97; a copy at a fresh path missed every
        # time, ~1.6 s of a 4.5 s dry run on project mu-spec).
        # ponytail: a write landing mid-preview shifts "before" by that write;
        # would_ship is advisory, so take a snapshot lock if it ever matters.
        pristine = store if shipped[0] else None
        try:
            result = _submit_amendment(scratch, _ReadOnly(inbox), project, body,
                                       None, now_fn, _ReadOnly(issues))
        except ServiceError as exc:
            return {"dry_run": True, "admitted": False, "reason": str(exc)}
        if result["admitted"]:
            before = after = {}
            if shipped[0]:
                was, now = _contract_inputs(pristine, project), _contract_inputs(scratch, project)
                if was is None or now is None:
                    before = after = None
                elif (keys := _movable(was, now)) != set():
                    before = _contracts(pristine, project, shipped, keys=keys, gated=True)
                    after = _contracts(scratch, project, shipped, keys=keys, gated=True)
            live, done = shipped
            result["would_ship"] = None if after is None or before is None else [
                {"key": key, "number": live[key].get("number"),
                 "ship": "follow_up" if key in done else "edit"}
                for key in sorted(before)
                # ponytail: compared by key; a pre-lineage project renames a
                # superseded unit, and that unit is missed here.
                if key in after and after[key] != before[key]
            ]
    return {"dry_run": True, **result}


def _shipped(store: ProjectStore, project: str) -> tuple[dict, frozenset]:
    """The units with an issue on the tracker, and those closed `completed`,
    read from the emission record."""
    try:
        live, _ = emitting.standing(store.emissions_path(project),
                                    store.load_manifest(project).repo or "")
    except emitting.EmissionError:
        return {}, frozenset()
    return live, emitting.completed(live)


def _contract_inputs(store: ProjectStore, project: str) -> dict[str, tuple] | None:
    """Per unit key, everything its contract fingerprint is a function of
    (`emit.contract_of` over the `## Contract` section and the write set):
    its entries as they stand, its modules, and where each id their text
    cites resolves through a supersession -- the renderer rewrites a retired
    citation `S-317 (was S-128)`. None when the graph is unsound.

    Cheap where rendering is not: no payload, no ticket. A unit whose inputs
    are equal on both sides of an amendment renders the same fingerprint."""
    graph = store.load_graph(project)
    manifest = store.load_manifest(project)
    if not _gate_report(graph, manifest)["sound"]:
        return None
    retired = _retired_map(graph)
    out: dict[str, tuple] = {}
    for unit in _project(store, project, manifest, graph, _lineage(store, project)).units:
        members = tuple(graph.get(i) for i in unit.entries)
        text = " ".join(f"{e.title} {e.purpose} {e.body}" for e in members if e is not None)
        cited = {m.group(0) for m in bodies.ID_RE.finditer(text) if not bodies.quoted(m)}
        out[unit.key] = (unit.entries, unit.modules, members,
                         tuple(sorted((c, retired.get(_canonical(c))) for c in cited)))
    return out


def _canonical(cited: str) -> str:
    try:
        return str(parse(cited))
    except InvalidIdentifier:
        return cited


def _movable(before: dict[str, tuple], after: dict[str, tuple]) -> set[str]:
    """The unit keys an amendment can move: present on both sides (a key on
    one side only is withdrawn or new, never edited) with inputs that differ."""
    return {key for key in before.keys() & after.keys() if before[key] != after[key]}


def _contracts(store: ProjectStore, project: str, shipped, keys=None,
               gated: bool = False) -> dict[str, str] | None:
    """Each shipped unit's contract fingerprint as Ship would render it now,
    or None when no unit can be issued at all. `keys` limits which units
    render; None renders every shipped one. `gated` as `_work_units`."""
    live, done = shipped
    fetch = _work_units(store, project, gated)
    graph = store.load_graph(project)
    retired = _retired_map(graph)
    repo = store.load_manifest(project).repo
    out: dict[str, str] = {}
    for key in live if keys is None else [k for k in live if k in keys]:
        try:
            payload = fetch(key)
        except ServiceError:
            continue  # gone from the projection: Ship withdraws it, not edits
        if not payload.get("issued"):
            return None
        if payload.get("parts"):
            continue  # split since it shipped (MS-67): Ship withdraws it, not edits
        try:
            ticket = render_ticket(payload, repo=repo, existing=done, retired=retired)
        except (ValueError, KeyError):
            continue
        out[key] = emitting.contract_of(ticket.body)
    return out


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
# Words every interface repeats; a change "removing" one names nothing.
_COMMON = frozenset(
    "def class return None True False self cls str int float bool dict list tuple set "
    "bytes Optional Any type async await import from const let var function export "
    "interface number string boolean void null undefined raise Errors Imports".split())


def tests_naming_changed(existing, successors, still_live, already) -> list[str]:
    """Live tests outside `already` whose body names a superseded spec's
    retired id, or a name its interface declared and its successor's no
    longer does (V3, 12-27: the stale-consumer cases no edge reaches).
    Reported only: a name match is a heuristic, so it never refuses."""
    by_id = {e.id: e for e in existing}
    names: set[str] = set()
    for old_id, new in successors.items():
        old = by_id.get(old_id)
        if old is None or old_id.layer != SPEC or new.preserves_interface:
            continue
        before = set(_NAME.findall(bodies.interface_text(old.body, SPEC)))
        after = set(_NAME.findall(bodies.interface_text(new.body, SPEC)))
        names |= {n for n in before - after if n not in _COMMON}
        names.add(str(old_id))
    if not names:
        return []
    pattern = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, sorted(names))) + r")(?![\w-])")
    return sorted(
        {str(e.id) for e in still_live
         if e.id.layer == TEST and str(e.id) not in already and pattern.search(e.body or "")},
        key=lambda i: sort_key(parse(i)))


def acceptance_on(manifest: Manifest) -> bool:
    """The project's B+C switch (PU e4755074): tests judge behaviour."""
    return bool((manifest.test_rules or {}).get("acceptance"))


def _parent_layers(item: dict, items: list) -> set[str]:
    """The layers an incoming entry's derives_from names, `#N` (zero-based,
    this batch) included; anything unparseable is left to the gates."""
    out = set()
    for ref in item.get("derives_from") or ():
        ref = str(ref)
        try:
            if ref.startswith("#"):
                out.add(str(items[int(ref[1:])].get("layer")))
            else:
                out.add(parse(ref).layer)
        except (ValueError, IndexError, InvalidIdentifier, AttributeError):
            pass
    return out


def _acceptance_refusals(layer: str, item: dict, items: list, acceptance: bool,
                         patched: Entry | None) -> list[str]:
    """B+C write rules (Andrey 12-27, PU e4755074), new amendments only:
    a test on a behaviour needs the switch; under it no new test derives from
    a spec entry, and a new or rewritten spec entry carries numbered Tests --
    an edits-only patch included (12-28: the patch exemption let 19 rewritten
    S in the mu-spec corpus keep inline Tests, so the build had no items to
    test while their old tests were retired). A patch adds the numbering as
    one more edit; it is prose, so the interface is preserved."""
    out = []
    parents = _parent_layers(item, items)
    if layer == TEST and BEHAVIOUR in parents and not acceptance:
        out.append("a test derives from a behaviour entry only when this project's test rules "
                   "turn `acceptance` on (get_test_rules); derive it from the spec entry it judges")
    # Andrey 12-30 (PU 347cc937): an old S-grain test is no longer patched
    # either. The 12-28 exemption (cut 59, T-847) let them live on under new
    # ids. It is folded into its S's numbered Tests and retired; as written it
    # still loads and serves (the back-compat rule).
    if layer == TEST and SPEC in parents and acceptance and patched is not None:
        out.append(f"this project's test rules turn `acceptance` on: an old test on a spec entry "
                   f"is not patched -- fold its obligation into that S's numbered `{bodies.TESTS}` "
                   "(a patch of the S) and retire the test (`retire: true`, `supersedes` it)")
    elif layer == TEST and SPEC in parents and acceptance:
        out.append(f"this project's test rules turn `acceptance` on: an S's tests are its "
                   f"numbered `{bodies.TESTS}` clause, built at build time; a test entry derives "
                   "from the behaviour whose promise it checks on the public surface")
    if layer == SPEC and acceptance and not bodies.has_tests_clause(str(item.get("body") or "")):
        out.append(f"this project's test rules turn `acceptance` on: a spec entry carries "
                   f"`{bodies.TESTS}` on its own line with numbered items (`1.`, `2.`), one per "
                   "obligation -- a patch too: add the numbering as one more edit")
    return out


def _test_only_spec(entry) -> bool:
    """A spec entry that is only tests: `Interface: none` and no code fence --
    the 'checks' S the 12-31 migration repairs wrote (PU 5820b245)."""
    body = entry.body or ""
    return "```" not in body and any(l.strip() == "Interface: none" for l in body.splitlines())


def _retirement(position: int, item: dict, existing, acceptance: bool, manifest=None) -> dict:
    """A tombstone that supersedes a live entry and is never live itself, so
    the entry leaves the graph with no successor (PU 7d744849, 12-28).
    Acceptance projects only. A test entry: the exit a stranded S-grain test
    needs. A test-only spec entry (Andrey 01-01, PU 5820b245): the exit a
    'checks' S needs once its cases are folded into their owning S -- only
    when nothing derives from it, depends on it or implements it."""
    where = f"entries[{position}]"
    if item.get("retire") is not True:
        raise ServiceError(f"{where}: 'retire' is true or absent")
    if not acceptance:
        raise ServiceError(f"{where}: retiring a test is for projects whose test rules turn "
                           "`acceptance` on; elsewhere restate or reaffirm it")
    if item.get("layer") not in (TEST, SPEC):
        raise ServiceError(f"{where}: only a test entry or a test-only spec entry can be "
                           "retired; anything else is superseded by a successor")
    if item.get("derives_from") or item.get("depends_on") or "edits" in item:
        raise ServiceError(f"{where}: a retirement names only what it `supersedes` and why "
                           "(`body`); it has no edges and no edits")
    target = str(item.get("supersedes") or "")
    old = next((e for e in existing if str(e.id) == target), None)
    if old is None or old.id.layer != item.get("layer"):
        raise ServiceError(f"{where}: 'supersedes' must name the {item.get('layer')} entry to retire")
    if old.id.layer == SPEC:
        if not _test_only_spec(old):
            raise ServiceError(f"{where}: {target} is not test-only (`Interface: none`, no code "
                               "fence): a spec entry with code is superseded by a successor, "
                               "never retired")
        graph = Graph(existing)
        leaning = sorted({str(i) for i in graph.children(old.id) + graph.dependents(old.id)})
        if leaning:
            raise ServiceError(f"{where}: {target} still has {', '.join(leaning)} deriving from or "
                               "depending on it; re-point those first")
        files = sorted(p for p, ids in (manifest.modules if manifest else {}).items() if old.id in ids)
        if files:
            raise ServiceError(f"{where}: {target} is implemented by {', '.join(files)}; move its "
                               "cases first and drop it from that module")
    return {**item, "derives_from": [], "depends_on": [],
            "title": item.get("title") or f"Retired: {old.display_title}"[:120],
            "body": item.get("body") or "Retired: the project's acceptance tests and the "
                                        "build-generated tests of its spec entries replace it."}


def tests_of_dependents(graph: Graph, changed) -> list[str]:
    """Tests judging an entry that depends, at any distance, on one of
    `changed`. Not the changed entries' own tests (`restate_or_keep`): the
    tests of their consumers, whose fixtures may assert what the change
    removes -- DARK's S-325 broke T-571 and T-554 that way, two hops out."""
    changed = list(changed)
    return sorted(
        {str(c) for d in graph.consumers(changed) for c in graph.children(d)
         if c.layer == TEST},
        key=lambda i: sort_key(parse(i)),
    )


def _submit_amendment(
    store: ProjectStore,
    inbox: Inbox,
    project: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
    issues: IssueLog | None = None,
    actor: str = "unknown",
    reaffirm_rules: list[int] | None = None,
) -> dict:
    """Record a batch of derived entries -- the result of an agent
    propagating a change downward.

    Validated as one transaction against the admission gates, and this is
    where "admission" is meant literally. The rule is asymmetric on purpose:

    - **Orphans block.** An entry that traces to nothing above, or points at
      something that doesn't exist or runs the wrong way, is never legitimate
      at any moment. Admitting one puts a lie in the graph.
    - **Unserved does not block.** An intent entry with no behaviour under it
      yet is the normal state halfway through propagation. It is reported as
      outstanding work, not treated as corruption.

    Blocking on both would make every legitimate propagation illegal; blocking
    on neither would make the gate decorative.

    Two further constraints, both about authority rather than structure. The
    amendment must cite the inbox message it serves, so nothing enters the
    graph that nobody asked for. And the FIRST entry created in response to a
    message must sit within that message type's permitted origination depth:
    a `correction` may start at intent or behaviour, never at spec. Once that
    origin exists, propagating downward from it is unrestricted -- the
    restriction is on where a change may *enter*, not how far it may travel.

    The citation may instead be an issue (`iss-NNNN`, open or escalated, in
    this project). An issue names its target, so the origination depth is
    mechanical: the fix enters at the target's own layer (DESIGN §8 -- fix
    at the layer where the error lives) and may then propagate downward.
    Reaching *above* the target is never a repair of it, and is refused with
    a pointer to escalate the issue instead.
    """
    cited = str(body.get("in_response_to") or "")
    issue = None
    message = None
    # MS-37 (D3): a cascade cites the retired parent itself; checked once
    # the staged entries are known.
    cascade = parse(cited) if _is_identifier(cited) else None
    if reaffirm_rules is not None:  # MS-38: cites nothing (D3)
        cascade = None
    elif cited.startswith("iss-"):
        issue = _require_live_issue(issues, project, cited)
    elif cascade is None:
        message = _require_message(inbox, body)
    if reaffirm_rules is not None:
        cite_id, request_type = "reaffirm", "reaffirm"
    else:
        cite_id = str(cascade) if cascade is not None else (issue.id if issue else message.id)
        request_type = "cascade" if cascade is not None else ("issue" if issue else message.type)
    raw_closes = body.get("closes_issue")
    closes = raw_closes is True
    if closes and not issue:
        raise ServiceError(
            "'closes_issue' closes the issue this amendment cites; it cites "
            f"{cite_id}, which is not an issue")
    # MS-36 (D12): or a list -- each the cited issue, or an open issue whose
    # target this amendment supersedes. Checked before anything is written.
    listed = [str(x) for x in raw_closes] if isinstance(raw_closes, list) else None
    if raw_closes not in (None, False, True) and listed is None:
        raise ServiceError("'closes_issue' is true or a list of issue ids")
    items = body.get("entries")
    if not isinstance(items, list) or not items:
        raise ServiceError("'entries' must be a non-empty list")
    items = list(items)  # filled in below (MS-32); the request stays as sent
    slice_name = body.get("slice")

    existing = store.load_all(project)
    manifest = store.load_manifest(project)

    # A slice is expensive to get wrong and impossible to undo -- slices
    # split and never merge -- so it comes into existence exactly two ways: a
    # human ratifies a slicing proposal, or an existing slice is split. Not
    # by a session naming one. This used to be a `setdefault`, which meant a
    # typo created a slice and the first sign of it was the wave order, and
    # meant a session could re-cut the project on its own judgement with
    # nothing in the way.
    if slice_name and slice_name not in manifest.slices:
        known = sorted(manifest.slices)
        raise ServiceError(
            f"unknown slice {slice_name!r}. A slice comes from ratifying a "
            "slicing proposal or from splitting an existing slice, never "
            "from an amendment naming one. Known slices: "
            + (", ".join(known) if known else "none -- slicing is not ratified yet")
        )
    report_before = _gate_report(Graph(existing), manifest)
    before = {(f["kind"], f["id"]) for f in report_before["findings"]}
    before_slices = {
        (f["kind"], f["slice"]) for f in report_before["slice_findings"]
    }

    # Allocate against a copy of the high-water marks first, so a rejected
    # amendment does not burn identifiers.
    marks = dict(manifest.allocation)
    # Allocated in a first pass so the second can resolve `#N` references
    # between entries of this same batch. Order is the order they arrived in,
    # and the counter only ever moves up, so a position maps to exactly one
    # identifier and it is the one the entry will be committed under.
    allocated: list[Identifier] = []
    soft_caps: list[list[dict]] = []
    kept_rules: list[int | None] = []
    # Andrey 12-27 (PU e1cef87b): a person's per-project switch; new T only.
    harness_required = bool((store.load_manifest(project).test_rules or {}).get("harness"))
    acceptance = acceptance_on(store.load_manifest(project))
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            raise ServiceError(f"entries[{position}] must be an object")
        # Refused rather than dropped: a per-entry `slice` was ignored, and
        # the entries landed unassigned with nothing said.
        unknown = sorted(set(item) - ENTRY_FIELDS)
        if unknown:
            raise ServiceError(
                f"entries[{position}]: unknown field(s) {unknown}. An entry "
                f"takes {sorted(ENTRY_FIELDS - {'emits_into'})}"
                + ("; a slice is named once, on the amendment, as 'slice'"
                   if "slice" in unknown else "")
            )
        # MS-96 (Andrey 12-22): an edits-only patch of an entry stored under
        # an older epoch keeps that epoch and is held to its own old size, not
        # to the caps -- so a pre-caps entry can still take a small fix.
        grandfather = None
        patched = None  # PU e4755074: an edits-only patch keeps an old S's Tests shape
        if "edits" in item:
            prior = next((e for e in existing if str(e.id) == str(item.get("supersedes"))), None)
            patched = prior
            if prior is not None and prior.rules < RULES_EPOCH:
                grandfather = prior
            item = _expand_patch(position, item, existing)
            items[position] = item
        kept_rules.append(grandfather.rules if grandfather is not None else None)
        layer = item.get("layer")
        if layer not in ALL_LAYERS:
            raise ServiceError(f"entry layer must be one of {ALL_LAYERS}")
        if item.get("retire") is not None:
            item = _retirement(position, item, existing, acceptance, manifest)
            items[position] = item
        if not item.get("title") and item.get("supersedes"):
            # MS-32 (C-Q9): a replacement with no title keeps the old one.
            old = next((e for e in existing if str(e.id) == str(item["supersedes"])), None)
            if old is not None and old.display_title:
                item = {**item, "title": old.display_title}
                items[position] = item
        if not item.get("title"):
            raise ServiceError("each entry needs a 'title'")
        # MS-20: caps apply to new amendments only; stored entries are never
        # checked (grandfathered, E-Q13).
        refusals, soft = bodies.cap_check(
            layer, str(item["title"]), str(item.get("body") or ""), str(item.get("purpose") or ""))
        if reaffirm_rules is not None:  # MS-38: a copy keeps its epoch; caps do not apply
            refusals, soft = [], []
        elif grandfather is not None:
            # Over its hard cap is fine as long as the field did not grow.
            refusals = [
                f"{field} would grow from {was} to {now} chars; a patch of "
                f"{grandfather.id}, written before today's caps, may not grow past its "
                "old size -- shrink it, or restate it within the caps"
                for field, was, now, hard in (
                    ("title", max(len(grandfather.title or ""), len(grandfather.display_title or "")),
                     len(str(item["title"])), bodies.TITLE_CAPS[1]),
                    ("body", len(grandfather.body or ""), len(str(item.get("body") or "")),
                     bodies.CAPS[layer][1]),
                    ("purpose", len(grandfather.purpose or ""), len(str(item.get("purpose") or "")),
                     bodies.PURPOSE_CAPS[1]))
                if now > hard and now > was
            ]
        if (layer == TEST and reaffirm_rules is None and harness_required
                and not bodies.names_harness(str(item.get("body") or ""))
                # An edits patch of a test written before the rule keeps its shape.
                and not (patched is not None and not bodies.names_harness(patched.body or ""))):
            refusals.append(
                f"this project's test rules require a `{bodies.HARNESS}` line naming what the "
                "scenario runs in -- a fixture, launcher, store builder or fake a spec entry "
                f"declares, or `{bodies.HARNESS} none` when it only calls its parent's interface")
        if item.get("retire"):
            refusals, soft = [], []  # a tombstone carries a reason, not a contract
        elif reaffirm_rules is None:
            refusals += _acceptance_refusals(layer, item, items, acceptance, patched)
        elif acceptance and layer == TEST and SPEC in _parent_layers(item, items):
            refusals.append("this project's test rules turn `acceptance` on: a stranded test on a "
                            "spec entry is not carried onto its successor -- retire it "
                            "(submit_amendment, `retire: true`, `supersedes` the test)")
        if refusals:
            raise ServiceError(f"entries[{position}]: " + "; ".join(refusals))
        soft_caps.append(soft)
        if item.get("emits_into"):
            raise ServiceError(
                "'emits_into' is no longer accepted: the cross-cutting type was "
                "removed (D6, 10-24) and every slice is a plain slice. An "
                "ambient concern is a foundational slice -- use depends_on"
            )
        marks[layer] = marks.get(layer, 0) + 1
        allocated.append(Identifier(layer=layer, number=marks[layer]))

    staged: list[Entry] = []
    for position, item in enumerate(items):
        staged.append(
            Entry(
                id=allocated[position],
                derives_from=_parse_ids(
                    _substitute(
                        item.get("derives_from"), "derives_from", position, allocated
                    ),
                    "derives_from",
                ),
                depends_on=_parse_ids(
                    _substitute(
                        item.get("depends_on"), "depends_on", position, allocated
                    ),
                    "depends_on",
                ),
                title=item["title"],
                purpose=item.get("purpose", ""),
                body=item.get("body", ""),
                supersedes=(
                    _parse_ids([item["supersedes"]], "supersedes")[0]
                    if item.get("supersedes")
                    else None
                ),
                claimed_preserving=item.get("preserves_interface") is True,
                rules=(reaffirm_rules[position] if reaffirm_rules is not None
                       else kept_rules[position] or RULES_EPOCH),
                retired=bool(item.get("retire")),
            )
        )
        if item.get("preserves_interface") is True and not item.get("supersedes"):
            raise ServiceError(
                f"entries[{position}]: 'preserves_interface' says what a "
                "supersession leaves intact, and this entry supersedes nothing"
            )
    # MS-30 (C-Q2, item 4): preservation is computed, never claimed. Same
    # body word for word: preserves, any layer. S/T: a non-empty interface
    # identical to the retired one's preserves; an empty one never does.
    by_id = {e.id: e for e in existing}
    staged = [dataclasses.replace(e, preserves_interface=_preserves(by_id, e)) for e in staged]

    # One session writes one layer. A repair session wrote a behaviour and
    # the architecture deriving from it in a single amendment, so that
    # architecture derived from the session's own reasoning rather than from
    # an entry it had read -- and every gate passed, because the graph was
    # well formed and only the claim was false. The prompts say this; saying
    # it here is what makes it true.
    layers = {e.id.layer for e in staged}
    if len(layers) > 1:
        raise ServiceError(
            "an amendment writes entries at one layer, not "
            f"{sorted(layers)}. Deriving the layer below in the same session "
            "that wrote the layer above claims a derivation nobody performed: "
            "the session already knows why it wrote the parent, so it never "
            "reads it. Submit the upper layer and let the next session derive "
            "from what is actually written"
        )

    # A replacement for a sliced entry with no slice named would land
    # unassigned. MS-32 (D15): when every staged entry replaces one in the
    # same slice, that slice is inherited; otherwise the slice is ambiguous
    # and the amendment is refused with the slice to name.
    if not slice_name:
        owners = {manifest.slice_of(e.supersedes) if e.supersedes else None
                  for e in staged if e.id.layer != TEST}
        if len(owners) == 1 and None not in owners:
            slice_name = owners.pop()
    if not slice_name:
        for entry in staged:
            owner = manifest.slice_of(entry.supersedes) if entry.supersedes else None
            if owner and entry.id.layer != TEST:
                raise ServiceError(
                    f"{entry.supersedes} is in slice {owner!r}, and this "
                    "amendment names no slice, so its replacement would land "
                    f"unassigned. Name the slice: \"slice\": \"{owner}\""
                )

    # Andrey 12-25 (PU f33fc29c): who is writing. Reported, never refused --
    # in T3 every write into another slice was a good-faith fix, and routing
    # each through the owner would have cost more than the harm measured.
    # The name is checked, because a misspelt writer reports a false move.
    writing_slice = body.get("writing_slice")
    if writing_slice is not None and (
            not isinstance(writing_slice, str) or writing_slice not in manifest.slices):
        raise ServiceError(
            f"unknown writing_slice {writing_slice!r}: it names the slice of the "
            "unit writing this amendment, and must be one of "
            + (", ".join(sorted(manifest.slices)) or "none -- slicing is not ratified yet"))
    cross_slice = [
        {"id": str(e.id), "slice": slice_name,
         "supersedes": str(e.supersedes) if e.supersedes is not None else None}
        for e in staged
        if writing_slice is not None and slice_name and e.id.layer != TEST
        and slice_name != writing_slice
    ]

    if slice_name and TEST in layers:
        raise ServiceError(
            "a test entry takes no slice. Its column is the column of the "
            "spec entry it derives from, resolved from the graph whenever "
            "anyone asks -- recording it here would be a second copy of that "
            "fact, and the recorded one is what goes stale the first time a "
            "slice splits"
        )

    if cascade is not None:
        _check_cascade(cascade, staged, existing)
    already = (((issue or message).resolution or {}).get("produced", [])
               if (issue or message) is not None else [])
    # "Has this message already produced an entry?" -- asked by PARSING, not
    # by sniffing for the separator. This line used to test `"·" in a`, which
    # silently answered "no, nothing yet" for every message the moment the
    # separator became a hyphen, so every amendment after the first was
    # refused as a second origination. A separator inside a comparison is the
    # exact hazard that made this change worth doing.
    is_origination = not any(_is_identifier(a) for a in already)
    if issue is not None:
        target = parse(issue.target)
        layer = staged[0].id
        if layer.depth < target.depth:
            raise ServiceError(
                f"{issue.id} is against {target} ({target.layer_name}); this "
                f"amendment writes {layer.layer_name}, above it. A fix that "
                "reaches a higher layer means the error lives there, not in "
                "the target -- escalate the issue (close_issue with status "
                "'escalated' and a note saying which layer is wrong) instead "
                "of repairing upward from here"
            )
        # A scenario asked of a spec entry (the retired `verification`
        # request, MS-50) starts at T: it adds no claim above it.
        scenario = target.layer == SPEC and all(
            e.id.layer == TEST and target in e.derives_from for e in staged)
        if is_origination and layer.layer != target.layer and not scenario:
            raise ServiceError(
                f"{issue.id} is against {target}, so its fix originates at "
                f"{target.layer_name}; this amendment starts at "
                f"{layer.layer_name}. Fix the target's layer first, then "
                "propagate downward citing the same issue"
            )
    elif is_origination and message is not None:
        spec_type = TYPES[message.type]
        if not spec_type.originates_at:
            raise ServiceError(
                f"a {message.type!r} message never creates entries -- it "
                "records something to consider, and changes nothing on its own"
            )
        topmost = min(staged, key=lambda e: e.id.depth).id
        if topmost.layer not in spec_type.originates_at:
            raise ServiceError(
                f"a {message.type!r} message may only originate at "
                f"{spec_type.originates_at}, but this amendment starts at "
                f"{topmost.layer_name} ({topmost}). Fixing something lower "
                "while the layers above still say the old thing is how the "
                "artifacts start lying -- classify the defect upward first."
            )

    prospective = Graph(existing + staged)

    # The manifest-aware checks need the membership this amendment would
    # create, which does not exist yet -- membership is recorded on write,
    # and the write is what is being decided. So they run against a copy of
    # the manifest with the staged identifiers already filed. Deciding on the
    # current manifest instead would mean an amendment could only ever be
    # caught breaking the structure one write *after* it broke it.
    prospective_manifest = Manifest.from_json(manifest.to_json())
    if slice_name:
        prospective_manifest.slices[slice_name].members.update(
            e.id for e in staged
        )

    new_orphans = [
        f
        for f in admission_gates(prospective)
        if f.kind in _BLOCKING and (f.kind, str(f.id)) not in before
    ]

    # Retiring an entry necessarily strands whatever derived from it, and
    # that is not a defect in the amendment -- it is the amendment doing its
    # job. A correction to B*01 is *supposed* to leave the architecture and
    # spec beneath it stale; the blast radius is how you learn what to
    # re-derive, and the graph stays unsound until you do, which is what
    # withholds work packages in the meantime.
    #
    # So the two kinds of new finding are separated. Stranded-by-THIS-
    # supersession is admitted and reported. Anything else -- a reference to
    # something that never existed, or one pointing the wrong way -- is
    # refused, because no amendment ever has a reason to introduce one.
    #
    # The kind alone is not enough, which is why the retired set is still
    # consulted: an amendment that writes a NEW entry deriving from an
    # already-retired parent also reports `stranded`, and that one is a
    # defect rather than blast radius. Stranding something is the privilege
    # of the amendment doing the superseding.
    retired = {str(e.supersedes) for e in staged if e.supersedes is not None}
    # PU 46f82244: an importer may cite an OLDER label of what this retires
    # (S-640 -> ... -> S-779); its reason then names that label, not the
    # retired id, but the successor it names is one this amendment creates.
    successors = {str(e.id) for e in staged if e.supersedes is not None}
    stale, blocking = [], []
    for finding in new_orphans:
        reasons = finding.detail.split("; ")
        if reasons and all(
            any(f"{r} is superseded by" in reason for r in retired)
            or any(f"is superseded by {s} " in reason + " " for s in successors)
            for reason in reasons
        ):
            stale.append(finding)
        else:
            blocking.append(finding)

    # The one-successor rule, checked on the write itself rather than through
    # `_BLOCKING`: any id this amendment supersedes must end up with exactly
    # one successor. Keyed on the staged claims, not on "new finding", so a
    # third claim on an id an old fork already holds is refused too, and an
    # old fork this amendment does not touch refuses nothing.
    claimed = {e.supersedes for e in staged if e.supersedes is not None}
    blocking += [f for f in two_successors(prospective) if f.id in claimed]

    if blocking:
        if events is not None:
            # A refusal leaves no trace in the graph it was refused from, so
            # if it is not recorded here it never happened.
            events.record(
                lc.REFUSAL,
                project,
                now_fn,
                refs=[cite_id],
                reason="broken edge",
                findings=[
                    {"kind": f.kind, "id": str(f.id)} for f in blocking
                ],
            )
        return {
            "admitted": False,
            "reason": "amendment would introduce a broken edge",
            "findings": [
                {"kind": f.kind, "id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
                for f in blocking
            ],
            "slice_findings": [],
        }

    new_slice_findings = [
        f
        for f in slice_gates(prospective_manifest, prospective)
        if (f.kind, f.slice) not in before_slices
    ]
    if new_slice_findings:
        if events is not None:
            events.record(
                lc.REFUSAL,
                project,
                now_fn,
                refs=[cite_id],
                reason="slice structure",
                findings=[
                    {"kind": f.kind, "slice": f.slice}
                    for f in new_slice_findings
                ],
            )
        return {
            "admitted": False,
            "reason": "amendment would break the slice structure",
            "findings": [],
            "slice_findings": [
                {"kind": f.kind, "slice": f.slice, "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
                for f in new_slice_findings
            ],
        }

    # Storage refuses architecture and spec with no owning slice. Checked
    # here, before anything is committed: `allocate` persists the high-water
    # mark, so letting `append` be the one to refuse burned the identifiers
    # of an amendment that was never admitted.
    try:
        for entry in staged:
            store.file_for(project, entry.id.layer, slice_name)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc

    # Who still points at what this retires, read from the edges as WRITTEN
    # (the graph carries a preserving supersession's edges on read, which
    # would hide exactly these). Listed, never rewritten: whether a test
    # still falsifies the successor, or a dependent still holds against it,
    # is judgement (§4b.1b). Nothing is filed either -- the caller decides.
    successors = {e.supersedes: e for e in staged if e.supersedes is not None}
    still_live = sorted(
        (e for e in existing if prospective.superseded_by(e.id) is None),
        key=lambda e: sort_key(e.id),
    )
    restate_or_keep = [
        str(e.id) for e in still_live
        if e.id.layer == TEST and any(p in successors for p in e.derives_from)
    ]
    dependents_stranded = [
        str(e.id) for e in still_live
        if any(t in successors and not successors[t].preserves_interface
               for t in e.depends_on)
    ]
    # M11. Consumers are reached through the retired id (a stranding edge)
    # and through its successor (a carried one), so both are walked from.
    consumer_tests = tests_of_dependents(
        prospective, [*successors, *(e.id for e in successors.values())])
    naming_changed = tests_naming_changed(
        existing, successors, still_live, set(restate_or_keep) | set(consumer_tests))

    to_close = [cite_id] if closes else []
    if listed:
        supersedes = {str(e.supersedes) for e in staged if e.supersedes is not None}
        for iid in listed:
            if issue is not None and iid == cite_id:
                to_close.append(iid)
                continue
            found = issues.get(iid) if issues is not None else None
            if found is None or found.project != project:
                raise ServiceError(f"closes_issue: {iid} is not an issue of project {project}")
            if found.status not in LIVE_ISSUE:
                raise ServiceError(f"closes_issue: {iid} is already {found.status}")
            if found.target not in supersedes:
                raise ServiceError(
                    f"closes_issue: {iid} targets {found.target}, which this amendment "
                    f"does not supersede (it supersedes {sorted(supersedes) or 'nothing'}) -- "
                    "close it where its target is fixed")
            to_close.append(iid)

    for entry in staged:
        store.allocate(project, entry.id.layer)
    repointed = store.append(project, staged, slice_name=slice_name)
    created = [str(e.id) for e in sorted(staged, key=lambda e: sort_key(e.id))]
    if issue is not None or message is not None:  # a cascade or reaffirm marks no request
        (issues if issue else inbox).record_produced(cite_id, created)
    # Sent on the last amendment of a fix, never implied by the first: a fix
    # propagates down in further amendments citing the same issue, and a
    # closed issue can no longer be cited (11-15).
    if to_close and not isinstance(issues, _ReadOnly):
        for iid in to_close:
            close_issue(issues, iid,
                        {"status": RESOLVED, "produced": created,
                         "note": f"closed by the amendment that created {', '.join(created)}"},
                        now_fn, str(body.get("actor") or "amendment"), events)

    after = store.load_graph(project)
    after_manifest = store.load_manifest(project)
    retired = [str(e.supersedes) for e in staged if e.supersedes is not None]
    hints = _amendment_hints(store, issues, project, staged, after)
    radius = after.blast_radius([e.supersedes for e in staged if e.supersedes is not None])
    if events is not None:
        events.record(
            lc.DERIVATION,
            project,
            now_fn,
            refs=created,
            in_response_to=cite_id,
            request_type=request_type,
            slice=slice_name,
            actor=actor,
            layers=sorted({e.id.layer_name for e in staged}),
            # Additive: older events and callers that never send it lack both.
            **({"writing_slice": writing_slice,
                "cross_slice": [c["id"] for c in cross_slice]}
               if writing_slice is not None else {}),
        )
        if retired:
            # The layer a correction entered at is §9's whole diagnostic,
            # and once the fix has propagated the graph just looks correct.
            topmost = min(staged, key=lambda e: e.id.depth).id
            events.record(
                lc.CORRECTION,
                project,
                now_fn,
                refs=retired,
                in_response_to=cite_id,
                request_type=request_type,
                entered_at=topmost.layer_name,
                replaced_by=created,
                # MS-94: who replaced whom. The mutation log clips at 2048
                # chars; this never is. Additive -- older events lack it.
                superseded=[[str(e.supersedes), str(e.id)] for e in staged
                            if e.supersedes is not None],
                stranded=[str(f.id) for f in stale],
                actor=actor,
            )
    return {
        "admitted": True,
        "created": created,
        "in_response_to": cite_id,
        # Soft caps passed: reported, never refused (MS-20).
        "caps": [{"id": str(allocated[p]), **row}
                 for p, rows in enumerate(soft_caps) for row in rows],
        # Report-only (MS-23): never refuses, never touches the verdict.
        "hints": hints,
        # MS-30: what the author claimed next to what mu-spec computed.
        "preserving": [{"id": str(e.id), "claimed": e.claimed_preserving,
                        "computed": e.preserves_interface}
                       for e in staged if e.supersedes is not None],
        # What this amendment stranded by retiring something. Each of these
        # must be re-derived; until then the graph is unsound and no work
        # package will be issued.
        "stale_references": [
            {"id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)} for f in stale
        ],
        "blast_radius": [str(i) for i in radius],
        # MS-35 (C-Q10): the direct dependents this strands, and the cone
        # below as counts per layer -- enough to judge the cascade's cost.
        "would_strand": [
            {"id": str(f.id), "title": after.get(f.id).display_title if after.get(f.id) else ""}
            for f in stale
        ],
        "cone": {name: n for name, n in (
            (LAYER_NAMES[layer], sum(1 for i in radius if i.layer == layer)) for layer in ALL_LAYERS) if n},
        # IM-Q2 A, D12: open issues on what this retires -- close or retarget.
        "open_issues_on_superseded": [
            i.header() for i in (issues.list(project=project, status=OPEN) if issues is not None else [])
            if i.target in {str(e.supersedes) for e in staged if e.supersedes is not None}
        ],
        # M14. Modules moved onto the successor in the same write; the two
        # lists below were left as written and are the caller's to judge.
        "repointed_modules": repointed,
        "restate_or_keep": restate_or_keep,
        "dependents_stranded": dependents_stranded,
        # The issue `closes_issue` closed (a dry run names what it would close).
        "closed_issue": cite_id if cite_id in to_close and issue is not None else None,
        "closed_issues": to_close,
        # Tests of the entries depending on what this retires, at any
        # distance: their fixtures may assert what the change removed.
        "tests_of_dependents": consumer_tests,
        # Andrey 12-27 (PU e1cef87b), reported only, a heuristic: live tests
        # that neither judge the changed spec nor its consumers but still name
        # its retired id or a name its interface no longer declares.
        "tests_naming_changed": naming_changed,
        # M5, reported only: an edge from this write into a slice that was in
        # the same wave as its own. Only this moment can show it -- the edge
        # itself moves the slice down a wave, so no later report sees it.
        "same_wave_edges": [
            {"kind": f.kind, "id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
            for f in same_wave_edges(Graph(existing), manifest, after, after_manifest)
        ],
        # Entries this wrote into a slice other than `writing_slice`: the
        # owner never saw them, so the driver queues the owner's review.
        **({"cross_slice": cross_slice} if writing_slice is not None else {}),
        **_gates_reply(report_before, _gate_report(after, after_manifest),
                       body.get("full") is True),
    }


def _gates_reply(before: dict, after: dict, full: bool) -> dict:
    """The whole report on `full`, else what this amendment changed in it
    (Andrey, 11-14). The whole report is every finding in the project, about
    25k tokens on a large one, sent back for a one-line wording fix."""
    if full:
        return {"gates": after}

    def keyed(report: dict) -> dict:
        rows = report["findings"] + report["slice_findings"]
        return {(r["kind"], r.get("id") or r.get("slice"), r["detail"]): r for r in rows}

    was, now = keyed(before), keyed(after)
    return {"gates_delta": {
        "sound": after["sound"],
        "complete": after["complete"],
        "added": [now[k] for k in now if k not in was],
        "resolved": [was[k] for k in was if k not in now],
    }}


# -- reading ----------------------------------------------------------------


def get_spine(store: ProjectStore, project: str, layer: str | None) -> dict:
    """What an agent loads unconditionally before deciding what it needs.
    Identifier, one-line title, derives-from -- no bodies."""
    graph = store.load_graph(project)
    manifest = store.load_manifest(project)
    rows = graph.spine()
    if layer:
        if layer not in ALL_LAYERS:
            raise ServiceError(f"'layer' must be one of {ALL_LAYERS}")
        rows = [r for r in rows if r["id"].startswith(layer)]
    return {
        "project": project,
        "spine": [
            {**row, "slice": manifest.slice_of(parse(row["id"]))} for row in rows
        ],
    }


def _header(entry: Entry, graph: Graph, manifest: Manifest) -> dict:
    """The one header shape (R-Q19): no body, no interface."""
    header = {
        "id": str(entry.id),
        "title": entry.display_title,
        "slice": entry_slice(graph, manifest, entry.id),
        "layer": entry.id.layer_name,
        "derives_from": [str(i) for i in entry.derives_from],
        "depends_on": [str(i) for i in entry.depends_on],
    }
    successor = graph.superseded_by(entry.id)
    if successor is not None:
        header["superseded_by"] = str(successor)
    return header


def _rendered(entry: Entry, manifest: Manifest, graph: Graph | None = None) -> dict:
    """Facts mu-spec holds structurally, rendered on read rather than stated
    in a body (E-Q10..E-Q12). `imports` (MS-22): each name the Imports line
    names, with every dependency whose fence defines it (id None if none)."""
    out: dict[str, Any] = {"imports": []}
    if graph is not None and entry.id.layer == SPEC:
        facts = bodies.parse(entry.body, SPEC)
        deps = [graph.get(d) for d in entry.depends_on if graph.get(d) is not None]
        seen: set[tuple[str, str | None]] = set()
        for item in facts.imports:
            if item.target:
                try:
                    parse(item.target)
                except InvalidIdentifier:
                    continue  # a module path, not a dependency
            for name in item.names:
                hits = [str(d.id) for d in deps if bodies.defines(d.body, name)] or [None]
                for hit in hits:
                    if (name, hit) not in seen:
                        seen.add((name, hit))
                        out["imports"].append({"name": name, "id": hit})
    holders = sorted(p for p, ids in manifest.modules.items() if entry.id in ids)
    if entry.id.layer == TEST:
        out["file"] = holders[0] if holders else "unassigned"
    elif entry.id.layer == SPEC:
        out["modules"] = holders
    return out


ENTRY_VIEWS = ("body", "interface", "header")


def get_entry(
    store: ProjectStore, project: str, identifier: str, query: dict | None = None
) -> dict:
    """One entry at the asked detail (R-Q15). A retired id with
    `history=false` is a stub naming its live head (R-Q3); `history` defaults
    to true until MS-83, which keeps today's reply."""
    query = query or {}
    detail = query.get("view") or "body"
    if detail not in ENTRY_VIEWS:
        raise ServiceError(f"'view' must be one of {ENTRY_VIEWS}")
    history = str(query.get("history", "true")).lower() not in ("false", "0", "no")
    ident = _parse_ids([identifier], "id")[0]
    graph = store.load_graph(project)
    entry = graph.get(ident)
    if entry is None:
        raise ServiceError(f"{ident} does not exist")
    successor = graph.superseded_by(ident)
    if successor is not None and not history:
        return {"id": str(ident), "title": entry.display_title,
                "superseded_by": str(successor),
                "live_head": str(live_successor(graph, ident)), "stub": True}
    manifest = store.load_manifest(project)
    if detail == "body":
        view = _entry_view(entry, full=True)
        view["superseded_by"] = str(successor) if successor else None
        view["children"] = [str(i) for i in graph.children(ident)]
    else:
        view = _header(entry, graph, manifest)
        if detail == "interface":
            view["interface"] = bodies.interface_text(entry.body, entry.id.layer)
    state = _change_state(graph)
    view["rendered"] = _rendered(entry, manifest, graph)
    view["outdated"] = state["outdated"].get(str(ident))
    stranded = state["stranded"].get(str(ident))
    view["stranded_by"] = stranded["stranded_by"] if stranded else None
    return view


def _at_detail(entry: Entry, graph: Graph, manifest: Manifest, detail: str) -> dict:
    """An entry as get_context returns it: the header, plus the interface or
    the body at those levels."""
    if detail == "title":
        return {"id": str(entry.id), "title": entry.display_title}
    out = _header(entry, graph, manifest)
    if detail == "body":
        out["body"] = entry.body
    elif detail == "interface":
        out["interface"] = bodies.interface_text(entry.body, entry.id.layer)
    elif detail == "signature":
        out["signature"] = bodies.signature_text(entry.body, entry.id.layer)
    return out


def _csv(raw: Any) -> list[str]:
    return [p.strip() for p in str(raw or "").split(",") if p.strip()]


# R-Q8 and D34: what each relation carries unless `detail` raises it. The
# order is also precedence -- an entry reached by two relations appears once,
# under the first.
CONTEXT_RELATIONS = {
    "parents": "body",
    # Signature, not interface (Andrey 12-18, option b): whole fences of S
    # neighbours refused 20-47% of real S reads at the ceiling.
    "dependencies": "signature",
    # Header: fan-in is unbounded, and what an author changing the target
    # needs is who imports it (+ the names they use, after MS-22).
    "importers": "header",
    "children": "header",
    "tests": "header",
    "siblings": "header",
    "ancestors": "title",
    # Opt-in rows that are not entries (R-Q14, D21): the target S with no
    # test, the open issues against the targets, and comments on them.
    "untested": "header",
    "open_issues": "header",
    "comments": "header",
}
_NOT_ENTRIES = ("untested", "open_issues", "comments")
# With no `relations`: the author read (entry-size grilling Q8, 12-18).
# Siblings and ancestors are opt-in.
CONTEXT_DEFAULT_RELATIONS = ("parents", "dependencies", "importers", "tests", "children")
CONTEXT_LEVELS = ENTRY_VIEWS + ("signature", "title")
# One reply, never paged, never refused (Andrey 12-18, replacing D7's
# refusal; to be reviewed). A part that does not fit steps down this ladder
# and the reply's `reduced` block says how far. Fan-in is unbounded by any
# rule, so a refusing ceiling fired even on corpora cut to the new caps.
CONTEXT_CEILING = 60_000
CONTEXT_STEPS = ("body", "interface", "signature", "header", "title", "ids", "count")
# Room kept for the envelope, `reduced` and each relation's empty list.
_CONTEXT_SLACK = 400
_PER_RELATION_SLACK = 120


def _context_detail(raw: Any) -> tuple[str, dict[str, str]]:
    """`detail=body` (the target) or `detail=header,parents:interface`."""
    target, levels = "body", dict(CONTEXT_RELATIONS)
    for part in _csv(raw):
        name, _, level = part.rpartition(":")
        if level not in CONTEXT_LEVELS or (not name and level == "title"):
            raise ServiceError(
                f"'detail': {part!r}; a level is one of {CONTEXT_LEVELS} "
                "(title only for a relation)")
        if not name or name == "target":
            target = level
        elif name in CONTEXT_RELATIONS:
            levels[name] = level
        else:
            raise ServiceError(f"'detail': no relation {name!r}; relations: {list(CONTEXT_RELATIONS)}")
    return target, levels


def _relations(graph: Graph, manifest: Manifest, targets: list[Identifier],
               wanted: list[str]) -> dict[str, list[tuple[Identifier, Identifier | None]]]:
    """Each wanted relation's (id, retired id its edge points at), deduped
    in precedence order. Rendering, and the budget, happen in get_context."""
    tset = set(targets)

    def live(ids):
        """Edges into retired ids read as the live head (D7)."""
        for i in ids:
            if graph.superseded_by(i) is None:
                yield i, None
            else:
                yield live_successor(graph, i), i

    found: dict[str, list[tuple[Identifier, Identifier | None]]] = {}
    for t in targets:
        found.setdefault("parents", []).extend(live(graph.parents(t)))
        found.setdefault("dependencies", []).extend(live(graph.dependencies(t)))
        found.setdefault("importers", []).extend((i, None) for i in graph.dependents(t))
        for c in graph.children(t):
            found.setdefault("tests" if c.layer == TEST else "children", []).append((c, None))
        owner = manifest.slice_of(t)
        if owner:
            found.setdefault("siblings", []).extend(
                (m, None) for m in sorted(manifest.slices[owner].members, key=sort_key)
                if m.layer == t.layer and m in graph and graph.superseded_by(m) is None)
    above = {p for t in targets for p in graph.parents(t)}
    for t in targets:
        found.setdefault("ancestors", []).extend(
            (a, None) for a in graph.ancestors(t) if a not in above)

    seen = set(tset)
    out: dict[str, list[tuple[Identifier, Identifier | None]]] = {}
    for name in CONTEXT_RELATIONS:  # precedence order
        if name not in wanted or name in _NOT_ENTRIES:
            continue
        out[name] = []
        for ident, via in found.get(name, []):
            if ident in seen or graph.get(ident) is None:
                continue
            seen.add(ident)
            out[name].append((ident, via))
    return out


def _fit(render, level: str, budget: int, floor: str) -> tuple[list[dict], str]:
    """The highest level from `level` down whose rows fit `budget`. `floor`
    is where it stops trying: the target stops at ids and is returned
    whatever it costs (its ids came from the caller); a relation can step
    all the way to `count`, which returns no rows."""
    steps = CONTEXT_STEPS[CONTEXT_STEPS.index(level):CONTEXT_STEPS.index(floor) + 1]
    for step in steps:
        if step == "count":
            return [], step
        rows = render(step)
        if step == floor or len(json.dumps(rows)) <= budget:
            return rows, step
    return [], floor  # unreachable: the loop returns at the floor


CONTEXT_HINT = (
    "No selector: this is the overview. Read entries with ids=S-12,S-14 "
    "(a batch), or slice=<name> and/or layer=<I|B|A|S|T>; detail=body|"
    "interface|header sets the level (header gives spine rows)."
)


def get_context(
    store: ProjectStore, issues: IssueLog | None, project: str, query: dict,
    inbox: Inbox | None = None,
) -> dict:
    """The relation view (R-Q1, D7): a target set at a chosen detail. Served
    on an unsound graph -- the cascade reads need it most then. With no
    selector it is the overview: counts, never entries (R-Q16, R-Q18)."""
    detail, levels = _context_detail(query.get("detail"))
    raw_rel = query.get("relations")
    wanted = (list(CONTEXT_DEFAULT_RELATIONS) if raw_rel is None
              else [] if str(raw_rel).strip().lower() in ("", "none", "[]")
              else _csv(raw_rel))
    unknown = [r for r in wanted if r not in CONTEXT_RELATIONS]
    if unknown:
        raise ServiceError(f"'relations': unknown {unknown}; relations: {list(CONTEXT_RELATIONS)}")
    layer, slice_name, ids = query.get("layer"), query.get("slice"), _csv(query.get("ids"))
    if layer and layer not in ALL_LAYERS:
        raise ServiceError(f"'layer' must be one of {ALL_LAYERS}")
    graph = store.load_graph(project)
    manifest = store.load_manifest(project)
    if slice_name and slice_name not in manifest.slices:
        raise ServiceError(f"no slice '{slice_name}'; slices: {sorted(manifest.slices)}")

    live = graph.entries()
    if not (ids or layer or slice_name):
        layers: dict[str, int] = {}
        slices: dict[str, int] = {}
        for entry in live:
            layers[entry.id.layer_name] = layers.get(entry.id.layer_name, 0) + 1
            owner = entry_slice(graph, manifest, entry.id)
            if owner:
                slices[owner] = slices.get(owner, 0) + 1
        return {
            "project": project,
            "overview": {
                "layers": layers,
                "slices": slices,
                "open_issues": len(issues.list(project=project, status=OPEN)) if issues else 0,
                "stranded": len(_change_state(graph)["stranded"]),
                "sound": _gate_report(graph, manifest)["sound"],
            },
            "hint": CONTEXT_HINT,
        }

    # Target items: a stub dict for a retired id (always sent as is), or
    # (id, extra fields) to render at whatever level fits.
    items: list[dict | tuple[Identifier, dict]] = []
    missing: list[str] = []
    if ids:
        seen: set[Identifier] = set()
        for raw in ids:
            try:
                ident = parse(raw)
            except InvalidIdentifier:
                missing.append(raw)
                continue
            entry = graph.get(ident)
            if entry is None:
                missing.append(raw)
                continue
            if graph.superseded_by(ident) is not None:
                head = live_successor(graph, ident)
                items.append({"id": str(ident), "title": entry.display_title,
                              "superseded_by": str(graph.superseded_by(ident)),
                              "live_head": str(head), "stub": True})
                if head not in seen:
                    seen.add(head)
                    items.append((head, {"requested_as": str(ident)}))
            elif ident not in seen:
                seen.add(ident)
                items.append((ident, {}))
    else:
        for entry in live:
            if layer and entry.id.layer != layer:
                continue
            if slice_name and entry_slice(graph, manifest, entry.id) != slice_name:
                continue
            items.append((entry.id, {}))

    state = _change_state(graph)

    def row(ident: Identifier, level: str, extra: dict) -> dict:
        base = ({"id": str(ident)} if level == "ids"
                else _at_detail(graph.get(ident), graph, manifest, level))
        # R-Q9 marks, only when set: an entry under a correction says so.
        stranded = state["stranded"].get(str(ident))
        if stranded:
            base["stranded_by"] = stranded["stranded_by"]
        outdated = state["outdated"].get(str(ident))
        if outdated:
            base["outdated"] = f"root {outdated['root']}, via {outdated['via']}"
        return {**base, **extra}

    out: dict[str, Any] = {"project": project, "detail": detail, "target": [],
                           "relations": {}}
    if missing:
        out["missing"] = missing
    budget = (CONTEXT_CEILING - len(json.dumps(out)) - _CONTEXT_SLACK
              - _PER_RELATION_SLACK * len(wanted))
    reduced: dict[str, dict] = {}

    def upstream(ident: Identifier) -> dict:
        """MS-39: a stranded target sees what changed in each retired entry
        it hangs from -- the direct hop to its successor only (D1)."""
        stranded = state["stranded"].get(str(ident))
        if not stranded:
            return {}
        hops = []
        for retired in stranded["stranded_by"]:
            old_id = parse(retired)
            new_id = graph.superseded_by(old_id)
            old_e, new_e = graph.get(old_id), graph.get(new_id) if new_id else None
            if old_e is None or new_e is None:
                continue
            hunks = word_hunks(old_e.body, new_e.body)
            hops.append({"old_id": retired, "new_id": str(new_id),
                         **({"hunks": hunks} if hunks is not None else {"old_body": old_e.body})})
        return {"upstream_changed": hops} if hops else {}

    target, given = _fit(
        lambda lv: [i if isinstance(i, dict)
                    else row(i[0], lv, {**i[1], **(upstream(i[0]) if lv != "ids" else {})})
                    for i in items],
        detail, budget, "ids")
    out["target"] = target
    budget -= len(json.dumps(target))
    if given != detail:
        reduced["target"] = {"asked": detail, "given": given, "count": len(target),
                             "hint": "get_entry returns one entry's full body"}

    targets = [i[0] for i in items if not isinstance(i, dict)]
    tids = {str(t) for t in targets}

    def extra(name: str, ident: Identifier, via: Identifier | None) -> dict:
        out_ = {"edge_points_at": str(via)} if via is not None else {}
        if name == "importers":  # grilling Q9: the target's names it uses
            out_["uses"] = [r["name"] for r in _rendered(graph.get(ident), manifest, graph)["imports"]
                            if r["id"] in tids]
        if name == "tests":  # R-Q14 `scenarios`: what it judges, built yet?
            out_["judges"] = str(graph.parents(ident)[0]) if graph.parents(ident) else None
            out_["implemented"] = bool(manifest.implementers(ident))
        return out_

    found = _relations(graph, manifest, targets, wanted)
    for name, pairs in found.items():
        rows, given = _fit(
            lambda lv: [row(i, lv, extra(name, i, v)) for i, v in pairs],
            levels[name], max(budget, 0), "count")
        out["relations"][name] = rows
        budget -= len(json.dumps(rows))
        if given != levels[name]:
            reduced[name] = {"asked": levels[name], "given": given, "count": len(pairs)}

    # Rows that are not entries: whole, then ids, then a count.
    plain: dict[str, list[dict]] = {}
    if "untested" in wanted:
        plain["untested"] = [
            {"id": str(t), "title": graph.get(t).display_title} for t in targets
            if t.layer == judged_layer(acceptance_on(manifest))
            and not any(c.layer == TEST for c in graph.children(t))]
    if "open_issues" in wanted:
        plain["open_issues"] = [
            i.header() for i in (issues.list(project=project, status=OPEN) if issues else [])
            if i.target in tids or (slice_name and not ids and i.target_slice == slice_name)]
    if "comments" in wanted:
        plain["comments"] = [
            m.to_json() for t in targets
            for m in (inbox.list(project=project, kind="comment", target=str(t)) if inbox else [])]
    for name, full in plain.items():
        rows, given = _fit(
            lambda lv: [{"id": r["id"]} for r in full] if lv == "ids" else full,
            "header", max(budget, 0), "count")
        out["relations"][name] = rows
        budget -= len(json.dumps(rows))
        if given != "header":
            reduced[name] = {"asked": "header", "given": given, "count": len(full)}
    if reduced:
        out["reduced"] = reduced
    return out


# -- the internal queue -----------------------------------------------------


def raise_issue(
    store: ProjectStore,
    issues: IssueLog,
    project: str,
    body: dict,
    now_fn: Callable[[], float],
    events: Lifecycle | None = None,
    actor: str = "unknown",
) -> dict:
    """File a request against an artifact.

    An agent that finds another slice's entry wrong or missing files this and
    proceeds on its stated assumption. It does not message that slice's agent,
    because there is no such channel: that agent is finished, and a live one
    would mean blocking or nondeterminism, either of which loses the audit
    property.

    The target's slice is resolved and stored here, at filing time, so
    grouping later does not depend on membership that may since have moved.
    """
    return _idempotent(
        store, project, "issue", body,
        lambda: _raise_issue(store, issues, project, body, now_fn, events, actor),
        keep=lambda r: True,
    )


def _raise_issue(
    store: ProjectStore,
    issues: IssueLog,
    project: str,
    body: dict,
    now_fn: Callable[[], float],
    events: Lifecycle | None = None,
    actor: str = "unknown",
) -> dict:
    manifest = store.load_manifest(project)
    target_slice = None
    raw_target = body.get("target")
    if isinstance(raw_target, str) and raw_target.strip():
        try:
            target_slice = manifest.slice_of(parse(raw_target))
        except InvalidIdentifier as exc:
            raise ServiceError(f"'target': {exc}") from exc
    try:
        issue = issues.raise_issue(
            {**body, "project": project}, target_slice, now_fn
        )
    except IssueError as exc:
        raise ServiceError(str(exc)) from exc
    if events is not None:
        # The assumption is the point. §6 calls declaring what you could not
        # derive the thing that makes gates real, and across projects the
        # distribution of these is a map of where the pipeline is too thin.
        events.record(
            lc.ISSUE_RAISED,
            project,
            now_fn,
            refs=[issue.id, issue.target],
            kind=issue.kind,
            raised_by=issue.raised_by,
            target_slice=issue.target_slice,
            claim=issue.claim,
            assumption=issue.assumption,
            round=issue.round,
            actor=actor,
        )
    try:
        held = holds_for(store, project, issue.target, issue.kind)
    except ServiceError:
        held = None  # degrade: the issue is filed; holds are a report
    return {
        **issue.to_json(),
        **({"holds": held} if held is not None else {}),
        "next": "proceed on your assumption; this is repaired in the next "
        "reconciliation, not now",
    }


HOLDS_ROW_LIMIT = 50  # section 4 item 15: above this, counts and numbers only


def holds_for(store: ProjectStore, project: str, target: str, kind: str = "semantic") -> dict:
    """MS-59 (IM-Q2b, D10, D30): what a change to `target` holds. The rule is
    fixed by kind: additive holds nothing (no meaning moved); semantic holds
    the cone -- descendants plus transitive dependents, the closure
    `outdated` uses -- and every shipped work unit carrying any of it, with
    GitHub state from the MS-71 cache. Never a GitHub call; the agent
    filters, and suspends what it holds itself (its own label, D31)."""
    if kind != SEMANTIC_KIND:
        return {"rule": "additive: nothing existing changes meaning, so nothing is held",
                "cone": {}, "work_units": []}
    try:
        root = parse(target)
    except InvalidIdentifier as exc:
        raise ServiceError(f"'target': {exc}") from exc
    graph = store.load_graph(project)
    step = lambda i: tuple(graph.children(i)) + tuple(graph.dependents(i))  # noqa: E731
    cone = [root, *graph._walk([root], step, exclude={root})] if root in graph else [root]
    by_layer: dict[str, int] = {}
    for ident in cone:
        by_layer[ident.layer] = by_layer.get(ident.layer, 0) + 1
    manifest = store.load_manifest(project)
    unit_of = _projection(store, project).unit_of()
    keys = {unit_of[i] for i in cone if i in unit_of}
    try:
        live, _ = emitting.standing(store.emissions_path(project), manifest.repo or "")
    except emitting.EmissionError:
        live = {}
    cache = store.load_github_cache(project)
    fresh = cache.get("checked_at") is not None and cache.get("repo") == manifest.repo
    rows = []
    for key in sorted(k for k in keys if k in live):
        state = ("open" if key in (cache.get("open") or {}) else "closed") if fresh else "unknown"
        rows.append({"key": key, "github": live[key].get("number"), "state": state,
                     "checked_at": cache.get("checked_at") if fresh else None})
    out = {"rule": "semantic: the target's cone (descendants and transitive dependents) "
                   "and every shipped work unit carrying it",
           "cone": dict(sorted(by_layer.items()))}
    if len(rows) > HOLDS_ROW_LIMIT:
        out["work_units_count"] = len(rows)
        out["github"] = [r["github"] for r in rows]
    else:
        out["work_units"] = rows
    return out


def get_holds(store: ProjectStore, issues: IssueLog, project: str, query: dict) -> dict:
    if query.get("issue"):
        issue = issues.get(query["issue"])
        if issue is None or issue.project != project:
            raise ServiceError(f"{query['issue']} is not an issue of project {project!r}")
        return {"project": project, "issue": issue.id, "target": issue.target,
                **holds_for(store, project, issue.target, issue.kind)}
    if query.get("entry"):
        return {"project": project, "entry": query["entry"],
                **holds_for(store, project, query["entry"])}
    raise ServiceError("name what to compute holds for: ?issue=iss-N or ?entry=<id>")


def retarget_issue(
    store: ProjectStore,
    issues: IssueLog,
    project: str,
    issue_id: str,
    now_fn: Callable[[], float],
    events: Lifecycle | None = None,
    actor: str = "unknown",
) -> dict:
    """Move an issue off a retired target onto the live head of that
    target's lineage (D13). There is no target parameter: anywhere else
    would be a new issue, not this one."""
    issue = issues.get(issue_id)
    if issue is None or issue.project != project:
        raise ServiceError(f"{issue_id} is not an issue of project {project!r}")
    if issue.status not in LIVE_ISSUE:
        raise ServiceError(f"{issue_id} is {issue.status}; only a live issue moves")
    try:
        old = parse(issue.target)
    except InvalidIdentifier as exc:
        raise ServiceError(f"{issue_id}: target {exc}") from exc
    graph = store.load_graph(project)
    if old in graph:
        raise ServiceError(f"{old} is live -- the issue already targets it; nothing to move")
    if graph.superseded_by(old) is None:
        raise ServiceError(f"{old} is not in this project's graph -- there is no lineage to follow")
    contested = graph.contested()
    step, seen = old, set()
    while step is not None and step not in seen:
        seen.add(step)
        if len(contested.get(step, ())) > 1:
            raise ServiceError(
                f"{step} has two successors ({', '.join(map(str, contested[step]))}); "
                "the lineage has no single head -- close this issue and raise "
                "one against the right entry")
        step = graph.superseded_by(step)
    head = live_successor(graph, old)
    moved = issues.retarget(issue_id, str(head),
                            store.load_manifest(project).slice_of(head))
    if events is not None:
        events.record(lc.ISSUE_RETARGETED, project, now_fn,
                      refs=[issue_id, str(old), str(head)],
                      target_slice=moved.target_slice, actor=actor)
    return {**_with_target_state(moved.to_json(), graph), "retargeted_from": str(old)}


def _with_target_state(row: dict, graph: Graph) -> dict:
    """Is the issue's target still live, and if not, where did its lineage
    go (IM-Q2 B). Computed on read, report-only: nothing auto-closes."""
    try:
        target = parse(row["target"])
    except InvalidIdentifier:
        return {**row, "target_live": False, "successor": None}
    live = target in graph
    head = None if live or graph.superseded_by(target) is None \
        else live_successor(graph, target)
    return {**row, "target_live": live, "successor": str(head) if head else None}


def _status_filter(query: dict, default: str) -> "str | None":
    """MS-83 (R-Q6, D22): a missing status is `default`; `all` is every status,
    the default before the flip."""
    raw = query.get("status")
    if raw in (None, ""):
        return default
    return None if raw == "all" else raw


def list_issues(store: ProjectStore, issues: IssueLog, project: str, query: dict) -> dict:
    rows = issues.list(
        project=project,
        status=_status_filter(query, OPEN),
        target_slice=query.get("slice"),
    )
    graph = store.load_graph(project)
    return {"project": project,
            "issues": [_with_target_state(i.to_json(), graph) for i in rows],
            "deferred": len(issues.list(project=project, status=DEFERRED))}


def close_issue(
    issues: IssueLog,
    issue_id: str,
    body: dict,
    now_fn: Callable[[], float] = lambda: 0.0,
    actor: str = "unknown",
    events: Lifecycle | None = None,
    store: ProjectStore | None = None,
) -> dict:
    at = now_fn()
    try:
        issue = issues.close(
            issue_id,
            body.get("status", RESOLVED),
            body.get("note", ""),
            body.get("produced", []),
            at=at,
            by=actor,
        )
    except IssueError as exc:
        raise ServiceError(str(exc)) from exc
    if events is not None:
        events.record(
            lc.ISSUE_CLOSED,
            issue.project,
            lambda: at,
            refs=[issue.id, issue.target],
            status=issue.status,
            note=(issue.resolution or {}).get("note", ""),
            produced=(issue.resolution or {}).get("produced", []),
            by=actor,
            actor=actor,
        )
    out = issue.to_json()
    if store is not None and issue.status == RESOLVED:
        lineage = _lineage_of(store.load_graph(issue.project), issue.target)
        if lineage is not None:
            # D14, §4 item 14: reported, never refused -- spec.ruling closes
            # with notes and nothing produced.
            out["lineage_ok"] = bool(
                lineage & set(out["resolution"].get("produced") or []))
    return out


def _lineage_of(graph: Graph, target: str) -> set[str] | None:
    """The successor chain of a retired target, or None while it is live
    (or not an entry at all)."""
    try:
        step = parse(target)
    except InvalidIdentifier:
        return None
    if step in graph or graph.superseded_by(step) is None:
        return None
    chain: set[str] = set()
    while (step := graph.superseded_by(step)) is not None and str(step) not in chain:
        chain.add(str(step))
    return chain


def get_reconciliation(store: ProjectStore, issues: IssueLog, project: str) -> dict:
    """The open queue, grouped into one repair batch per target slice.

    Run after every wave rather than once per layer: a smaller blast radius,
    and failures caught while the context that produced them is still narrow.

    Each batch carries its own re-run scope -- the entries that consumed a
    meaning one of its issues says has moved, computed at entry level from
    the entries' own edges. Batches come back in dependency order.

    `escalations` are the issues that are not repairs: past the round cap, or
    semantically reaching back into a wave that is already finished. Those go
    to a human. Nothing here is dispatched -- this unit produces the batches
    as data, and whatever runs a repair session lives elsewhere.
    """
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    batches, escalations = route(
        manifest, graph, issues.list(project=project, status=OPEN)
    )
    return {
        "project": project,
        "batches": [{**b.to_json(),
                     "issues": [_with_target_state(i.header(), graph) for i in b.issues]}
                    for b in batches],
        "escalations": [
            {"issue": e.issue, "reason": e.reason, "detail": e.detail}
            for e in escalations
        ],
        # Parked, not routed -- and never invisible (D18).
        "deferred": len(issues.list(project=project, status=DEFERRED)),
        "next": (
            "run one repair session per batch, in the order given"
            if batches
            else "nothing open"
        ),
    }


def get_waves(store: ProjectStore, project: str) -> dict:
    """The order the slices may be worked in, and what may be worked at once.

    Computed from the projected dependency graph, never chosen. Slices in one
    wave have no edge between them structurally, so they can be worked in
    parallel with nothing to coordinate and nothing to lock -- and every wave
    below is finished before the next begins, so each agent reads its
    dependencies as frozen.

    `unschedulable` is only ever non-empty on a graph the admission gates
    have already refused; it is reported rather than raised so the caller can
    see which slices are caught rather than just that something is wrong.
    """
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    sched = schedule(manifest, graph)
    return {
        "project": project,
        "waves": [
            {
                "wave": number,
                "slices": list(wave),
                # Repeated per wave because this is what a scheduler acts on:
                # how many agents it may run at once, right here.
                "width": len(wave),
            }
            for number, wave in enumerate(sched.waves)
        ],
        "wave_of": sched.wave_of(),
        "unschedulable": list(sched.unschedulable),
        # Every wave one slice wide means nothing can be done in parallel --
        # the slices are too coupled. Reported, never acted on.
        "chain": sched.chain,
    }


def check_gates(store: ProjectStore, project: str, query: dict | None = None) -> dict:
    """The gate report (R-Q5). `scope` (a slice or a layer letter) narrows the
    lists; `sound`/`complete`/`clean` stay project-wide, so a scoped read
    can never hide a blocker. `summary=true` keeps blocking findings in full
    and counts the rest; `kinds` names kinds to return in full."""
    query = query or {}
    graph, manifest = store.load_graph(project), store.load_manifest(project)
    report = _gate_report(graph, manifest)
    kinds = set(_csv(query.get("kinds")))
    # MS-41: retired_mention is computed only when asked for; a dropped
    # kind answers `dropped` rather than an error or a silent nothing.
    if RETIRED_MENTION in kinds:
        report["cosmetic"] = report["cosmetic"] + [
            {"kind": f.kind, "id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
            for f in retired_mentions(graph)]
    dropped = sorted(kinds & set(DROPPED_KINDS))
    if dropped:
        report["dropped"] = dropped
    scope = query.get("scope")
    if scope:
        if scope in ALL_LAYERS:
            keep = lambda f: f["id"].startswith(scope)  # noqa: E731
        elif scope in manifest.slices:
            keep = lambda f: entry_slice(graph, manifest, parse(f["id"])) == scope  # noqa: E731
            report["slice_findings"] = [f for f in report["slice_findings"] if f["slice"] == scope]
        else:
            raise ServiceError(f"'scope' must be a layer {ALL_LAYERS} or a slice: {sorted(manifest.slices)}")
        for name in ("findings", "cosmetic"):
            report[name] = [f for f in report[name] if keep(f)]
    summary = str(query.get("summary", "")).lower() in ("true", "1", "yes")
    if summary:
        counts: dict[str, int] = {}
        for name in ("findings", "cosmetic"):
            full = []
            for f in report[name]:
                if f["kind"] in _BLOCKING or f["kind"] in kinds:
                    full.append(f)
                else:
                    counts[f["kind"]] = counts.get(f["kind"], 0) + 1
            report[name] = full
        report["counts"] = counts
    elif kinds:
        for name in ("findings", "cosmetic"):
            report[name] = [f for f in report[name] if f["kind"] in kinds]
    return {"project": project, **report}


# -- 5. retrieve the final layer, for producing code ------------------------


def get_slice_context(
    store: ProjectStore,
    project: str,
    slice_name: str,
    layer: str | None = None,
    issues: IssueLog | None = None,
    max_chars: Any = None,
) -> dict:
    """One slice, assembled for reading: its spec entries and why they exist.

    This is the *reviewing and authoring* context, and it used to claim to be
    the executor's. It cannot be. A slice's files are not disjoint from other
    slices' files -- that is exactly what a straddling module is -- so a slice
    is not a safe branch scope, and an agent handed this would believe its
    scope was the slice. Execution scope is a work unit; see `units.py`.

    What it is good for is unchanged and still worth having: reading a whole
    column at once, with each decision next to what it claims to serve.

    Four parts, each with a different permission and a different cost:

    - **entries** -- the spec entries of this slice, with full bodies. Named
      `entries` rather than `write_set` because `write_set` already means
      *module paths* in `planning.py`, and one term meaning two things in one
      codebase is how a reader ends up editing the wrong scope.
    - **justification** -- why each of those exists. The direct parent gets a
      full body; everything further up is spine only. An executor needs the
      architectural decision in full and merely needs to know the behaviour
      and intent above it exist.
    - **read set** -- spec entries from the slices this one depends on,
      spine only. Read-only context. Those dependencies are projected from
      the entries' own edges rather than declared beside them, so the read
      set is exactly what the work actually needs and cannot drift from it.
      This is what turns "peeking at related features" from wandering the
      repo into a bounded, computed operation.
    - **scenarios** -- the test entries already written against this slice's
      contracts, spine only, with what each judges. Spine only because this
      answers "what is already covered", not "what does that test say" --
      a body per scenario would double the payload to tell the reader
      something they can fetch by identifier when they need it.

      Added because without it this tool was actively misleading for the job
      it is named after. A session authoring scenarios for a column read the
      contracts, saw no sign that half of them were already covered, and
      wrote a second set. The gap was invisible: nothing in the response
      said scenarios existed, so there was no prompt to go and look. Entries
      it holds are the ones a scenario derives FROM, so the coverage of that
      column is exactly the fact this response was silent about.

    Refused when the graph is *unsound* -- when it contains an orphan.
    Reading a column assembled from a broken chain produces a reviewer who
    believes something that is not true, and the failure surfaces much later
    and much more expensively.

    Not refused merely for being *incomplete*. Another slice still being
    propagated says nothing about whether this one is ready, and blocking on
    it would mean no slice could ever ship until every slice was finished.

    Since 11-15 it serves an author or auditor of any sliced layer in one
    read, replacing a fan-out of get_entry calls (62% re-reads on
    fernhollow-boxes): `layer` (default spec), `neighbours` (each depends_on
    entry outside this set: title and interface lines, no body),
    `open_issues` on the slice, and a `max_chars` cap. Over the cap, ancestor
    bodies are dropped first, deepest first, and named in `truncated`.
    """
    layer = layer or SPEC
    if layer not in ALL_LAYERS or layer == INTENT:
        raise ServiceError(
            f"'layer' must be one of {[l for l in ALL_LAYERS if l != INTENT]}: "
            "intent is not sliced")
    try:
        cap = REVIEW_MAX_CHARS if max_chars in (None, "") else int(max_chars)
    except (TypeError, ValueError) as exc:
        raise ServiceError("'max_chars' must be a number (0 for no cap)") from exc
    manifest = store.load_manifest(project)
    if slice_name not in manifest.slices:
        raise ServiceError(f"unknown slice {slice_name!r}")

    graph = store.load_graph(project)
    gates = _gate_report(graph, manifest)
    if not gates["sound"]:
        return {
            "project": project,
            "slice": slice_name,
            "issued": False,
            "reason": "graph is unsound -- it contains orphaned entries",
            "gates": gates,
        }

    members = manifest.slices[slice_name].members
    if layer == TEST:
        # A test has no slice; its column is its parent spec entry's.
        write_set = [e for e in graph.entries() if e.id.layer == TEST
                     and any(p in members for p in e.derives_from)]
    else:
        write_set = [e for e in graph.entries() if e.id.layer == layer and e.id in members]
    read_layer = SPEC if layer == TEST else layer

    justification: dict[str, list[dict]] = {}
    for entry in write_set:
        direct = set(entry.derives_from)
        chain = []
        for ident in graph.ancestors(entry.id):
            parent = graph.get(ident)
            if parent is not None:
                chain.append(_entry_view(parent, full=ident in direct))
        justification[str(entry.id)] = chain

    read_set = []
    for dep in manifest.dependency_graph(graph).get(slice_name, ()):
        dep_slice = manifest.slices.get(dep)
        if dep_slice is None:
            continue
        for entry in graph.entries():
            if entry.id.layer == read_layer and entry.id in dep_slice.members:
                view = _entry_view(entry, full=False)
                view["slice"] = dep
                read_set.append(view)

    own = {e.id for e in write_set}
    neighbours, seen = [], set()
    for entry in write_set:
        for dep in entry.depends_on:
            found = graph.get(dep)
            if dep in own or dep in seen or found is None:
                continue
            seen.add(dep)
            neighbours.append({"id": str(dep), "title": found.display_title,
                               "slice": manifest.slice_of(dep),
                               "interface": bodies.interface(found.body)})

    open_issues = [
        i.header() for i in (issues.list(project=project, status=OPEN) if issues else [])
        if i.target_slice == slice_name or i.target in {str(x) for x in own}
    ]

    # Which contracts in this column already have a scenario, and which do
    # not. Both halves matter to an author: one says do not repeat, the
    # other is the work list. Spec only -- or, under the acceptance switch,
    # behaviour only: the one layer a test judges (PU e4755074).
    scenarios = []
    untested = []
    for entry in (write_set if layer == judged_layer(acceptance_on(manifest)) else []):
        judged = [
            c for c in graph.children(entry.id) if c.layer == TEST
        ]
        if not judged:
            untested.append(str(entry.id))
        for ident in judged:
            found = graph.get(ident)
            if found is None:
                continue
            view = _entry_view(found, full=False)
            view["judges"] = str(entry.id)
            view["implemented"] = bool(manifest.implementers(ident))
            scenarios.append(view)

    result = {
        "project": project,
        "slice": slice_name,
        "layer": LAYER_NAMES[layer],
        "issued": True,
        "entries": [_entry_view(e, full=True) for e in write_set],
        "justification": justification,
        "read_set": read_set,
        "neighbours": neighbours,
        "open_issues": open_issues,
        "scenarios": sorted(scenarios, key=lambda v: v["id"]),
        "untested": untested,
        "max_chars": cap,
        "truncated": [],
    }
    # Over the cap, the ancestor bodies furthest up go first: an author needs
    # the parent it derives from in full and only the existence of the rest.
    if cap and len(json.dumps(result)) > cap:
        views = sorted(
            (v for chain in justification.values() for v in chain if "body" in v),
            key=lambda v: ALL_LAYERS.index(parse(v["id"]).layer))
        for view in views:
            del view["body"]
            if view["id"] not in result["truncated"]:
                result["truncated"].append(view["id"])
            if len(json.dumps(result)) <= cap:
                break
    return result


# -- work units -------------------------------------------------------------


def _lineage(store: ProjectStore, project: str) -> bool:
    """Whether this project's units are keyed by lineage root (M13, D1):
    decided by its emission record, `emit.keyed_by_lineage`. An unreadable
    record reads as the old scheme -- and refuses every press anyway."""
    try:
        return emitting.keyed_by_lineage(store.emissions_path(project))
    except emitting.EmissionError:
        return False


def _projection(store: ProjectStore, project: str):
    manifest, graph, lineage = (store.load_manifest(project), store.load_graph(project),
                                _lineage(store, project))
    whole = _whole(store, project, manifest, graph, lineage)
    return _per_graph(graph, ("projection", manifest.to_json(), lineage, whole),
                      lambda: units.project(manifest, graph, lineage, whole))


def _project(store: ProjectStore, project: str, manifest: Manifest, graph: Graph,
             lineage: bool) -> units.Projection:
    """The projection every caller sees: test units split by file over
    budget, except those `_whole` keeps (MS-67). One door, so a cut and the
    drift check against it never disagree about the split."""
    return units.project(manifest, graph, lineage,
                         _whole(store, project, manifest, graph, lineage))


def _whole(store: ProjectStore, project: str, manifest: Manifest, graph: Graph,
           lineage: bool) -> frozenset:
    """Item 8 (Andrey 12-19): a test unit already on GitHub under its whole
    key keeps it until its contract moves; only then does it re-emit split.
    A record older than V5 cannot say whether it moved, so it stays whole."""
    path = store.emissions_path(project)
    try:
        stat = path.stat()
        stamp_ = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        return frozenset()

    def compute() -> frozenset:
        try:
            live, _ = emitting.standing(path, manifest.repo or "")
        except emitting.EmissionError:
            return frozenset()
        shipped = frozenset(k for k in live if units.is_test_key(k) and not units.part_of(k))
        if not shipped:
            return shipped
        whole_p = units.project(manifest, graph, lineage, shipped)
        over = [u for u in whole_p.units
                if u.key in shipped and units._chars(graph, u.entries) > units.SPLIT_BUDGET]
        moved: set[str] = set()
        if over:
            renamed = {} if lineage else _renamed(graph)
            by_key, unit_of = whole_p.by_key(), whole_p.unit_of()
            for u in over:
                recorded = str(live[u.key].get("contract") or "")
                if not recorded.startswith(("5:", "6:")):
                    continue
                try:
                    body = render_ticket(_work_unit(graph, manifest, whole_p, renamed, by_key,
                                                    unit_of, project, u.key)).body
                except (ServiceError, ValueError, KeyError):
                    continue
                if emitting._contract_moved(recorded, "", body):
                    moved.add(u.key)
        return shipped - moved

    return _per_graph(graph, ("whole", manifest.to_json(), lineage, stamp_), compute)


def _marks(graph: Graph) -> dict[str, int]:
    """The highest number present per layer: what a later cut is diffed
    against (M33). Read off the graph, not the allocation counter."""
    out: dict[str, int] = {}
    for entry in graph.entries():
        out[entry.id.layer] = max(out.get(entry.id.layer, 0), entry.id.number)
    return out


def _unassigned(manifest: Manifest, graph: Graph) -> list[str]:
    """Live spec entries no declared module implements (MS-44)."""
    return [str(f.id) for f in no_module(manifest, graph)]


def cut_units(
    store: ProjectStore,
    project: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict:
    """Take a cut: record the current projection as the one work comes from.

    A person's decision, not a schedule's. Every gate can be green while the
    author is still revising, so nothing here happens on its own -- and a
    projection that recomputed itself silently would move work units under
    someone mid-sentence, or after work had already gone out from them.

    Three hard refusals and no others. The graph must be sound, for the same
    reason nothing else is issued from a broken chain. There must be at
    least one module: a cut with no write sets is not a cut, it is a list of
    entries nobody can be handed. And since MS-44 (G-Q4) every live spec
    entry must have one, or it would be in no unit and no ticket.

    Everything else reports. Modules claiming only
    retired entries, units that span a slice, dependency targets in no unit
    -- all loud, none blocking. Re-cutting is free and expected.
    """
    with store.lock:  # one world: never mid-way through an amendment (M14)
        manifest = store.load_manifest(project)
        graph = store.load_graph(project)
    gates = _gate_report(graph, manifest)
    if not gates["sound"]:
        return {
            "project": project,
            "cut": False,
            "reason": "graph is unsound -- it contains orphaned entries",
            "gates": gates,
        }
    if not manifest.modules:
        return {
            "project": project,
            "cut": False,
            "reason": "no modules are declared, so there is nothing to cut. A "
            "work unit is a set of files and the entries they implement; with "
            "no module map every entry is unimplemented and no unit has "
            "anything to write",
            "unimplemented": [
                str(e.id) for e in graph.entries() if e.id.layer == SPEC
            ],
        }
    # MS-44 (G-Q4): a live spec entry no module implements is in no work
    # unit, so no ticket would carry it. check_gates keeps reporting it.
    unassigned = _unassigned(manifest, graph)
    if unassigned:
        return {
            "project": project,
            "cut": False,
            "reason": f"{', '.join(unassigned)} {'has' if len(unassigned) == 1 else 'have'} "
            "no module, so no work unit would carry them -- declare the module "
            "that implements each (declare_module), then cut",
            "unassigned": unassigned,
        }

    projection = _project(store, project, manifest, graph, _lineage(store, project))
    path = store.units_path(project)
    previous = units.current_cut(path)
    record = units.append_cut(path, projection, now_fn, body.get("note", ""),
                              marks=_marks(graph))

    if events is not None:
        events.record(
            lc.WORK_UNITS,
            project,
            now_fn,
            seq=record.seq,
            units=len(record.units),
            unimplemented=len(projection.unimplemented),
            note=body.get("note", ""),
        )
    out = {"project": project, "cut": True, **record.to_json()}
    # What this cut did to the one before it, so a caller re-cutting after an
    # amendment can see what moved without having to diff two reads.
    out["drift"] = units.drift(previous, projection) if previous else None
    return out


def get_units(store: ProjectStore, project: str) -> dict:
    """The current cut, and how far the live graph has moved from it.

    Drift is attached rather than left for a second call, following the same
    reasoning as the slicing proposal's score: the only caller that needs
    both is deciding whether to re-cut, and one of them is a person at a
    dashboard who can issue a GET and nothing else.
    """
    path = store.units_path(project)
    cut = units.current_cut(path)
    live = _projection(store, project)
    return {
        "project": project,
        "cut": cut.to_json() if cut else None,
        "drift": units.drift(cut, live) if cut else None,
        "live": live.to_json(),
    }


def list_cuts(store: ProjectStore, project: str) -> dict:
    """Every cut taken, oldest first -- headers only.

    Which cut a piece of work came from is answerable later only because
    this exists; the graph cannot recover it.
    """
    return {
        "project": project,
        "cuts": [
            {
                "seq": c.seq,
                "at": c.at,
                "note": c.note,
                "units": len(c.units),
                "unimplemented": len(c.unimplemented),
            }
            for c in units.read_cuts(store.units_path(project))
        ],
    }


def _verification(graph: Graph, projection, unit) -> dict:
    """Which tests judge this unit, split by whether they exist as files yet.

    A graph query rather than a convention, and that is the whole value: the
    difference between a red suite everyone learns to ignore and a signal.
    A scenario that has been specified but not yet implemented is not yet
    expected to pass, so it is reported separately and orders nothing.

    A test unit gets the empty version of this rather than a special case --
    nothing derives from a test, so the query simply finds nothing, and the
    caller reads the same shape whichever kind of unit it asked for.
    """
    of = projection.unit_of()
    by_key = projection.by_key()
    ready: list[dict] = []
    pending: list[str] = []
    for identifier in unit.entries:
        if identifier.layer != SPEC:
            continue
        for child in graph.children(identifier):
            if child.layer != TEST:
                continue
            found = graph.get(child)
            if found is None:
                continue
            holder = of.get(child)
            if holder is None:
                pending.append(str(child))
                continue
            view = _entry_view(found, full=True)
            view["judges"] = str(identifier)
            view["modules"] = list(by_key[holder].modules)
            view["unit"] = holder
            ready.append(view)
    return {
        "tests": sorted(ready, key=lambda v: v["id"]),
        "tests_pending": sorted(set(pending)),
    }


def get_work_unit(store: ProjectStore, project: str, entry: str) -> dict:
    """One work unit and everything needed to build it, addressed by any
    entry it contains.

    A unit's identity is its entry set, which is not a thing that fits in a
    URL, so you name any member and get the unit holding it. Nothing is
    stored to make that work and nothing can drift -- the answer is
    recomputed from the graph.

    Four parts, and the first is the one that matters:

    - **write set** -- the module PATHS this unit owns. **Not disjoint from
      every other unit's.** A unit is one spec entry, a file serves several,
      so two units routinely claim the same path -- reported as the
      `overlap` relation. Overlapping units must not run at the same time;
      neither waits for the other, so nothing here says which goes first.
      Being in one wave therefore does not make two branches safe to run
      concurrently, and the caller has to read `overlap`.
    - **entries** with full bodies: what to implement.
    - **justification** -- one chain for the whole unit, direct parent in
      full and spine above that. One, not one per entry: every entry in a
      unit shares an anchor and therefore an ancestry.
    - **read set** -- spec entries this unit depends on that live in other
      units, spine only.

    Read from the live projection rather than the stored cut, because this
    answers "what should I build" and the graph is the authority on that.
    `get_units` is where the stored cut and its drift live.
    """
    return _work_units(store, project)(entry)


def _work_units(store: ProjectStore, project: str, gated: bool = False) -> Callable[[str], dict]:
    """`get_work_unit` over one load of the graph. A press asks for every
    unit, and loading, gating and projecting per unit was ~160 ms each on
    DARK -- 25 s of a press spent recomputing one answer. `gated`: the caller
    has already found the graph sound, so it is not gated a second time."""
    graph = store.load_graph(project)
    manifest = store.load_manifest(project)
    gates = {"sound": True} if gated else _gate_report(graph, manifest)
    if not gates["sound"]:
        return lambda entry: {
            "project": project,
            "issued": False,
            "reason": "graph is unsound -- it contains orphaned entries",
            "gates": gates,
        }
    lineage = _lineage(store, project)
    projection = _project(store, project, manifest, graph, lineage)
    # A lineage key is never renamed, so nothing has an old key to name.
    renamed = {} if lineage else _renamed(graph)
    by_key = projection.by_key()
    unit_of = projection.unit_of()
    return lambda entry: _work_unit(graph, manifest, projection, renamed, by_key,
                                    unit_of, project, entry)


def _work_unit(graph, manifest, projection, renamed, by_key, unit_of,
               project: str, entry: str) -> dict:

    # A unit key is accepted as well as a member entry, because the listing
    # this route pairs with hands out keys and nothing else. For an
    # implementation unit the two spellings coincide -- `S-01` is both the
    # key and a member -- which is exactly what hid the asymmetry: a caller
    # iterating the projection's keys worked on every implementation unit and
    # answered "not found" for every test unit, whose key `S-01-T` names no
    # entry at all. Half of all units are test units.
    if entry in by_key:
        key = entry
    elif units.is_test_key(entry) and not units.part_of(entry) and (
            parts := [k for k in by_key if units.is_test_key(k)
                      and units.anchor_of(k) == units.anchor_of(entry)]):
        # MS-67: a test unit split by file. The old key names its parts.
        return {"project": project, "issued": True, "key": entry, "parts": sorted(parts),
                "reason": f"{entry} is split by test file into {', '.join(sorted(parts))}; "
                          "read each part"}
    else:
        try:
            identifier = parse(entry)
        except InvalidIdentifier as exc:
            raise ServiceError(
                f"{exc} -- this route takes either a unit key, as the unit "
                "listing reports it, or any entry the unit contains"
            ) from exc
        key = unit_of.get(identifier)
        if key is None:
            raise ServiceError(
                f"{identifier} belongs to no work unit. Either it is not a "
                "spec or test entry, or no module implements it -- an entry "
                "nothing implements is in no unit and so is in no piece of "
                "work"
            )
    unit = by_key[key]

    own = set(unit.entries)

    # ONE chain for the unit, not one per entry.
    #
    # A unit is anchored on a single spec entry. An implementation unit holds
    # only that entry; a test unit holds scenarios, and a scenario derives
    # from exactly one spec entry -- this unit's anchor. So every entry in a
    # unit has the same ancestry, always, and keying the chain by entry
    # returned it once per entry. Measured on `dark`'s `S-01-T`: fifteen rows
    # for five distinct ancestors, the anchor's full body three times over,
    # 11.6 KB where 3.9 KB says the same thing. It is the section a builder
    # most needs to trust, and two thirds of it was the same paragraph again.
    #
    # `get_slice_context` keeps the per-entry map, and correctly: a slice's
    # entries have genuinely different parents.
    #
    # Guarded by a test rather than an assert. If the grain ever admits a unit
    # whose entries disagree about their ancestry, that test fails loudly --
    # which is the behaviour to want, because the alternative is this quietly
    # answering for one entry and being believed about all of them.
    representative = min(unit.entries, key=sort_key)
    direct = set(graph.get(representative).derives_from)
    justification = [
        _entry_view(found, full=ancestor in direct)
        for ancestor in graph.ancestors(representative)
        if (found := graph.get(ancestor)) is not None
    ]

    read_set = []
    for identifier_ in unit.entries:
        for target in graph.dependencies(identifier_):
            if target in own:
                continue
            found = graph.get(target)
            if found is None:
                continue
            view = _entry_view(found, full=False)
            view["slice"] = manifest.slice_of(target)
            view["unit"] = unit_of.get(target)
            # MS-65: the issue states a dependency by its interface.
            view["interface"] = bodies.interface_text(found.body, found.id.layer).strip()
            read_set.append(view)

    # Everything else this unit's files must eventually hold.
    #
    # A unit is one contract; a file is not. `server.py` on t-finance
    # implements eight spec entries, so eight units write it, staggered by
    # the overlap relation. Whichever reaches it while it is still empty has
    # to decide its shape -- module-level functions or a class, what the
    # class is called, what the constructor takes -- and none of that is in
    # the single entry it was handed. The other seven inherit whatever it
    # invented, and nothing in the spec gives them the authority to change
    # it. Scenarios then pin the invention: a test naming a structure the
    # spec never stated is still append-only and still absolute.
    #
    # So the other contracts claiming each of these files are handed over
    # with the unit. Their contracts, not their code -- the code may not
    # exist yet, but every contract does, and the shape has to serve all of
    # them. That also makes "one at a time, any order" true of shape and not
    # just of files: every unit sees the same picture whenever its turn is.
    #
    # Mechanical. The module map already says who claims what; this reads it
    # in the one direction the unit view was missing.
    file_scope: dict[str, list[dict]] = {}
    for path in unit.modules:
        others = []
        for identifier_ in manifest.modules.get(path, ()):
            if identifier_ in own or identifier_ not in graph:
                continue
            found = graph.get(identifier_)
            if found is None:
                continue
            view = _entry_view(found, full=True)
            view["slice"] = manifest.slice_of(identifier_)
            view["unit"] = unit_of.get(identifier_)
            others.append((identifier_, view))
        if others:
            file_scope[path] = [v for _, v in sorted(others, key=lambda p: sort_key(p[0]))]

    return {
        "project": project,
        "issued": True,
        "unit": unit.to_json(),
        # The anchor's supersession chain, first id to live one.
        "lineage": [*reversed(_was(graph, unit.anchor)), str(unit.anchor)],
        "write_set": list(unit.modules),
        # Each with the ids it superseded, nearest first, so a follow-up can
        # tell a renumbering from a removal and an addition.
        "entries": [
            {**_entry_view(graph.get(i), full=True),
             **({"was": was} if (was := _was(graph, i)) else {})}
            for i in unit.entries
        ],
        "justification": justification,
        "read_set": sorted(read_set, key=lambda v: v["id"]),
        # Per file in the write set, the other contracts it must also serve.
        # Empty when this unit is the only claimant of every file it holds.
        "file_scope": file_scope,
        "follows": list(projection.edges.get(key, ())),
        "follows_was": {
            blocker: list(renamed[blocker])
            for blocker in projection.edges.get(key, ()) if blocker in renamed
        },
        "followed_by": sorted(
            other for other, targets in projection.edges.items() if key in targets
        ),
        # Units sharing a file with this one. Not an order -- there is no
        # direction to have -- so it is handed out separately from `follows`
        # and means only "not at the same time as".
        "overlap": list(projection.overlap.get(key, ())),
        **_verification(graph, projection, unit),
        "audit": {
            "editable_paths": list(unit.modules),
            "rule": "any file touched outside editable_paths is a write this "
            "unit never declared, and is almost always a dependency nobody "
            "declared. Files inside it may be shared with the units named in "
            "`overlap`, which is why those must not be worked at the same "
            "time -- but each of them declares the file too, so a write here "
            "is still within this unit's own write set",
        },
    }


# -- spec to code -----------------------------------------------------------


def place_entries(
    store: ProjectStore,
    project: str,
    slice_name: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict:
    """Andrey 12-24: put live B/A/S entries that landed in NO slice into an
    existing one. Membership is a set, so nothing is renumbered or
    superseded. Never moves an owned entry -- that is split_slice -- and, like
    a split, is gated on the prospective manifest before anything is written."""
    raw = body.get("entries")
    if not isinstance(raw, list) or not raw:
        raise ServiceError("'entries' must be a non-empty list of identifiers to place")
    ids = set(_parse_ids(raw, "entries"))
    manifest = store.load_manifest(project)
    if slice_name not in manifest.slices:
        raise ServiceError(
            f"unknown slice {slice_name!r}. Known: "
            + (", ".join(sorted(manifest.slices)) or "none")
        )
    graph = store.load_graph(project)
    for ident in sorted(ids, key=sort_key):
        if ident.layer in (INTENT, TEST):
            raise ServiceError(
                f"{ident} takes no slice: intent sits above slicing, and a test "
                "follows the slice of the spec it derives from"
            )
        if ident not in graph:
            raise ServiceError(f"{ident} is not a live entry -- only a live entry is placed")
        owner = manifest.slice_of(ident)
        if owner is not None:
            raise ServiceError(
                f"{ident} is already in slice {owner!r} -- an entry belongs to exactly "
                "one slice; moving an owned entry is split_slice, never a placement"
            )

    before = {(f.kind, f.slice) for f in slice_gates(manifest, graph)}
    prospective = Manifest.from_json(manifest.to_json())
    prospective.slices[slice_name].members |= ids
    conflicts = [f for f in slice_gates(prospective, graph) if (f.kind, f.slice) not in before]
    if conflicts:
        return {
            "project": project,
            "slice": slice_name,
            "placed": False,
            "reason": "the placement would break the slice structure",
            "slice_findings": [
                {"kind": f.kind, "slice": f.slice, "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
                for f in conflicts
            ],
        }

    store.place_in_slice(project, slice_name, ids)
    refs = sorted((str(i) for i in ids), key=lambda x: sort_key(parse(x)))
    if events is not None:
        events.record(lc.SLICING, project, now_fn, refs=refs, slice=slice_name,
                      note=body.get("note", ""))
    return {"project": project, "slice": slice_name, "placed": True, "entries": refs}


def split_slice(
    store: ProjectStore,
    project: str,
    source: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict:
    """Move part of a slice out into a NEW slice.

    The only correction available to a cut that turned out too coarse, and
    the reason it is the only one is that merging destroys identifier
    locality -- so a target that already exists is refused, and there is
    deliberately no API in the other direction.

    Nothing is renumbered. Identifiers encode layer and creation order and
    never slice, which is exactly what makes this cheap: membership moves,
    every identifier stays, and every historical reference still resolves.

    Gated before it is written rather than after. A split changes the
    projected slice-dependency graph -- two halves that referred to each
    other inside one slice become two slices referring to each other -- so
    it can produce a cycle that did not exist a moment earlier. Discovering
    that afterwards would mean the manifest is already broken and the repair
    is a merge, which is the one thing that cannot be done.
    """
    into = body.get("into")
    if not isinstance(into, str) or not into.strip():
        raise ServiceError(
            "'into' is required -- the name of the new slice to split into"
        )
    into = into.strip()
    raw = body.get("members")
    if not isinstance(raw, list) or not raw:
        raise ServiceError(
            "'members' must be a non-empty list of identifiers to move out"
        )
    moving = set(_parse_ids(raw, "members"))

    manifest = store.load_manifest(project)
    if source not in manifest.slices:
        raise ServiceError(
            f"unknown slice {source!r}. Known: "
            + (", ".join(sorted(manifest.slices)) or "none")
        )
    if into in manifest.slices:
        raise ServiceError(
            f"slice {into!r} already exists -- slices split, never merge. "
            "Merging destroys identifier locality, so the operation does not "
            "exist in either direction"
        )
    held = manifest.slices[source].members
    stray = moving - held
    if stray:
        raise ServiceError(
            f"{', '.join(sorted(str(i) for i in stray))} "
            f"{'is' if len(stray) == 1 else 'are'} not in slice {source!r} -- "
            "a split takes entries out of one slice, and an entry belongs to "
            "exactly one"
        )

    graph = store.load_graph(project)
    before = {(f.kind, f.slice) for f in slice_gates(manifest, graph)}
    edges_before = {
        (f.kind, str(f.id))
        for f in module_gates(manifest, graph)
    }
    prospective = Manifest.from_json(manifest.to_json())
    prospective.slices[source].members -= moving
    prospective.slices[into] = Slice(name=into, members=set(moving))
    conflicts = [
        f for f in slice_gates(prospective, graph) if (f.kind, f.slice) not in before
    ]
    if conflicts:
        return {
            "project": project,
            "source": source,
            "into": into,
            "split": False,
            "reason": "the split would break the slice structure",
            "slice_findings": [
                {"kind": f.kind, "slice": f.slice, "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
                for f in conflicts
            ],
        }

    try:
        store.split_slice(project, source, into, moving)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc

    after = store.load_manifest(project)
    if events is not None:
        events.record(
            lc.SLICING,
            project,
            now_fn,
            refs=sorted(str(i) for i in moving),
            source=source,
            into=into,
            note=body.get("note", ""),
        )
    return {
        "project": project,
        "source": source,
        "into": into,
        "split": True,
        "moved": sorted(str(i) for i in moving),
        "remaining": sorted(str(i) for i in after.slices[source].members),
        # Allowed, and reported: a split can hand one file to two slices
        # (split_ownership), and the fix can only be written after the split.
        "made_unsound": [
            {"kind": f.kind, "id": str(f.id), "detail": f.detail, "remedy": remedy(f.kind, f.detail)}
            for f in module_gates(after, graph)
            if (f.kind, str(f.id)) not in edges_before
        ],
    }


TOKEN_ENV = "MU_SPEC_GITHUB_TOKEN"

# The pace between writes is `github.DEFAULT_PACE`, and it is set there rather
# than passed from here: the rate limit is GitHub's, so the policy for it
# belongs in the module that talks to GitHub. What matters at this level is the
# consequence -- 358 paced writes is about six minutes, so an emission is a job
# and not a request, and the route must not hold a connection open for it.


def _was(graph: Graph, identifier: Identifier) -> list[str]:
    """The ids `identifier` superseded, nearest first."""
    chain: list[Identifier] = []
    entry = graph.get(identifier)
    previous = entry.supersedes if entry is not None else None
    while previous is not None and previous not in chain:
        chain.append(previous)
        old = graph.get(previous)
        previous = old.supersedes if old is not None else None
    return [str(p) for p in chain]


def _renamed(graph: Graph) -> dict[str, tuple[str, ...]]:
    """Unit key -> the unit keys its anchor superseded, nearest first.

    Only for a project keyed by live anchor (DARK), where superseding an anchor
    renamed its unit: a dependent's `blocked_by_was` names the blocker's old
    keys, because a touched issue's block may still carry one. Its tickets
    must keep rendering byte for byte, or every one would read as changed."""
    out: dict[str, tuple[str, ...]] = {}
    for entry in graph.entries():
        chain = [parse(p) for p in _was(graph, entry.id)]
        for tests in (False, True):
            if chain:
                out[units.unit_key(entry.id, tests)] = tuple(
                    units.unit_key(p, tests) for p in chain)
    return out


def _retired_map(graph: Graph) -> dict[str, str | None]:
    """Every superseded id -> the live end of its supersession chain, or None
    when the chain ends in no live entry (a dead end)."""
    out: dict[str, str | None] = {}
    for old in graph.superseded():
        end = live_successor(graph, old)
        out[str(old)] = str(end) if end in graph else None
    return out


def _retired_citations(graph: Graph, keys, fetch, existing, retired=None) -> list[dict]:
    """The dead ends a rendered ticket cites: a retired id with no live
    successor to rewrite it to (M27, D3 ruling (b): refused). Every other
    retired citation is rewritten by the renderer. A key that cannot be
    rendered is skipped here; the press reports it against its own unit."""
    retired = _retired_map(graph) if retired is None else retired
    out: list[dict] = []
    for key in keys:
        try:
            ticket = render_ticket(fetch(key), existing=existing, retired=retired)
        except (ServiceError, ValueError, KeyError):
            continue
        for cited, where in ticket.cites:
            if cited in retired and retired[cited] is None:
                out.append({"key": key, "retired": cited, "successor": None, "in": where})
    return out


def _retired_refusal(project: str, repo, cut_seq, refused: list[dict]) -> dict:
    return {
        "emitted": False,
        "project": project,
        "repo": repo,
        "cut_seq": cut_seq,
        "reason": "a ticket would name a superseded entry with no live successor, "
        "so nothing was written: " + "; ".join(
            f"{r['key']} cites {r['retired']} (in {r['in']})" for r in refused)
        + ". Amend the citing entry, take a cut, and press again.",
        "refused": refused,
    }


def emission_refusal(store: ProjectStore, project: str) -> dict | None:
    """The refusals a route answers 400 before it starts a job: a dead-end
    citation, and work units whose own edges loop. Anything else that stops a
    press is the press's to report."""
    manifest = store.load_manifest(project)
    cut = units.current_cut(store.units_path(project))
    if cut is None:
        return None
    graph = store.load_graph(project)
    try:
        live, _ = emitting.standing(store.emissions_path(project), manifest.repo or "")
    except emitting.EmissionError:
        live = {}
    refused = _retired_citations(graph, [u.key for u in cut.units],
                                 _work_units(store, project), emitting.completed(live))
    if refused:
        return _retired_refusal(project, manifest.repo, cut.seq, refused)
    # A loop through the units' own edges -- the guard; gates make it
    # impossible. A loop through merge orders never refuses: the press drops
    # and reports those orders (M31, ratified 2026-10-24).
    cycle = emitting.merge_cycle({k: tuple(v) for k, v in cut.edges.items()}, {})
    if cycle:
        return {**emitting.cycle_refusal(cycle), "project": project,
                "repo": manifest.repo, "cut_seq": cut.seq}
    return None


def emit_tickets(
    store: ProjectStore,
    project: str,
    client=None,
    now_fn: Callable[[], float] = time.time,
    on_progress: Callable[[dict], None] | None = None,
    body: dict | None = None,
    *,
    create: bool = True,
) -> dict:
    """Make the tracker say what the current cut says (docs/TICKETS.md).

    `create=False` is the delegated press (M33): horizon zero, so it edits,
    follows up and withdraws but never opens a unit with no issue yet. Not
    reachable from the person's route, whose `waves` still refuses below 1.

    Creates issues for new units within the horizon -- `body.waves`, the
    number of waves still holding an unshipped unit; omitted means all --
    edits untouched issues whose content changed, withdraws untouched issues
    whose unit left the cut, and reports everything touched.

    A person triggers this. Never a schedule and never a session: several
    hundred issues appearing on a repository is not something to decide on
    somebody's behalf, which is why the route is withheld from the tool
    manifest exactly as `cut_units` is.

    Four ways to refuse, and all four are answers rather than exceptions --
    absence is normal everywhere in this unit except the emission log itself:

    - **no repo.** Nothing names where the tickets would go.
    - **no token.** It is unit config rather than project metadata, so the
      reason has to name the variable; there is nothing in the project to look
      at.
    - **no cut.** A cut is the deliberate decision that work goes out from this
      shape. Without one, nothing here was chosen.
    - **drift.** The unit list comes from the cut and the bodies come from the
      live graph. When those disagree, emitting would ship a shape nobody cut,
      and silently preferring either side would be this unit deciding
      something. The drift comes back attached, because the fix is either a
      fresh cut or an undone change and only a person can say which.
    """
    manifest = store.load_manifest(project)
    if not manifest.repo:
        return {
            "emitted": False,
            "project": project,
            "reason": "no repo is configured for this project, so there is "
            "nowhere to create issues. Set one first.",
        }

    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        return {
            "emitted": False,
            "project": project,
            "repo": manifest.repo,
            "reason": f"no GitHub token: set {TOKEN_ENV} in this unit's "
            "environment. It is unit config rather than project metadata, "
            "because it is not project-specific and a secret does not belong "
            "in a file that is read, diffed and shown on a dashboard.",
        }

    cut = units.current_cut(store.units_path(project))
    if cut is None:
        return {
            "emitted": False,
            "project": project,
            "repo": manifest.repo,
            "reason": "no cut has been taken, so no work has been decided to "
            "go out. Take a cut first.",
        }

    graph = store.load_graph(project)
    lineage = _lineage(store, project)
    live = _project(store, project, manifest, graph, lineage)
    drift = units.drift(cut, live)
    if drift["changed"] or drift["edges_changed"]:
        return {
            "emitted": False,
            "project": project,
            "repo": manifest.repo,
            "cut_seq": cut.seq,
            "reason": f"the graph has moved since cut {cut.seq}, so emitting "
            "it would ship work units that are no longer what the project "
            "says. Take a fresh cut, or undo the change.",
            "drift": drift,
        }

    # Dependency order, so issue numbers ascend with the build order and a test
    # unit sits immediately above the work it precedes. Correctness does not
    # need it -- the second pass wires whatever exists -- legibility does.
    schedule = units.wave_view(list(cut.units), cut.edges)
    order = [key for wave in schedule.waves for key in wave]
    order += [key for key in schedule.unschedulable if key not in set(order)]

    raw = (body or {}).get("waves")
    horizon = None
    if raw == "shipped":
        horizon = "shipped"
    elif raw is not None:
        try:
            horizon = int(raw)
        except (TypeError, ValueError):
            horizon = -1
        if horizon < 1:
            return {
                "emitted": False,
                "project": project,
                "repo": manifest.repo,
                "reason": f"'waves' must be a whole number of at least 1, or \"shipped\" for only the waves already out, not {raw!r}",
            }
    if not create:
        horizon = 0
    # One unit (M30): the probe before a full batch.
    only = (body or {}).get("unit")
    if only is not None and (not isinstance(only, str) or not only.strip()):
        return {
            "emitted": False,
            "project": project,
            "repo": manifest.repo,
            "reason": f"'unit' must be one work unit's key, not {only!r}",
        }
    only = units.canonical_key(only.strip()) if only else None

    # Every ticket rendered before anything is written (M27). A retired
    # citation is rewritten to its live successor; one with no live successor
    # refuses the whole press. Provenance lines are stripped first, and unit
    # keys are names, not citations.
    fetch = _work_units(store, project)
    retired = _retired_map(graph)
    refused = _retired_citations(
        graph, order, fetch,
        emitting.completed(emitting.standing(store.emissions_path(project),
                                             manifest.repo)[0]), retired)
    if refused:
        return _retired_refusal(project, manifest.repo, cut.seq, refused)

    if client is None:
        client = github.GitHub(token)

    # Labels need push access, and without it GitHub drops every one silently
    # (M30, DARK m1109-5): the consumer then ingests nothing. Asked before any
    # write; a read that fails says nothing, and the create's own response is
    # checked anyway.
    if hasattr(client, "can_label"):
        try:
            can = client.can_label(manifest.repo)
        except github.GitHubError:
            can = None
        if can is False:
            return {
                "emitted": False,
                "project": project,
                "repo": manifest.repo,
                "cut_seq": cut.seq,
                "reason": f"the token has no push access to {manifest.repo}, so GitHub "
                "would create every issue and silently drop its labels -- the consumer "
                "admits by label and would ingest nothing. Use a token with push access.",
            }

    result = emitting.emit(
        log_path=store.emissions_path(project),
        repo=manifest.repo,
        cut_seq=cut.seq,
        order=order,
        edges={k: tuple(v) for k, v in cut.edges.items()},
        fetch=fetch,
        client=client,
        now_fn=now_fn,
        labels=manifest.labels,
        on_progress=on_progress,
        waves=[list(w) for w in schedule.waves],
        horizon=horizon,
        pickup=manifest.pickup,
        project=project,
        retired=retired,
        lineage=lineage,
        uses=units.test_uses(cut.units, graph),
        only=only,
    )
    result["project"] = project
    if result.get("emitted"):
        result.update(ship_test_gaps(manifest, graph, live))
    return result


def ship_test_gaps(manifest: Manifest, graph: Graph, live: units.Projection | None = None) -> dict:
    """What a Ship would leave without a test unit to write it (10-28):
    `unassigned_tests`, live T entries no test module declares (so in no -T
    unit's contract), and `undeclared_test_paths`, files a T names that no
    module declares (so no write set can create them). Reported on a
    person's press, refused on a delegated one (`tests_assigned`)."""
    live = live or units.project(manifest, graph)
    return {
        "unassigned_tests": [str(i) for i in live.unimplemented_tests],
        "undeclared_test_paths": [
            {"t": str(i), "path": path}
            for i, paths in sorted(t_path_gaps(manifest, graph).items(),
                                   key=lambda kv: sort_key(kv[0]))
            for path in paths
        ],
    }


# The run's counters, as `emit.Run` holds them -- how far a run got before it
# raised, when there is no result to read counts from.
_RUN_COUNTS = ("total", "processed", "created", "skipped", "failed", "wired",
               "unwired", "edited", "withdrawn", "touched")


def record_ship_finish(
    events: Lifecycle | None,
    project: str,
    now_fn: Callable[[], float],
    *,
    run_id: str | None,
    cut_seq: int | None,
    result: dict | None,
    error: str | None = None,
    progress: dict | None = None,
) -> None:
    """The one durable event a finished Ship press leaves (Andrey, 10-25).

    `tickets_emitted` when it emitted; `ship_failed` when it raised (`error`)
    or refused (`reason`). Both carry `run_id`, the id the 202 answered with,
    so a caller can join the two -- the run's own status is in memory and a
    restart erases it, and without this a refused press left no trace at all.
    `cut_seq` is the result's when it names one, else the cut the press read.
    """
    if events is None:
        return
    result = result or {}
    cut_seq = result.get("cut_seq", cut_seq)
    if not error and result.get("emitted"):
        events.record(lc.TICKETS_EMITTED, project, now_fn, repo=result.get("repo"),
                      cut_seq=cut_seq, run_id=run_id, **result.get("counts", {}))
        return
    counts = result.get("counts") or {
        k: progress[k] for k in _RUN_COUNTS if (progress or {}).get(k) is not None}
    outcome = {"error": error} if error else {"reason": result.get("reason")}
    events.record(lc.SHIP_FAILED, project, now_fn, run_id=run_id, cut_seq=cut_seq,
                  **counts, **outcome)


def check_ship_access(store: ProjectStore, project: str, client=None) -> dict:
    """Before a Ship: is the token live, and can it write to this project's
    repository? Asked of GitHub now (Andrey, 11-22). `token` in get_emission
    only says one is set, and a revoked or read-only one failed mid-run, with
    some issues already created.

    Read-only, and never refuses anything itself: the page asks before a
    press, and a person decides. Write access is the bar because every issue
    carries labels, and setting labels needs push. Unreachable GitHub is a
    failed check, never an exception."""
    repo = store.load_manifest(project).repo
    out = {"project": project, "repo": repo, "token": bool(os.environ.get(TOKEN_ENV, "").strip()),
           "identity": None, "push": None, "ok": False, "reason": ""}
    if not out["token"]:
        return {**out, "reason": f"No GitHub token is set ({TOKEN_ENV} in the unit's environment)."}
    if not repo:
        return {**out, "reason": "No repository is set for this project."}
    if client is None:
        return {**out, "reason": "No GitHub client is available to check the token."}
    try:
        out["identity"] = client.verify_token()
    except github.GitHubError as exc:
        why = ("GitHub does not accept the token (401): it is expired, revoked or mistyped."
               if exc.status == 401 else f"GitHub could not confirm the token: {exc} ({exc.status}).")
        return {**out, "reason": why}
    except Exception as exc:  # noqa: BLE001 -- degrade, never raise, per the standard
        return {**out, "reason": f"Could not reach GitHub to check the token: {exc}"}
    who = out["identity"].get("login") or "the token's account"
    try:
        out["push"] = client.can_label(repo)
    except github.GitHubError as exc:
        why = (f"{who} cannot see {repo}: it does not exist or the token has no access to it."
               if exc.status == 404 else f"GitHub refused to show {repo} to {who}: {exc} ({exc.status}).")
        return {**out, "reason": why}
    except Exception as exc:  # noqa: BLE001
        return {**out, "reason": f"Could not reach GitHub to check {repo}: {exc}"}
    if out["push"] is False:
        return {**out, "reason": f"{who} can read {repo} but not write to it; issues carry labels, which need write access."}
    note = "" if out["push"] else f"GitHub did not report {who}'s permissions on {repo}; the token is live."
    return {**out, "ok": True, "reason": note}


def emission_identity(token: str, client=None) -> dict | None:
    """Who the issues will be authored by, or None if it cannot be determined.

    Degrades to None like every other optional read in this unit: an
    unreachable GitHub must not make the Ship panel unrenderable. None means
    "not known", never "nobody" -- a consumer authorizing on the author should
    read it that way.
    """
    if not token or client is None:
        # No client, no lookup. This module never constructs one: the process
        # that serves HTTP supplies it, so nothing in the suite can open a
        # socket to answer who a token belongs to. Four tests were doing
        # exactly that -- real 401s to api.github.com, visible only as the
        # suite doubling in wall time.
        return None
    try:
        who = client.whoami()
    except Exception:  # noqa: BLE001 -- degrade, never raise, per the standard
        return None
    return who if who.get("login") else None


def rollback_tickets(
    store: ProjectStore,
    project: str,
    body: dict | None = None,
    *,
    client=None,
    now_fn: Callable[[], float] = time.time,
    on_progress: Callable[[dict], None] | None = None,
    events=None,
) -> dict:
    """Withdraw the issues one cut put on the tracker.

    The inverse of `emit_tickets`, and deliberately shaped the same way: a
    person triggers it, the set comes from this unit's own emission log, and
    nothing is decided here. It closes what it created and records that it
    did.

    Which cut, and why it is not always the current one: `cut_seq` may be
    given in the body, because the reason to withdraw a batch is usually that
    the specification has already moved on -- and once it has moved, a fresh
    cut has been taken and the current `cut_seq` is no longer the one whose
    issues are wrong. Defaulting to the current cut and offering no way to
    name another would make the operation useless in exactly the case it
    exists for.
    """
    body = body or {}
    manifest = store.load_manifest(project)
    if not manifest.repo:
        return {
            "rolled_back": False,
            "project": project,
            "reason": "no repo is configured for this project, so there is "
            "nothing to withdraw from.",
        }

    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        return {
            "rolled_back": False,
            "project": project,
            "repo": manifest.repo,
            "reason": f"no GitHub token: set {TOKEN_ENV} in this unit's "
            "environment. Closing an issue is a write like creating one.",
        }

    raw = body.get("cut_seq")
    if raw is None:
        cut = units.current_cut(store.units_path(project))
        if cut is None:
            return {
                "rolled_back": False,
                "project": project,
                "repo": manifest.repo,
                "reason": "no cut has been taken, and no cut_seq was given, "
                "so there is nothing to name as the batch to withdraw.",
            }
        cut_seq = cut.seq
    else:
        try:
            cut_seq = int(raw)
        except (TypeError, ValueError):
            return {
                "rolled_back": False,
                "project": project,
                "repo": manifest.repo,
                "reason": f"{raw!r} is not a cut sequence number",
            }

    if client is None:
        client = github.GitHub(token)

    result = emitting.rollback(
        log_path=store.emissions_path(project),
        repo=manifest.repo,
        cut_seq=cut_seq,
        client=client,
        now_fn=now_fn,
        on_progress=on_progress,
        pickup=manifest.pickup,
    )
    result["project"] = project
    if events is not None and result.get("rolled_back"):
        events.record(
            lc.TICKETS_ROLLED_BACK,
            project,
            now_fn,
            repo=manifest.repo,
            cut_seq=cut_seq,
            **result["counts"],
        )
    return result


# -- delegated Ship (M33, D2) ----------------------------------------------
#
# The one exception to "every write is a person's press": a standing grant
# under which an agent may cut and Ship, checked here mechanically. The grant
# itself is a person's (withheld from /tools); using it is an agent's.

_PERSON_LAYERS = (INTENT, BEHAVIOUR, ARCHITECTURE)


def get_test_rules(store: ProjectStore, project: str) -> dict:
    current = store.load_manifest(project).test_rules or {}
    return {"project": project, "test_rules": {**_RULE_DEFAULTS, **current}}


_RULE_DEFAULTS = {"harness": False, "acceptance": False}

# Forge's C writes its frozen, generated S-level tests here (forge 12-27); a
# module map declaring a path under it would hand that file to a unit.
BUILD_TESTS_PREFIX = "tests/forge/"


def get_acceptance_context(store: ProjectStore, project: str, ident: str | None,
                           harness: str | None = None) -> dict:
    """An acceptance author's read for one B (PU e4755074, Q8.2). T1 on
    arcanum: blind authors given the B subtree passed 2-4 of 8; given the
    harness and the answer-shape S it reads, 8 of 9. Mechanical: the B, its
    depends_on, the harness S by name, and what that harness depends on or
    mentions, one hop."""
    try:
        b = parse(str(ident or ""))
    except InvalidIdentifier:
        raise ServiceError("'id' must be a behaviour entry, e.g. B-12")
    graph = store.load_graph(project)
    found = graph.get(b)
    if b.layer != BEHAVIOUR or found is None:
        raise ServiceError(f"{ident} is not a behaviour entry")
    if graph.superseded_by(b) is not None:
        head = live_successor(graph, b)
        raise ServiceError(f"{b} is retired" + (
            f"; its live successor is {head} -- ask for that" if head in graph
            else " and has no live successor"))
    tests = [graph.get(t) for t in graph.children(b) if t.layer == TEST]
    names = [harness] if harness else sorted(
        {n for t in tests if (n := bodies.harness_named(t.body)) and n != "none"})
    declaring = {n: [e for e in graph.entries() if e.id.layer == SPEC
                     and n in bodies.harness_declared(e.body)] for n in names}
    held = sorted({e.id for es in declaring.values() for e in es}, key=sort_key)
    reads: set[Identifier] = set()
    for i in held:
        e = graph.get(i)
        reads.update(e.depends_on)
        for m in bodies.parse(e.body or "", SPEC).id_mentions:
            try:
                reads.add(parse(m))
            except InvalidIdentifier:
                pass
    live = lambda ids: [_entry_view(graph.get(i), full=True) for i in sorted(ids, key=sort_key)
                        if graph.get(i) is not None and graph.superseded_by(i) is None]
    return {
        "project": project,
        "behaviour": _entry_view(found, full=True),
        "depends_on": live(found.depends_on),
        "harness": live(held),
        "harness_reads": live(i for i in reads if i not in held and i.layer == SPEC),
        "scenarios": sorted((str(t.id) for t in tests), key=lambda s: sort_key(parse(s))),
        "unresolved": [n for n, es in declaring.items() if not es],
    }


def set_test_rules(store: ProjectStore, project: str, body: dict,
                   now_fn: Callable[[], float] = time.time, actor: str = "unknown") -> dict:
    """Turn the project's rules for new test entries on or off (Andrey
    12-27, PU e1cef87b; `acceptance` PU e4755074). A person's decision:
    /actions, never /tools, so no agent can lift the rule it is held to. Each
    switch is optional; one not given keeps its value."""
    given = {k: body[k] for k in _RULE_DEFAULTS if k in body}
    if not given:
        raise ServiceError(f"give at least one of {sorted(_RULE_DEFAULTS)}")
    for k, v in given.items():
        if not isinstance(v, bool):
            raise ServiceError(f"'{k}' must be true or false")
    current = store.load_manifest(project).test_rules or {}
    note = body.get("note") if isinstance(body.get("note"), str) else ""
    stored = store.set_test_rules(project, {
        **_RULE_DEFAULTS, **{k: current[k] for k in _RULE_DEFAULTS if k in current}, **given,
        "note": note, "actor": actor, "at": now_fn()})
    return {"project": project, "test_rules": stored}


def get_delegation(store: ProjectStore, project: str) -> dict:
    current = store.load_manifest(project).delegation or {"enabled": False}
    return {"project": project, "delegation": current}


def set_delegation(
    store: ProjectStore,
    project: str,
    body: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
    actor: str = "unknown",
) -> dict:
    """Grant or revoke delegation. A person's decision: the route is in
    /actions and never in /tools, so no agent is offered granting itself."""
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        raise ServiceError("'enabled' must be true or false")
    note = body.get("note") if isinstance(body.get("note"), str) else ""
    stored = store.set_delegation(project, {
        "enabled": enabled, "note": note, "actor": actor, "at": now_fn()})
    if events is not None:
        events.record(lc.DELEGATION, project, now_fn,
                      enabled=enabled, note=note, actor=actor)
    return {"project": project, "delegation": stored}


def auto_ship_conditions(store: ProjectStore, project: str, busy: bool = False) -> dict:
    """Every condition D2 names, evaluated against the graph and this unit's
    own records -- no tracker read, no write. `failed` lists the ones that do
    not hold; empty means an agent may cut and Ship.

    The base is the cut the latest press shipped, not merely the latest cut:
    a cut a person took and chose not to ship is part of what the agent would
    be shipping, so its changes are held to the same conditions.
    """
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    delegation = manifest.delegation or {}
    token = bool(os.environ.get(TOKEN_ENV, "").strip())
    lineage = _lineage(store, project)
    live = _project(store, project, manifest, graph, lineage)
    try:
        standing, _ = emitting.standing(store.emissions_path(project), manifest.repo or "")
        history = [e for e in emitting.read_emissions(store.emissions_path(project))
                   if e.repo == manifest.repo]
    except emitting.EmissionError:
        standing, history = {}, []
    cuts = {c.seq: c for c in units.read_cuts(store.units_path(project))}
    base = cuts.get(history[-1].cut_seq) if history else None

    conditions: dict[str, dict] = {}
    conditions["delegation"] = {"ok": delegation.get("enabled") is True,
                                "granted_by": delegation.get("actor")}
    conditions["ready"] = {"ok": bool(manifest.repo) and token and not busy,
                           "repo": manifest.repo, "token": token, "idle": not busy}

    # (1) every gate: sound, modules to cut, and nothing Ship would refuse.
    gates = _gate_report(graph, manifest)
    dead_ends = (_retired_citations(graph, [u.key for u in live.units],
                                    _work_units(store, project), emitting.completed(standing))
                 if gates["sound"] else [])
    cycle = emitting.merge_cycle({k: tuple(v) for k, v in live.edges.items()}, {})
    # ponytail: dead blockers read from the record, not the tracker; the press
    # still checks the tracker afterwards and reports `dead`.
    dead_blockers = [
        {"key": key, "blocker": blocker}
        for key in sorted(live.edges) if key in standing and not standing[key].get("settled")
        for blocker in live.edges[key]
        if blocker not in standing
        or (standing[blocker].get("settled") or {}).get("state_reason") == "not_planned"
    ]
    unassigned = _unassigned(manifest, graph)
    conditions["gates"] = {
        "ok": gates["sound"] and bool(manifest.modules) and not unassigned and not dead_ends
        and not cycle and not dead_blockers,
        "sound": gates["sound"], "modules": bool(manifest.modules), "unassigned": unassigned,
        "dead_ends": dead_ends, "cycle": cycle, "dead_blockers": dead_blockers,
    }

    # (2) S/T only since the shipped cut: no I, B or A entry added or superseded.
    if base is None:
        conditions["st_only"] = {"ok": False, "base_cut": None,
                                 "reason": "nothing has been shipped, so there is no cut to compare with"}
    elif base.marks is None:
        conditions["st_only"] = {"ok": False, "base_cut": base.seq,
                                 "reason": f"cut {base.seq} predates the per-layer marks a "
                                 "delegated Ship compares against; a person's cut and Ship set one"}
    else:
        changed = {layer: [str(i) for i in spec_diff(graph, base.marks.get(layer, 0), layer).changed]
                   for layer in _PERSON_LAYERS}
        changed = {k: v for k, v in changed.items() if v}
        conditions["st_only"] = {"ok": not changed, "base_cut": base.seq, "changed": changed}

    # (3) every unit the change touches already has an issue.
    touched: set[str] = set()
    if base is not None:
        moved = units.drift(base, live)
        touched = {k for group in moved["changed"] for k in group["was"] + group["now"]}
        touched |= {k for k in set(base.edges) | set(live.edges)
                    if tuple(base.edges.get(k, ())) != tuple(live.edges.get(k, ()))}
    unshipped = sorted(k for k in touched if k not in standing)
    conditions["shipped"] = {"ok": base is not None and not unshipped,
                             "touched": sorted(touched), "unshipped": unshipped}

    # (4) every live T has a test unit to carry it, and every file a T names
    # is one a write set can create (10-28). A guard on this press only.
    gaps = ship_test_gaps(manifest, graph, live)
    conditions["tests_assigned"] = {
        "ok": not gaps["unassigned_tests"] and not gaps["undeclared_test_paths"], **gaps}

    failed = [name for name, c in conditions.items() if not c["ok"]]
    out = {"project": project, "allowed": not failed, "failed": failed,
           "base_cut": base.seq if base else None, "conditions": conditions}
    if failed:
        out["reason"] = ("refused, nothing was written: "
                         + ", ".join(failed) + " did not hold. "
                         "Anything outside the delegation is a person's press.")
    return out


def auto_ship_cut(
    store: ProjectStore,
    project: str,
    body: dict,
    check: dict,
    events: Lifecycle | None = None,
    now_fn: Callable[[], float] = time.time,
    actor: str = "unknown",
) -> dict:
    """The cut half of a delegated Ship, once `check` allowed it: the person's
    `cut_units`, then the `auto_ship` event naming the actor and conditions."""
    note = body.get("note") if isinstance(body.get("note"), str) else ""
    cut = cut_units(store, project, {"note": note or f"auto_ship by {actor}"}, events, now_fn)
    if cut.get("cut") and events is not None:
        events.record(lc.AUTO_SHIP, project, now_fn, actor=actor, note=note,
                      cut_seq=cut["seq"], base_cut=check["base_cut"],
                      conditions=check["conditions"])
    return cut


JOURNAL_TAIL = 20


def get_emission(
    store: ProjectStore, project: str, runs=None, identity_client=None,
    query: dict | None = None,
) -> dict:
    """How far an emission has got, and what earlier ones created.

    Two sources, because they answer different questions and only one of them
    survives a restart. A **run** is an activity held in this process: it has a
    phase and a progress count, and it is gone when the process is. The
    **emission log** is the durable record of what was actually created, and it
    is what `running: false` should be read against -- so a status of no run
    means "nothing in flight", never "nothing has happened".

    Counts rather than the whole log: a run of 144 units records 144 issues and
    214 orders, and nobody polling for progress wants that on every tick. The
    issues themselves live in the log and in the tracker.
    """
    snapshot = runs.status(project) if runs is not None else None
    try:
        history = emitting.read_emissions(store.emissions_path(project))
    except emitting.EmissionError as exc:
        # The one place absence is not normal. Reporting an unreadable log as
        # an empty one would invite a re-run that creates everything twice.
        raise ServiceError(str(exc)) from exc

    # Which units are ALREADY out, so a caller can say how many a run would
    # newly create. "144 work units" is not that number: a re-run of the same
    # cut creates none of them, and the difference is the whole question
    # somebody is asking before they press anything.
    #
    # Scoped to the current cut and repo exactly as the skip in `emit` is. A
    # unit emitted under an older cut is NOT skipped, so counting it here
    # would promise a smaller run than the one that happens.
    cut = units.current_cut(store.units_path(project))
    repo = store.load_manifest(project).repo
    already: dict[str, dict] = {}
    if cut is not None and repo:
        # The same function `emit` skips on, not a second copy of its rule.
        # These were two copies until a withdrawal made them disagree.
        already, _wired = emitting.standing(store.emissions_path(project), repo)

    # What a `shipped` press would create and hold, from the function the
    # press runs (M29) -- so the pane's held count is the press's. Skipped
    # while a run is in flight: that poll comes every second.
    shipped = None
    if cut is not None and not (snapshot and snapshot.get("phase") == "running"):
        keys = [u.key for u in cut.units]
        create = emitting.shipped_horizon(
            keys, {k: tuple(v) for k, v in cut.edges.items()}, already,
            units.test_uses(cut.units, store.load_graph(project)))
        shipped = {"create": sorted(create),
                   "held": sum(1 for k in keys if k not in already and k not in create)}

    manifest = store.load_manifest(project)
    # MS-68 (D19, D22): the journal's tail and the holds it says may still
    # sit on issues -- read from the journal, never GitHub. MS-83: the default
    # reply carries the last JOURNAL_TAIL rows and no record history; `all=true`
    # is the reply before the flip (the history, no tail).
    whole = str((query or {}).get("all", "")).lower() in ("1", "true", "yes")
    tailed: dict = {}
    raw_tail = (query or {}).get("tail")
    if raw_tail not in (None, "") or not whole:
        try:
            n = JOURNAL_TAIL if raw_tail in (None, "") else max(0, int(raw_tail))
        except (TypeError, ValueError) as exc:
            raise ServiceError("'tail' must be a whole number") from exc
        tailed = {"journal": emitting.journal_tail(store.emissions_path(project), n),
                  "holds": [{"number": h} for h in emitting.journal_holds(
                      store.emissions_path(project), manifest.repo or "")]}
    history_rows = {"emissions": [
        {"seq": e.seq, "at": e.at, "cut_seq": e.cut_seq, "repo": e.repo,
         "issues": len(e.issues), "wired": len(e.wired)}
        for e in history
    ]} if whole else {}
    return {
        **tailed,
        "project": project,
        "running": bool(snapshot and snapshot.get("phase") == "running"),
        **(snapshot or {}),
        "cut_seq": cut.seq if cut is not None else None,
        "already": already,
        "shipped": shipped,
        # What this press would leave without a test unit to write it. Shown,
        # never refused: a person may ship ahead of the tests.
        **ship_test_gaps(manifest, store.load_graph(project), None),
        # Whether a token exists. Never what it is, and there is no route that
        # returns one -- a secret on a page that is read, screenshotted and
        # rendered in somebody's browser has leaked whatever it protected.
        #
        # Worth reporting because it is the one precondition nothing else can
        # check: the token is this unit's environment rather than the project's
        # data, so a fresh deploy looks completely ready and refuses on the
        # press. A boolean turns the last unknown into a known one.
        "token": bool(os.environ.get(TOKEN_ENV, "").strip()),
        # Who every issue will be authored by. A boolean says a token exists;
        # this says whose it is, which is the question a consumer authorizing
        # on the issue author actually has to answer -- and the one that
        # breaks silently when a token is rotated to another account.
        "identity": emission_identity(
            os.environ.get(TOKEN_ENV, "").strip(), client=identity_client
        ),
        **history_rows,
    }


def get_repo(store: ProjectStore, project: str) -> dict:
    """Where this project's work units become tickets, if anywhere.

    `None` is a normal answer, not a fault: every project predates the field,
    and a project that never emits never needs one.
    """
    return {"project": project, "repo": store.load_manifest(project).repo}


def set_repo(store: ProjectStore, project: str, body: dict) -> dict:
    """Point this project at a repository, or clear it with `null`.

    Reports what was *stored* rather than echoing what was sent, because the
    two differ: a browser URL is reduced to `owner/name`, and a caller that
    assumes otherwise has no way to notice.
    """
    if "repo" not in body:
        raise ServiceError(
            "'repo' is required: 'owner/name', a github.com URL to take one "
            "from, or null to clear it"
        )
    value = body["repo"]
    if value is not None and not isinstance(value, str):
        raise ServiceError("'repo' must be a string, or null to clear it")
    try:
        return {"project": project, "repo": store.set_repo(project, value)}
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc


def get_labels(store: ProjectStore, project: str) -> dict:
    manifest = store.load_manifest(project)
    return {"project": project, "labels": list(manifest.labels),
            "pickup": list(manifest.pickup)}


def set_labels(store: ProjectStore, project: str, body: dict) -> dict:
    """Replace the labels added to every issue this project emits.

    Reports what was stored rather than echoing what was sent: duplicates are
    dropped and whitespace trimmed, and a caller assuming otherwise has no way
    to notice.
    """
    if "labels" not in body:
        raise ServiceError(
            "'labels' is required: a list of label names, or [] to clear them"
        )
    try:
        # `pickup` absent means unchanged: setting team labels must never
        # silently disarm the guard that keeps a picked-up issue unedited.
        store.set_labels(project, body["labels"], body.get("pickup"))
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    return get_labels(store, project)


def _is_identifier(text) -> bool:
    """Whether a recorded string names an entry. Both spellings, because a
    resolution written before the separator changed holds the old one."""
    try:
        parse(str(text))
    except InvalidIdentifier:
        return False
    return True


def declare_module(
    store: ProjectStore,
    project: str,
    body: dict,
    issues: IssueLog | None = None,
    now_fn: Callable[[], float] = lambda: 0.0,
    actor: str = "unknown",
    events: Lifecycle | None = None,
) -> dict:
    """Record which spec entries a module implements.

    The bottom layer's backlink. Code is not an entry in this graph, so this
    is the only thing tying a file to the reasoning that produced it --
    without it the graph stops at spec and the scheme is decorative.
    """
    batch = "modules" in body
    rows = body.get("modules") if batch else [body]
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ServiceError("'modules' must be a non-empty list of {path, implements}")
    pairs = []
    for row in rows:
        path = row.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ServiceError("'path' is required")
        if path.strip().replace("\\", "/").lstrip("./").startswith(BUILD_TESTS_PREFIX):
            raise ServiceError(
                f"'{path.strip()}' is under {BUILD_TESTS_PREFIX}, where the build writes the "
                "tests it generates from each S's Tests clause; no module map declares it")
        implements = row.get("implements")
        if implements is not None and not isinstance(implements, list):
            raise ServiceError("'implements' must be a list of spec identifiers")
        pairs.append((path.strip(), [str(i) for i in implements or []]))

    # D11 guard, checked before anything is written: a module run may close
    # only an issue whose target this call declares a file for.
    closes = body.get("closes_issue") or []
    if isinstance(closes, str):
        closes = [closes]
    declared = {i: p for p, ids in pairs for i in ids}
    for iid in closes:
        found = issues.get(iid) if issues is not None else None
        if found is None or found.project != project:
            raise ServiceError(f"closes_issue: {iid} is not an issue of project {project}")
        if found.status not in LIVE_ISSUE:
            raise ServiceError(f"closes_issue: {iid} is already {found.status}")
        if found.target not in declared:
            raise ServiceError(
                f"closes_issue: {iid} targets {found.target}, which this call "
                f"does not declare ({', '.join(sorted(declared)) or 'nothing'}) "
                "-- a module run closes only the issues its own files answer")

    try:
        store.set_modules(project, pairs)
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    for iid in closes:
        target = issues.get(iid).target
        close_issue(issues, iid, {"status": RESOLVED,
                                  "note": f"declared {declared[target]} implementing {target}"},
                    now_fn, actor, events)
    manifest = store.load_manifest(project)
    out = [{"path": p, "implements": sorted(str(i) for i in manifest.modules.get(p, set()))}
           for p, _ in pairs]
    reply = {"project": project, "modules": out} if batch else {"project": project, **out[0]}
    if closes:
        reply["closed"] = list(closes)
    return reply


def list_modules(store: ProjectStore, project: str) -> dict:
    """Every module backlink, and every relation that can be computed from
    it. Nothing here is stored beyond `path -> implements`.

    **`slices` is a list, most-represented first.** It used to be one value,
    picked as the slice of whichever identifier sorted first, and it was
    wrong twice over: null on every test module, because a test entry has no
    membership of its own; and an assertion on any module serving two
    slices, which real projects have. Ordering by weight lets a caller that
    needs a single value take the first without this unit having to claim
    one slice as fact -- and a tie stays a tie, which matters, because the
    worst straddler in the sample data is a dead four-four.

    **`covers` and `covered_by` are computed in both directions and stored in
    neither.** The relation already exists in the graph -- a test module's
    entries name the contracts they judge, and those contracts name the
    files implementing them -- so writing it down would be a second and a
    third copy of one fact. The integrity problem that then needs solving
    (no one-way links, no stale links, update both ends on every change) is
    not a hazard that storing the relation guards against; it is the cost of
    having stored it. Computed, a module's `implements` changing moves every
    view of it at once, because there is no second thing to update.

    **`unimplemented` is gone.** A spec entry with no module is exactly an
    entry in no work unit, which the projection already reports, and the
    name had stopped saying which of three different things it meant.
    """
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    resolved = units.entry_slices(manifest, graph)

    rows = []
    for path, ids in sorted(manifest.modules.items()):
        ordered = sorted(ids, key=sort_key)
        row = {
            "path": path,
            "implements": [str(i) for i in ordered],
            "slices": list(units.module_slices(manifest, graph, path, resolved)),
        }
        # Only the direction that means something for this kind of module.
        # A module implements spec entries or test entries and never both,
        # so the kind is already readable from `implements` and a `kind`
        # field would restate it.
        if ordered and ordered[0].layer == TEST:
            row["covers"] = list(units.covers(manifest, graph, path))
        else:
            row["covered_by"] = list(units.covered_by(manifest, graph, path))
        rows.append(row)

    return {
        "project": project,
        "modules": rows,
        # A scenario is written and no file implements it. It is in no work
        # unit, so it orders nothing and is not yet expected to pass.
        "unimplemented_tests": [
            str(e.id)
            for e in graph.entries()
            if e.id.layer == TEST and not manifest.implementers(e.id)
        ],
        # A contract nothing says how to falsify. The drawdown work list,
        # and the one report here with no other home.
        "untested": [str(i) for i in untested_ids(graph, acceptance_on(manifest))],
        # A test file judging a contract nobody built. Ordinary while tests
        # run ahead of the code -- which is the intended order -- and worth
        # seeing when it stops being temporary.
        "uncovered_tests": [
            r["path"] for r in rows if r.get("covers") == []
        ],
    }


def get_plan(store: ProjectStore, project: str, since: Any) -> dict:
    """The spec diff since a mark, resolved into a write set and a read set.

    `since` is the spec counter's value at the last plan -- everything
    numbered above it is new. Omit it for a first iteration, where the whole
    spec layer is the diff.

    Deliberately not a git diff. That would make code the source of truth:
    the planner would reason about what the code does rather than what the
    spec says it should, and the spec layer would be decorative within a few
    cycles.
    """
    try:
        mark = int(since) if since not in (None, "") else 0
    except (TypeError, ValueError) as exc:
        raise ServiceError("'since' must be a number") from exc

    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    gates = _gate_report(graph, manifest)
    if not gates["sound"]:
        return {
            "project": project,
            "since": mark,
            "issued": False,
            "reason": "graph is unsound -- planning from a broken chain "
            "produces code derived from a lie",
            "gates": gates,
        }
    result = plan(manifest, graph, spec_diff(graph, mark))
    return {
        "project": project,
        "since": mark,
        # Pass this back as `since` next time. The counter, not a timestamp:
        # identifiers are allocated in creation order and never reused, so
        # the mark means exactly one thing forever.
        "mark": manifest.allocation.get(SPEC, 0),
        "issued": True,
        **result,
    }


def audit_diff(store: ProjectStore, project: str, body: dict) -> dict:
    """Compare the files actually touched against the write set that was
    declared.

    Where a git diff belongs: afterwards, as evidence rather than as input.
    The caller runs git and passes the paths -- this unit never executes
    anything.
    """
    touched = body.get("touched")
    if not isinstance(touched, list):
        raise ServiceError("'touched' must be a list of file paths")
    editable = body.get("editable_paths")
    if editable is None:
        manifest = store.load_manifest(project)
        graph = store.load_graph(project)
        since = body.get("since", 0)
        try:
            mark = int(since) if since not in (None, "") else 0
        except (TypeError, ValueError) as exc:
            raise ServiceError("'since' must be a number") from exc
        editable = plan(manifest, graph, spec_diff(graph, mark))["audit"][
            "editable_paths"
        ]
    if not isinstance(editable, list):
        raise ServiceError("'editable_paths' must be a list of file paths")
    return {"project": project, **audit(touched, editable)}


GITHUB_REFRESH_S = 600  # MS-71 (ST): at most every 10 minutes unless forced


def refresh_github(store: ProjectStore, client, now_fn: Callable[[], float],
                   force: bool = False) -> dict:
    """POST /trigger (MS-71): one `open_issues` listing per project with a
    repo, stored with `checked_at`. Unreachable, no token, or no client: the
    last answer is kept, never cleared -- absence of an answer is not an
    empty repository. Read-only on GitHub."""
    if client is None and os.environ.get(TOKEN_ENV, "").strip():
        client = github.GitHub(os.environ[TOKEN_ENV].strip())
    out = {"refreshed": [], "kept": [], "fresh": []}
    now = now_fn()
    for project in store.list_projects():
        repo = store.load_manifest(project).repo
        if not repo:
            continue
        last = store.load_github_cache(project)
        if not force and last.get("repo") == repo and \
                now - float(last.get("checked_at") or 0) < GITHUB_REFRESH_S:
            out["fresh"].append(project)
            continue
        found = emitting._open_by_key(client, repo, project) if client is not None else None
        if found is None:
            out["kept"].append(project)
            continue
        store.save_github_cache(project, {
            "repo": repo, "checked_at": now,
            "open": {key: [{"number": int(i["number"]),
                            "labels": [str(l) for l in i.get("labels") or ()]}
                           for i in issues] for key, issues in sorted(found.items())},
        })
        out["refreshed"].append(project)
    return out


def _cached_sound(graph: Graph, manifest: Manifest) -> "bool | None":
    with _PER_GRAPH_LOCK:
        found = _BY_GRAPH.get(graph, {}).get(("gates", manifest.to_json()))
    return None if found is None else bool(found["sound"])


def unit_metrics(
    store: ProjectStore, inbox: Inbox, issues: IssueLog,
    now_fn: Callable[[], float] = time.time,
    warm: Callable | None = None,
) -> dict[str, Any]:
    """The `/stats` payload (MS-70): one already-processed row per project,
    plus the unit's size on disk. No text, no per-entry detail.

    No gate runs inline and nothing calls GitHub: the node polls this and its
    proxy gives up at 5s. Gates warm off the request path; the wave schedule
    lives at `unit_structure` (11-10).
    """
    all_issues = issues.list()
    return {
        "state_bytes": store.state_bytes(),
        "projects": project_rows(store, all_issues, now_fn(), warm),
        "open_issues": sum(1 for i in all_issues if i.status == OPEN),
    }


# gateway 12-28: under a spec batch /stats took 5.37 s through the proxy (5 s
# cap), so the deploy guard read "stats unreadable, assumed busy" and a deploy
# stalled. The heavy part (every project's rows, the store walk) is served
# from here; in_flight and git_sha stay live in the route.
# ponytail: one slot per store root, refreshed by one background thread.
STATS_TTL_S = 30.0
_stats_cache: dict[str, dict] = {}
_stats_lock = threading.Lock()


def cached_unit_metrics(store: ProjectStore, inbox: Inbox, issues: IssueLog,
                        now_fn: Callable[[], float] = time.time,
                        warm: Callable | None = None) -> dict[str, Any]:
    """`unit_metrics`, at most STATS_TTL_S old. A stale answer is served at
    once while one refresh runs in the background (`warm`); only the first
    call, or one with no background runner, computes inline. `stats_age_s`
    says how old the numbers are."""
    key = str(store.root())
    now = now_fn()

    def compute() -> dict:
        value = unit_metrics(store, inbox, issues, now_fn, warm)
        with _stats_lock:
            _stats_cache[key] = {"at": now_fn(), "value": value, "busy": False}
        return value

    with _stats_lock:
        slot = _stats_cache.get(key)
        fresh = slot is not None and now - slot["at"] < STATS_TTL_S
        refresh = slot is not None and not fresh and not slot["busy"] and warm is not None
        if refresh:
            slot["busy"] = True
    if slot is None or (not fresh and warm is None):
        return {**compute(), "stats_age_s": 0.0}
    if refresh:
        def run() -> None:
            try:
                compute()
            finally:
                with _stats_lock:
                    if key in _stats_cache:
                        _stats_cache[key]["busy"] = False
        warm(run)
    return {**slot["value"], "stats_age_s": round(now - slot["at"], 1)}


def project_rows(store: ProjectStore, all_issues, now: float,
                 warm: Callable | None = None) -> dict[str, dict]:
    """Per project: state, open issues, open work units, size (MS-70/74)."""
    rows: dict[str, dict] = {}
    for project in store.list_projects():
        manifest = store.load_manifest(project)
        graph = store.load_graph(project)
        opens = [i for i in all_issues if i.project == project and i.status == OPEN]
        files = store.file_stats(project)
        # The per-graph gate cache, never a gate run on the polled path: a
        # cold miss starts one (`warm`; inline when none is given) and this
        # poll says `checking` (cold gates were 0.84 s of 1.4 s on 9 projects).
        sound = _cached_sound(graph, manifest)
        if sound is None:
            (warm or (lambda fn: fn()))(lambda g=graph, m=manifest: _gate_report(g, m))
            sound = _cached_sound(graph, manifest)
        live = [e for e in graph.entries()]
        implemented = {i for ids in manifest.modules.values() for i in ids}
        unmodded = any(e.id.layer == SPEC and e.id not in implemented for e in live)
        # Shipping, from the emission record alone -- never GitHub (MS-70).
        try:
            standing, _ = emitting.standing(store.emissions_path(project), manifest.repo or "")
            history = [e for e in emitting.read_emissions(store.emissions_path(project))
                       if e.repo == manifest.repo]
        except emitting.EmissionError:
            standing, history = {}, []
        open_units = sum(1 for r in standing.values() if not r.get("settled"))
        # MS-71: GitHub's own answer, when the cache holds one for this repo.
        cache = store.load_github_cache(project)
        checked_at = None
        if cache.get("checked_at") is not None and cache.get("repo") == manifest.repo:
            open_units, checked_at = len(cache.get("open") or {}), cache["checked_at"]
        last_ship = max((e.at for e in history), default=None)
        changed = last_ship is None or (files["graph_write"] or 0) > last_ship
        if opens or sound is False or unmodded:
            state = "drafting"
        elif sound is None:
            state = "checking"
        elif not standing or changed:
            state = "ready"
        elif open_units:
            state = "implementing"
        else:
            state = "implemented"
        rows[project] = {
            "state": state,
            "open_issues": len(opens),
            "oldest_open_age": (now - min(i.at for i in opens)) if opens else None,
            # From the emission record until the GitHub cache (MS-71) lands.
            "open_work_units": open_units,
            "checked_at": checked_at,
            "last_write": files["last_write"],
            "sound": sound,
            "bytes": files["bytes"],
            "live_chars": sum(len(e.body) for e in live),
        }
    return rows


def unit_structure(store: ProjectStore) -> dict[str, Any]:
    """What left `/stats` on 11-10: every gate and a wave schedule on every
    project. Seconds on a large store, so it is not on the polled path."""
    projects = store.list_projects()
    sound = complete = chains = 0
    depths: list[int] = []
    for project in projects:
        manifest = store.load_manifest(project)
        graph = store.load_graph(project)
        report = _gate_report(graph, manifest)
        sound += 1 if report["sound"] else 0
        complete += 1 if report["complete"] else 0
        sched = schedule(manifest, graph)
        depths.append(len(sched.waves))
        chains += 1 if sched.chain else 0
    return {
        "projects": len(projects),
        "projects_sound": sound,
        "projects_complete": complete,
        "max_wave_depth": max(depths, default=0),
        "chain_projects": chains,
    }


# -- analysis: reported, never enforced -------------------------------------


def propose_slicing(store: ProjectStore, project: str) -> dict:
    """The graph half of the grouping problem, before any slice exists."""
    return {
        "project": project,
        **candidates(store.load_graph(project)),
    }


def score_slicing(store: ProjectStore, project: str, body: dict) -> dict:
    """Score a proposed partition without creating it.

    Slices split and never merge, so a ratified cut is expensive to undo.
    This moves the argument to the point where the remedy is still free.
    """
    try:
        result = score(
            store.load_manifest(project),
            store.load_graph(project),
            body.get("proposal"),
        )
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc
    return {"project": project, **result}


def _cross_slice_writes(events: Lifecycle | None, project: str) -> dict:
    """Writes into a slice by a unit of another one (PU f33fc29c). Counted
    only where the amendment named its `writing_slice`; the rest are counted
    as unattributed, so a zero is never read as "none happened"."""
    rows = events.list(project=project, kind=lc.DERIVATION) if events is not None else []
    pairs: dict[tuple, int] = {}
    unattributed = 0
    for event in rows:
        writer = event.facts.get("writing_slice")
        if writer is None:
            unattributed += 1
            continue
        for _ in event.facts.get("cross_slice") or []:
            key = (writer, event.facts.get("slice"))
            pairs[key] = pairs.get(key, 0) + 1
    by_pair = [{"from": w, "to": t, "entries": n}
               for (w, t), n in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {"total": sum(pairs.values()), "by_pair": by_pair,
            "unattributed_amendments": unattributed}


def get_insights(
    store: ProjectStore, inbox: Inbox, issues: IssueLog, project: str,
    events: Lifecycle | None = None,
) -> dict:
    """Everything measurable about how this project has gone.

    `verdict_inputs`, never a verdict: a slicing that scores badly may still
    be the right cut, and this unit has no way to know. Nothing here gates.
    """
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    open_issues = issues.list(project=project, status=OPEN)
    all_issues = issues.list(project=project)
    return {
        "project": project,
        # The primary score. Not a proxy: a good slicing is one where a
        # typical change lands inside one slice, and this measures exactly
        # that from what every request already recorded.
        "change_locality": change_locality(manifest, inbox, project),
        # §9's debug signal for the pipeline itself.
        "corrections": corrections_by_layer(graph, inbox, project),
        **structural(manifest, graph),
        "issues": {
            "open": len(open_issues),
            "total": len(all_issues),
            "semantic": sum(1 for i in all_issues if i.kind == "semantic"),
            # Co-change between slices, measured rather than guessed. Read
            # knowing it is endogenous: this history was produced under one
            # particular cut, so it partly measures that cut.
            "pairs": _issue_pairs(all_issues),
        },
        "waves": get_waves(store, project)["waves"],
        "cross_slice_writes": _cross_slice_writes(events, project),
        "note": "inputs to a judgement, not a judgement. Nothing here blocks "
        "anything, and no gate ever fires on these numbers",
    }


def _issue_pairs(issues_list) -> list[dict]:
    pairs: dict[tuple, dict] = {}
    for issue in issues_list:
        if not issue.raised_by or not issue.target_slice:
            continue
        key = (issue.raised_by, issue.target_slice)
        row = pairs.setdefault(
            key,
            {"from": key[0], "to": key[1], "total": 0, "semantic": 0},
        )
        row["total"] += 1
        if issue.kind == "semantic":
            row["semantic"] += 1
    return sorted(pairs.values(), key=lambda r: (-r["total"], r["from"]))


AUDIT_LAYERS = tuple(ALL_LAYERS) + ("slice", "final", "delta")
AUDIT_OUTCOMES = ("pass", "flagged")


def _strings(body: dict, field: str) -> list[str]:
    raw = body.get(field, [])
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        raise ServiceError(f"'{field}' must be a list of non-empty strings")
    return [x.strip() for x in raw]


def record_audit(
    store: ProjectStore,
    issues: IssueLog,
    project: str,
    body: dict,
    events: Lifecycle,
    now_fn: Callable[[], float],
    actor: str = "unknown",
) -> dict:
    """Write down that an audit ran, a pass exactly as much as a flag.

    Refs only. Whether the audit was right is the auditor's judgement, and
    nothing here scores it or gates on it: the checks are that every name it
    cites exists, because a record pointing at nothing audits nothing.
    """
    scope = _strings(body, "scope")
    if not scope:
        raise ServiceError("'scope' is required: entry ids and/or slice:<name>")
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)
    for ref in scope:
        if ref.startswith("slice:"):
            if ref[len("slice:"):] not in manifest.slices:
                raise ServiceError(f"'scope': no slice {ref[len('slice:'):]!r}")
            continue
        try:
            ident = parse(ref)
        except InvalidIdentifier as exc:
            raise ServiceError(f"'scope': {exc}") from exc
        if graph.get(ident) is None:
            raise ServiceError(f"'scope': {ident} does not exist")
    layer = body.get("layer")
    if layer not in AUDIT_LAYERS:
        raise ServiceError(f"'layer' must be one of {AUDIT_LAYERS}")
    questions = _strings(body, "questions")
    outcome = body.get("outcome")
    if outcome not in AUDIT_OUTCOMES:
        raise ServiceError(f"'outcome' must be one of {AUDIT_OUTCOMES}")
    cited = _strings(body, "issues")
    note = body.get("note")
    if note is not None and not isinstance(note, str):
        raise ServiceError("'note' must be a string")
    note = (note or "").strip()
    # A slice audit's findings go to a person, not onto an entry, so there is
    # no issue to cite (an issue always targets an entry). The note is what
    # stops that flag from saying nothing.
    if outcome == "flagged" and not cited:
        if layer != "slice":
            raise ServiceError("'issues' is required when flagged: raise them first")
        if not note:
            raise ServiceError(
                "'note' is required when a slice audit flags without issues: "
                "say what was flagged")
    if outcome == "pass" and cited:
        raise ServiceError("'issues' must be empty on a pass")
    for iid in cited:
        issue = issues.get(iid)
        if issue is None or issue.project != project:
            raise ServiceError(f"'issues': {iid} does not exist in {project!r}")
    free = {}
    for field in ("auditor", "run_id"):
        value = body.get(field)
        if value is not None and not isinstance(value, str):
            raise ServiceError(f"'{field}' must be a string")
        free[field] = value
    event = events.record(
        lc.AUDIT, project, now_fn, refs=scope + cited,
        layer=layer, questions=questions, outcome=outcome, issues=cited,
        **free, **({"note": note} if note else {}), by=actor,
    )
    if event is None:
        raise ServiceError("the audit could not be recorded")
    return event.to_json()


EVENTS_LIMIT = 200


def list_events(events: Lifecycle, project: str | None, query: dict) -> dict:
    """The lifecycle, in order. Analysis, not operation -- this is never
    loaded during ordinary work. No project reads the whole unit's log, which
    is the only way to reach a write that named none."""
    try:
        since = int(query.get("since") or 0)
    except (TypeError, ValueError) as exc:
        raise ServiceError("'since' must be a number") from exc
    # MS-83 (D22): the last 200 by default; `limit=all` is every row.
    raw_limit = query.get("limit")
    try:
        limit = (EVENTS_LIMIT if raw_limit in (None, "") else
                 None if raw_limit == "all" else int(raw_limit))
    except (TypeError, ValueError) as exc:
        raise ServiceError("'limit' must be a number") from exc
    if limit is not None and limit < 1:
        raise ServiceError("'limit' must be at least 1")
    rows = events.list(project=project, kind=query.get("kind"), since=since,
                       actor=query.get("actor") or None)
    reply: dict[str, Any] = {"project": project}
    if limit is not None:
        # With `since` it pages forward; without it, the tail -- the last N.
        # A blank `since=` is a pager's first call, from the start: read as the
        # tail it would hand back a cursor past every older event (MS-83).
        reply["more"] = len(rows) > limit
        rows = rows[:limit] if "since" in query else rows[-limit:]
    reply["events"] = [e.to_json() for e in rows]
    reply["next_since"] = rows[-1].seq if rows else since
    return reply


# -- 6. review the final layer ----------------------------------------------


def review_layer(
    store: ProjectStore,
    inbox: Inbox,
    project: str,
    layer: str,
    slice_name: str | None,
    after: str | None = None,
    max_chars: Any = None,
) -> dict:
    """Read a layer with each entry's justification chain attached, so a
    reviewer sees the decision and what it claims to serve in one place
    rather than reading whole documents.

    Paged under `max_chars` (11-15): replies of 114k-143k characters were
    refused by the caller's own token cap. `next_after` is the cursor, null on
    the last page; 0 means no cap. A page always holds at least one entry, so
    a single huge body is returned rather than looping forever. `gates` covers
    only the entries on the page, since the project's whole report was a
    large share of every reply."""
    if layer not in ALL_LAYERS:
        raise ServiceError(f"'layer' must be one of {ALL_LAYERS}")
    try:
        cap = REVIEW_MAX_CHARS if max_chars in (None, "") else int(max_chars)
    except (TypeError, ValueError) as exc:
        raise ServiceError("'max_chars' must be a number (0 for no cap)") from exc
    try:
        start = parse(after) if after else None
    except InvalidIdentifier as exc:
        raise ServiceError(f"'after': {exc}") from exc
    # One read for every entry's comments, not one per entry (11-15).
    inbox = inbox.snapshot()
    manifest = store.load_manifest(project)
    graph = store.load_graph(project)

    members = None
    if slice_name:
        if slice_name not in manifest.slices:
            raise ServiceError(f"unknown slice {slice_name!r}")
        members = manifest.slices[slice_name].members

    report = _gate_report(graph, manifest)
    gates = {k: v for k, v in report.items() if k not in ("findings", "cosmetic", "slice_findings")}
    gates["slice_findings"] = [f for f in report["slice_findings"]
                               if slice_name is None or f["slice"] == slice_name]
    per_entry: dict[str, list] = {}
    for kind in ("findings", "cosmetic"):
        for f in report[kind]:
            per_entry.setdefault(f["id"], []).append((kind, f))

    rows = []
    used = len(json.dumps({"project": project, "layer": layer, "slice": slice_name,
                           "entries": [], "gates": gates, "max_chars": cap,
                           "next_after": "X-0000"}))
    more = False
    for entry in sorted(graph.entries(), key=lambda e: sort_key(e.id)):
        if entry.id.layer != layer:
            continue
        if members is not None and entry.id not in members:
            continue
        if start is not None and sort_key(entry.id) <= sort_key(start):
            continue
        if more:
            break
        row = (
            {
                **_entry_view(entry, full=True),
                "slice": manifest.slice_of(entry.id),
                "derives_from_titles": [
                    {"id": str(i), "title": graph.get(i).display_title}
                    for i in entry.derives_from
                    if graph.get(i) is not None
                ],
                "served_by": [str(i) for i in graph.children(entry.id)],
                # Comments are inbox messages, not a second store. A comment
                # is a request that changes nothing, which is exactly what an
                # annotation is -- a parallel log would have meant two places
                # to look for "what did someone say about this".
                "comments": [
                    m.to_json()
                    for m in inbox.list(
                        project=project, kind="comment", target=str(entry.id)
                    )
                ],
            }
        )
        cost = len(json.dumps(row)) + len(json.dumps(per_entry.get(str(entry.id), []))) + 2
        if cap and rows and used + cost > cap:
            more = True
            continue
        used += cost
        rows.append(row)

    shown = {r["id"] for r in rows}
    for kind in ("findings", "cosmetic"):
        gates[kind] = [f for f in report[kind] if f["id"] in shown]
    return {
        "project": project,
        "layer": layer,
        "slice": slice_name,
        "entries": rows,
        "gates": gates,
        "max_chars": cap,
        "next_after": rows[-1]["id"] if more and rows else None,
    }


# -- slicing proposals awaiting ratification ---------------------------------
#
# A slicing session proposes; a human ratifies. Before this existed the
# proposal had nowhere to go: the first live session produced a six-slice
# partition with a rationale and a score, and it evaporated the moment the
# process exited, so the ladder dispatched slicing again on identical input.
#
# The proposal is deliberately not the manifest. It is not a partition until
# somebody rules on it, and storing it as one would mean an agent had cut the
# system up on its own authority.


def _read_proposal(store: ProjectStore, project: str) -> dict:
    path = store.proposal_path(project)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_proposal(store: ProjectStore, project: str, state: dict) -> None:
    path = store.proposal_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def propose(store: ProjectStore, project: str, body: dict) -> dict:
    """Record a proposed partition. Creates nothing."""
    proposal = body.get("proposal")
    if not isinstance(proposal, dict) or not proposal:
        raise ServiceError("'proposal' must map a slice name to its members")
    # Validated now so a session learns immediately, rather than a human
    # discovering it at the ratification gate.
    _parse_proposal_members(store, project, proposal)
    state = _read_proposal(store, project)
    state.update(
        {
            "status": "pending",
            "proposal": {k: list(v) for k, v in proposal.items()},
            "note": body.get("note", ""),
        }
    )
    _write_proposal(store, project, state)
    return {"project": project, "status": "pending", "next": "a human ratifies"}


def get_proposal(store: ProjectStore, project: str) -> dict:
    """The pending proposal, with its score already attached.

    The score is the same thing `score_slicing` computes and is included
    here rather than left for a second call, because the only caller that
    needs both is deciding whether to ratify -- and one of them is a human
    at a dashboard, which can issue a GET and nothing else. Two round trips
    for one decision, where the second is a POST the reader cannot make, is
    a shape worth not having.

    A proposal that cannot be scored still returns; `score` is None and the
    proposal is shown without it. Refusing to describe a pending decision
    because a metric failed would hide the decision, not protect it.
    """
    state = _read_proposal(store, project)
    out = {
        "project": project,
        "status": state.get("status", "none"),
        "proposal": state.get("proposal", {}),
        "note": state.get("note", ""),
        "last_rejection": state.get("last_rejection"),
    }
    if out["status"] == "pending":
        try:
            out["score"] = score(
                store.load_manifest(project),
                store.load_graph(project),
                out["proposal"],
            )
        except (ValueError, KeyError):
            out["score"] = None
    return out


def _parse_proposal_members(
    store: ProjectStore, project: str, proposal: dict
) -> dict[str, set[Identifier]]:
    known = {e.id for e in store.load_all(project)}
    existing = store.load_manifest(project).slices
    seen: dict[Identifier, str] = {}
    out: dict[str, set[Identifier]] = {}
    for name, members in proposal.items():
        if name in existing:
            # Ratifying replaced its membership without moving an entry, and a
            # later split then held one twice or dropped one from disk (11-28).
            raise ServiceError(
                f"slice {name!r} already exists. A ratified slice changes only "
                "by split_slice; propose new slices for unowned entries"
            )
        if not isinstance(members, list):
            raise ServiceError(f"members of {name!r} must be a list")
        ids = set()
        for raw in members:
            ident = _parse_ids([raw], "proposal")[0]
            if ident not in known:
                raise ServiceError(f"{ident} is not an entry in {project!r}")
            owner = seen.get(ident)
            if owner is not None:
                raise ServiceError(
                    f"{ident} is proposed for both {owner!r} and {name!r}. "
                    "One entry belongs to exactly one slice -- two owners "
                    "means two sessions may edit it and neither knows"
                )
            seen[ident] = name
            ids.add(ident)
        out[name] = ids
    return out


def ratify(store: ProjectStore, project: str, body: dict) -> dict:
    """Turn the pending proposal into the project's slices."""
    state = _read_proposal(store, project)
    if state.get("status") != "pending":
        raise ServiceError("no proposal is waiting for ratification")

    members = _parse_proposal_members(store, project, state["proposal"])
    manifest = store.load_manifest(project)
    for name, ids in members.items():
        manifest.slices[name] = Slice(name=name, members=set(ids))

    findings = slice_gates(manifest, store.load_graph(project))
    if findings:
        raise ServiceError(
            "ratifying would break the slice structure: "
            + "; ".join(f"{f.kind} in {f.slice}: {f.detail}" for f in findings)
        )

    store.save_manifest(project, manifest)
    # Membership is only half of it. The entries were written before any slice
    # existed and are sitting in the holding file; leaving them there makes the
    # tree disagree with the manifest that now owns them.
    filed = store.settle_holding(project)
    _write_proposal(store, project, {"status": "none", "ratified": state["proposal"]})
    return {
        "project": project,
        "ratified": True,
        "filed": sorted(str(i) for i in filed),
        "slices": {n: sorted(str(i) for i in ids) for n, ids in members.items()},
    }


def reject_proposal(store: ProjectStore, project: str, body: dict) -> dict:
    """Clear the pending proposal so slicing runs again, keeping the reason."""
    state = _read_proposal(store, project)
    if state.get("status") != "pending":
        raise ServiceError("no proposal is waiting for ratification")
    _write_proposal(
        store,
        project,
        {
            "status": "none",
            "last_rejection": {
                "note": body.get("note", ""),
                "proposal": state["proposal"],
            },
        },
    )
    return {"project": project, "rejected": True, "next": "slicing runs again"}


def prior_state(store: ProjectStore, route: str | None, project: str, body: dict):
    """What a manifest setter or a proposal ruling is about to replace, for
    the change log's `was`. None for every other route.

    These overwrite in place, so without this the log would show only the
    new value, and a wrong judgement could not be undone by reading it.
    """
    if route in ("propose", "reject_proposal"):
        return {"proposal": _read_proposal(store, project)}
    if route == "amendment":
        # A supersession re-points modules in place (M14), so the log keeps
        # what they claimed before it. None when nothing is superseded.
        retired = {str(e.get("supersedes")) for e in body.get("entries") or ()
                   if isinstance(e, dict) and e.get("supersedes")}
        claimed = {
            p: [str(i) for i in sorted(ids, key=sort_key)]
            for p, ids in sorted(store.load_manifest(project).modules.items())
            if retired & {str(i) for i in ids}
        }
        return {"modules": claimed} if claimed else None
    if route not in ("set_repo", "set_labels", "declare_module", "ratify", "set_delegation"):
        return None
    manifest = store.load_manifest(project)
    if route == "set_delegation":
        return {"delegation": manifest.delegation}
    if route == "set_repo":
        return {"repo": manifest.repo}
    if route == "set_labels":
        return {"labels": list(manifest.labels), "pickup": list(manifest.pickup)}
    if route == "declare_module":
        path = str(body.get("path") or "").strip()
        return {"path": path,
                "implements": sorted(str(i) for i in manifest.modules.get(path, set()))}
    return {
        "slices": {n: sorted(str(i) for i in s.members) for n, s in manifest.slices.items()},
        "proposal": _read_proposal(store, project),
    }
