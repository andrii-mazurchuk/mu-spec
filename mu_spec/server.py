"""The HTTP surface: the standard unit contract plus this unit's own
operations.

Routing is split from transport on purpose. `handle()` takes a method, a
path, a parsed body and its dependencies, and returns a (status,
content_type, body) triple -- it opens no socket. The
BaseHTTPRequestHandler at the bottom is the only code here that knows HTTP
exists, so every route is testable without a server running.

The tool manifest is hand-written rather than derived from the route table:
each entry needs a description written for a model to read, and the two are
deliberately allowed to differ -- /health and /tools are never declared.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from mu_spec import (
    body as bodies, dashboard, docs, emit as emitting, github, lifecycle as lc, service, units,
    view,
)
from mu_spec.service import AUDIT_LAYERS, AUDIT_OUTCOMES, CARVE_LAYERS, ServiceError
from mu_spec.identifiers import ALL_LAYERS, INTENT, LAYER_NAMES, SEPARATOR_CLASS, TEST
from mu_spec.inbox import Inbox, InboxError, TYPES
from mu_spec.issues import KINDS as ISSUE_KINDS, STATUSES as ISSUE_STATUSES
from mu_spec.issues import IssueError, IssueLog
from mu_spec import lifecycle as lc
from mu_spec.lifecycle import Lifecycle
from mu_spec.storage import MalformedEntryFile, ProjectStore, UnknownProject
from mu_spec.units import SUFFIX_PATTERN

UNIT_NAME = "mu-spec"

# Which build this process is. The deploy injects it where the image carries
# no .git; a checkout is read directly. Nothing runs git -- this unit spawns
# no processes.
GIT_SHA_ENV = "HOLONIC_GIT_SHA"
_CHECKOUT = Path(__file__).resolve().parent.parent


class Counters:
    """MS-72 (R-Q10, ST): per tool, in RAM -- calls, reply bytes, p90 ms over
    the last WINDOW calls. A restart zeroes it; mu-logs (MS-73) keeps history."""

    WINDOW = 200

    def __init__(self) -> None:
        import collections
        import threading

        self._lock = threading.Lock()
        self._rows: dict[str, dict] = {}
        self._ms: dict[str, "collections.deque[float]"] = collections.defaultdict(
            lambda: collections.deque(maxlen=self.WINDOW))
        self.log_dropped = 0

    def record(self, tool: str, reply_bytes: int, ms: float) -> None:
        with self._lock:
            row = self._rows.setdefault(tool, {"calls": 0, "reply_bytes": 0})
            row["calls"] += 1
            row["reply_bytes"] += reply_bytes
            self._ms[tool].append(ms)

    def snapshot(self) -> dict:
        with self._lock:
            out = {}
            for tool, row in sorted(self._rows.items()):
                times = sorted(self._ms[tool])
                out[tool] = {**row, "p90_ms": round(times[int(0.9 * (len(times) - 1))], 1)}
            return out


_COUNTERS = Counters()  # ponytail: one per process; inject `counters` in tests
_TOOL_PATHS: list = []
# One GitHub refresh at a time (MS-71): a poke during one is answered, not queued.
# ponytail: one per process, not per store; split it if one process serves two.
_REFRESHING = threading.Lock()


def _tool_of(method: str, raw_path: str) -> str:
    """The manifest tool a request is, matched on method + path template;
    the route name when no tool declares it (/stats, /health...)."""
    if not _TOOL_PATHS:
        for t in _tools():
            pattern = re.sub(r"\\\{\w+\\\}", r"[^/]+", re.escape(t["path"].strip("/")))
            _TOOL_PATHS.append((t["method"], re.compile(rf"^/?{pattern}/?$"), t["name"]))
    path = urlparse(raw_path).path
    for m, pattern, name in _TOOL_PATHS:
        if m == method and pattern.match(path.strip("/")):
            return name
    return _route_of(method, raw_path)[0] or "unrouted"


def _background(fn) -> None:
    """MS-70: /stats warms a project's gate cache off the request path."""
    import threading

    threading.Thread(target=fn, daemon=True).start()


def git_sha(checkout: Path = _CHECKOUT) -> str | None:
    """The commit this code was served from, or None when that is not known.

    Reads HEAD, a worktree's `.git` pointer, loose refs and packed-refs.
    Anything unreadable or unexpected is None: absence is normal here.
    """
    if os.environ.get(GIT_SHA_ENV):
        return os.environ[GIT_SHA_ENV].strip()
    try:
        git = checkout / ".git"
        if git.is_file():
            prefix, _, target = git.read_text(encoding="utf-8").partition(":")
            if prefix.strip() != "gitdir":
                return None
            git = Path(target.strip())
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head or None
        ref = head[len("ref: "):]
        common = git
        if (git / "commondir").is_file():
            common = git / (git / "commondir").read_text(encoding="utf-8").strip()
        for base in (git, common):
            if (base / ref).is_file():
                return (base / ref).read_text(encoding="utf-8").strip() or None
        for line in (common / "packed-refs").read_text(encoding="utf-8").splitlines():
            sha, _, name = line.partition(" ")
            if name.strip() == ref:
                return sha
    except (OSError, UnicodeDecodeError):
        pass
    return None
PROMPT_TIERS = ("default", "reference", "wayfinding", "insights", "analytics")

# MS-80/81 (D9): the spec-role agent floor. MS-81 pins its size; whether it
# becomes a separate manifest waits on the eager-loading measurement (item 5).
AGENT_FLOOR = ("get_context", "get_entry", "check_gates", "submit_amendment", "reaffirm",
               "raise_issue", "list_issues", "retarget_issue", "close_issue", "record_audit",
               "declare_module", "list_modules", "get_holds", "list_docs", "get_doc")

JSON = "application/json"
TEXT = "text/plain; charset=utf-8"
MARKDOWN = "text/markdown; charset=utf-8"
HTML = "text/html; charset=utf-8"

# Both spellings, and a unit key's kind suffix in both spellings too. The
# route must still resolve an identifier written the old way: a link in an
# issue created before the separator changed, or a bookmark, is a URL
# somebody still has.
_ID = rf"[A-Z]{SEPARATOR_CLASS}[0-9]+{SUFFIX_PATTERN}?"
_P = r"(?P<project>[A-Za-z0-9_-]+)"


def _tools() -> list[dict[str, Any]]:
    """What a model sees. Hand-written, not derived from the route table --
    every entry needs a description written for a model to read, and /health
    and /tools are deliberately never declared.

    Note what is NOT here, all of it on purpose:

    - **Any way to write an entry directly.** Everything from outside goes
      through post_request, and the request's *type* is what decides how deep
      a change may reach.
    - **`ratify` and `reject_proposal`.** A partition is not a partition
      until a human rules on one. Both routes exist and the dashboard calls
      them; declaring them here would offer a model the ruling itself.
    - **`cut_units`.** Same reason, and sharper: every gate can be green
      while the author is still revising, so a session that could cut would
      be deciding on someone's behalf that they had finished. Re-cutting is
      free precisely because a person triggers it.
    - **`set_repo`.** Which repository several hundred issues land in is a
      deployment decision. `get_repo` *is* offered: an agent checking that a
      project is configured before anything ships is the use to encourage.
    - **`emit_tickets`.** Several hundred issues appearing on a repository is
      not something to decide on somebody's behalf, and it is the one operation
      here that cannot be undone from inside this unit. `get_emission` is
      offered: watching is not deciding.

    The routes are not hidden -- a human surface reaches them, and enclosure
    is a process boundary, not a secret. What is withheld is the *offer*.

    **Closed vocabularies are read from the modules that define them**, never
    retyped here. A `verification` request type was added and this manifest
    went on listing five types, so the one tool a caller uses to ask for
    anything could not tell them scenarios were askable. A second copy of a
    fact drifts; that is the whole argument this unit makes about its own
    graph, and the manifest is not exempt from it.
    """

    # Sourced, never retyped. Adding a request type, an issue kind or a
    # layer now updates this manifest by construction.
    request_types = tuple(TYPES)
    layers = list(ALL_LAYERS)

    def enum(values, **extra):
        """A string property with its permitted values attached. Prose alone
        is not enough: a caller building a call from the schema has nothing
        to constrain it, and the value it invents fails at the door."""
        return {"type": "string", "enum": list(values), **extra}

    def tool(name, desc, method, path, props, required=()):
        if method == "POST":
            # Every write lands in the change log under this name; without it
            # a wrong call cannot be traced back to whoever made it.
            desc += (" Send `actor` (your session or agent name): every "
                     "write is logged under it.")
            props = {**props, "actor": {"type": "string"}}
        return {
            "name": name,
            "description": desc,
            "method": method,
            "path": path,
            "input_schema": {
                "type": "object",
                "properties": props,
                "required": list(required),
            },
        }

    s = {"type": "string"}
    boolean = {"type": "boolean"}
    SHORT = (" `full: false` replies with only {id, status, round?} instead "
             "of the echo.")
    strings = {"type": "array", "items": s}
    return [
        tool(
            "post_request",
            "Ask this unit for something new. `type` is one of: "
            + "; ".join(f"{t.name} ({t.description.split('.')[0].lower()})"
                        for t in TYPES.values() if t.accepts_new)
            + ". Something wrong with, or a question about, an existing "
            "entry is not a request: raise_issue against that entry. "
            "You never name a layer "
            "or write an entry -- the type decides how deep the change may "
            "reach, and an agent decides what actually changes. `targets` is "
            "optional and usually omitted: you are not expected to know how "
            "the design is laid out. `title` is the ask in one line and is "
            "required; `body` carries the detail; `origin` names who is "
            "asking, and is recorded as worded.",
            "POST",
            "/inbox",
            {
                "type": enum(t for t in request_types if TYPES[t].accepts_new),
                "project": s,
                "title": s,
                "body": s,
                "targets": strings,
                "origin": s,
            },
            ("type", "title"),
        ),
        tool(
            "list_requests",
            "The request queue: pending requests unless `status` says "
            "otherwise (accepted, rejected, or `all`). Filter by project, "
            "type, or target. This is what the processing agent reads to "
            "find work.",
            "GET",
            "/inbox",
            {"status": enum(("pending", "accepted", "rejected", "all")),
             "project": s, "type": enum(request_types), "target": s},
        ),
        tool(
            "get_request",
            "One request, with what it has produced so far.",
            "GET",
            "/inbox/{mid}",
            {"mid": s},
            ("mid",),
        ),
        tool(
            "resolve_request",
            "Close a request: accepted (with what it produced) or rejected "
            "(with why, in `note`). Leaving it pending keeps the queue "
            "honest. "
            "`produced` is the identifiers this request created, which is "
            "what later lets a correction be traced to the request it "
            "served.",
            "POST",
            "/inbox/{mid}/resolve",
            {"mid": s, "status": enum(("accepted", "rejected")),
             "note": s, "produced": strings},
            ("mid",),
        ),
        tool(
            "create_project",
            "Create an empty project. Cite the `initiate` request that "
            "authorised it in `in_response_to`. "
            "The intent entries themselves arrive as a normal amendment, so "
            "they are derived and interviewed for rather than lifted verbatim "
            "from whatever the requester typed.",
            "POST",
            "/projects",
            {"project": s, "in_response_to": s},
            ("project", "in_response_to"),
        ),
        tool(
            "fork_project",
            "Copy a project's live corpus to a new project `name`, so a run "
            "works on its own copy and the source stays frozen. Cite an "
            "`initiate` request in `in_response_to`; it is recorded as having "
            "produced the copied intent, so the fork's writes at any layer may "
            "cite it as their founding request. Entries, slices, modules, "
            "labels and identifier numbering carry over. Requests, issues, "
            "lifecycle events, cuts and emissions do not: a fork starts with "
            "none of them, and `left_behind` reports what stayed on the "
            "source. `repo` and any delegation are cleared, so a fork cannot "
            "ship into the source's tracker until a person points it at one. "
            "`name` takes letters, digits, '-' and '_'. An existing name is "
            "refused with 409, so a retry after a timeout is safe: check "
            "`list_projects`, and a fork that is listed landed. "
            "`carve: {slice, through}` cuts the copy for a test run: every "
            "layer above `through` (B or A, default A) whole, that slice's "
            "entries at `through`, nothing below; only that slice on the "
            "manifest, no modules. A carve whose cut would be unsound (an "
            "edge into what was dropped) is refused with 409 and creates "
            "nothing: pick a slice whose `through` entries depend only "
            "inside it. `as_of` (epoch seconds or ISO-8601) forks the corpus "
            "as it stood then: entries created later are left out, a later "
            "supersession is undone, modules point back; numbering is never "
            "rolled back. The reply's `as_of.sound` says whether that moment "
            "was sound (history may be mid-cascade; never refused for it).",
            "POST",
            "/projects/{project}/fork",
            {"project": s, "name": s, "in_response_to": s,
             "as_of": {"oneOf": [{"type": "number"}, {"type": "string"}]},
             "carve": {"type": "object", "properties": {"slice": s, "through": enum(CARVE_LAYERS)}}},
            ("project", "name", "in_response_to"),
        ),
        tool(
            "submit_amendment",
            "Write entries of ONE layer, as one transaction (refused whole on "
            "an orphan, a broken same-layer edge, a slice cycle, a bad import "
            "or a second successor). `in_response_to`: an inbox message, an "
            "issue (iss-N; the fix starts at the target's layer and may "
            "propagate down citing it; above the target: escalate instead), or "
            "a retired entry for a cascade (restating its direct dependents). "
            "**Entries**: `layer`, `title`, optional `body`, `purpose` (T), "
            "`supersedes`, `derives_from` (exactly one layer up) and "
            "`depends_on` (same layer; `#0`, `#1` cite entries of this same "
            "call -- never guess an id). No other field; `slice` goes once on "
            "the amendment and must exist (T takes none). A replacement with "
            "no title keeps the old one; no `slice` inherits it when every "
            "entry replaces one in the same slice. **Patch**: "
            "`{supersedes, edits: [{old, new}]}` -- each `old` exactly once; "
            "layer, title and edges inherited. **Retire** (projects whose "
            "test rules turn `acceptance` on): "
            "`{layer: \"T\", retire: true, supersedes: \"T-n\", body: why}` -- "
            "the test leaves the live graph with no successor; for a stranded "
            "S-grain test, which can be neither restated nor reaffirmed onto "
            "a spec entry there. Also `layer: \"S\"` for a test-only spec entry "
            "(`Interface: none`, no code fence) once its cases are folded into "
            "its owning S's Tests: -- refused while anything derives from it, "
            "depends on it or a module implements it. A patch of an entry written "
            "under older rules keeps its rules and may exceed the caps as long "
            "as no field grows. **Caps** (chars, soft/hard): "
            "body I/B/T 1000/2500, A/S 2000/5000; title 80/160; purpose "
            "200/500 -- over hard: split. **New S**: a code fence with its "
            "interface (or `Interface: none`) and, with depends_on, an "
            "`Imports:` first line of names only (`Imports: Index; pkg.mod "
            "Name`), each a token in a depends_on entry's fence. "
            "**Supersession**: what pointed at the retired entry is stranded "
            "unless the body is identical, or (S/T) the interface is "
            "non-empty and identical -- `preserving` shows it; modules are "
            "re-pointed. The reply lists `dependents_stranded`, "
            "`restate_or_keep` (its tests), `tests_of_dependents`, "
            "`repointed_modules`, `gates_delta` (`full: true` for the whole "
            "report), report-only `hints` and `read_size`. **Preview**: "
            "`dry_run: true` answers exactly as the commit would (status 200, "
            "`admitted`, `would_strand`, `cone`, `would_ship`) and writes "
            "nothing; commit it with `{draft}` (~1 h; 409 used, 410 expired). "
            "**Close**: on the LAST amendment of a fix send `closes_issue: "
            "true` (the cited issue) or a list (the cited one and open issues "
            "on entries this supersedes). **Writer**: a driver writing for a "
            "slice's unit sends `writing_slice` (an existing slice); entries "
            "this lands in another slice are listed in `cross_slice` and "
            "counted in insights -- reported, never refused. "
            "**Send an `idempotency_key`** on "
            "any write you might retry: a timed-out write can still land; the "
            "same key returns the original answer (`replayed: true`), a "
            "different body under it is a 409.",
            "POST",
            "/projects/{project}/amendments",
            {
                "project": s,
                "slice": s,
                "writing_slice": s,
                "in_response_to": s,
                "entries": {"type": "array", "items": {"type": "object"}},
                "dry_run": {"type": "boolean"},
                "draft": s,
                "idempotency_key": s,
                "full": {"type": "boolean"},
                "closes_issue": {"type": ["boolean", "array"], "items": s},
            },
            # in_response_to and entries are required unless `draft` is sent.
            ("project",),
        ),
        tool(
            "reaffirm",
            "Stop a cascade where nothing changed for an entry: for each "
            "listed STRANDED entry (`entries`, ids) whose content still holds "
            "under its parent's replacement, write it again unchanged -- same "
            "body, title, purpose, slice and rule epoch -- with every retired "
            "parent or dependency moved to its live replacement. The body is "
            "identical, so the new entry preserves and what hung below it "
            "carries over instead of stranding. If its content no longer "
            "holds, restate it with submit_amendment instead. One call is one "
            "transaction (one layer, one slice); normal gates run, caps do "
            "not. `onto` names the successor to use when a retired id has "
            "two. Refused for an entry that is not stranded. Send an "
            "`idempotency_key` to make a retry after a timeout safe.",
            "POST",
            "/projects/{project}/reaffirm",
            {"project": s, "entries": {"type": "array", "items": s}, "onto": s,
             "idempotency_key": s},
            ("project", "entries"),
        ),
        tool(
            "split_slice",
            "Move part of a slice out into a NEW slice, named by 'into', "
            "carrying the identifiers listed in 'members'. The only "
            "correction available to a cut that turned out too coarse: "
            "slices split and never merge, because merging destroys "
            "identifier locality, so a target that already exists is refused "
            "and there is deliberately no operation in the other direction. "
            "Nothing is renumbered -- identifiers encode layer and creation "
            "order, never slice, so membership moves and every historical "
            "reference still resolves. Refused if the split would break the "
            "slice structure, which it can: two halves that referred to each "
            "other inside one slice become two slices referring to each "
            "other, and that may be a cycle. `into` names the new slice and "
            "`members` the identifiers moving to it; put the reason in "
            "`note`, which is the only record of why a permanent cut was "
            "made where it was.",
            "POST",
            "/projects/{project}/slices/{slice}/split",
            {
                "project": s,
                "slice": s,
                "into": s,
                "members": {"type": "array", "items": {"type": "string"}},
                "note": s,
            },
            ("project", "slice", "into", "members"),
        ),
        tool(
            "place_entries",
            "Put entries that landed in NO slice into an existing slice. A "
            "behaviour written after slicing with no `slice` named belongs to "
            "no slice, so no slice's architecture ever derives from it; "
            "check_gates reports each such live B/A/S as `unplaced`. This "
            "adds them to `slice`'s members: nothing is renumbered or "
            "superseded, membership is a set. It never moves an entry some "
            "slice already owns (that is split_slice), and takes no I or T "
            "entry (intent sits above slicing; a test follows its spec). "
            "Refused with the findings, and nothing written, if the "
            "placement would break the slice structure (e.g. a cycle). Put "
            "the reason in `note`.",
            "POST",
            "/projects/{project}/slices/{slice}/place",
            {
                "project": s,
                "slice": s,
                "entries": {"type": "array", "items": {"type": "string"}},
                "note": s,
            },
            ("project", "slice", "entries"),
        ),
        tool(
            "raise_issue",
            "File a request against another slice's entry, then proceed on "
            "your own stated assumption. There is no agent-to-agent channel "
            "and deliberately so: the agent that wrote the target is gone, "
            "and messaging a live one would mean blocking or nondeterminism. "
            "`kind` is 'additive' (a new entry is needed; nothing existing "
            "changes meaning, so nothing re-runs) or 'semantic' (an existing "
            "entry others already consumed now means something else; its "
            "consumers are invalidated). That call is a judgement about "
            "meaning, so you make it and this unit records it. Put the "
            "claim on one line -- the router reads headers only -- and put "
            "what you assumed in `assumption`. `raised_by` names the slice "
            "or session raising it. Raising this while repairing another "
            "issue? Send `raised_while: iss-N` and the round is computed "
            "(N's round + 1; a `round` you send is then ignored). **Send an "
            "`idempotency_key`** (any unique string, e.g. a uuid) whenever "
            "you might retry: a call can time out and still land, and a "
            "retry without a key files the issue twice. The same key in "
            "this project returns the original issue (same id, `replayed: "
            "true`) and files nothing; with a different body it is a 409." + SHORT,
            "POST",
            "/projects/{project}/issues",
            {
                "project": s,
                "target": s,
                "kind": enum(ISSUE_KINDS),
                "claim": s,
                "assumption": s,
                "raised_by": s,
                "round": {"type": "integer"},
                "raised_while": s,
                "idempotency_key": s,
                "full": boolean,
            },
            ("project", "target", "kind", "claim"),
        ),
        tool(
            "list_issues",
            "The issue queue for a project: open issues unless `status` says "
            "otherwise (resolved/escalated/rejected/deferred, or `all`). "
            "Filter by the slice an issue targets with `slice`. `deferred` in the reply counts parked issues "
            "whatever the filter. Each issue carries `target_live`, and "
            "when false, `successor`: the live head of the target's "
            "supersession chain (report-only; nothing is closed for it).",
            "GET",
            "/projects/{project}/issues",
            {"project": s, "status": enum((*ISSUE_STATUSES, "all")), "slice": s},
            ("project",),
        ),
        tool(
            "close_issue",
            "Move an issue on: resolved (with what it produced), rejected "
            "(ruled not a fault, or out of scope -- `note` is the reason and "
            "is required), escalated (it needs a human), or deferred "
            "(parked out of the repair queue, still counted). An open issue "
            "may go to any of the four; an escalated one only to resolved "
            "or rejected; a deferred one to resolved, rejected, or open "
            "(the reopen); resolved and rejected are final. `note` is what "
            "the person reading an escalation has to go on. Resolving an "
            "issue whose target was superseded replies `lineage_ok`: whether "
            "`produced` holds an entry in the target's successor chain "
            "(reported, never refused)." + SHORT,
            "POST",
            "/projects/{project}/issues/{iid}/close",
            {"project": s, "iid": s, "full": boolean,
             "status": enum(("resolved", "rejected", "escalated", "deferred", "open")),
             "note": s, "produced": strings},
            ("project", "iid"),
        ),
        tool(
            "get_holds",
            "What a semantic change to an entry holds: the cone (the entry, its "
            "descendants and everything depending on it, counted by layer) and "
            "every shipped work unit carrying any of it, each with its GitHub "
            "issue number, `state` (open/closed/unknown) and `checked_at`, from "
            "mu-spec's GitHub cache -- never a live GitHub call. `issue=iss-N` "
            "uses that issue's target and kind (additive holds nothing); "
            "`entry=<id>` treats the change as semantic. Over 50 units it "
            "returns `work_units_count` and the issue numbers only. A semantic "
            "raise_issue reply carries the same `holds`. Suspending the held "
            "issues is the caller's job, with its own label.",
            "GET",
            "/projects/{project}/holds",
            {"project": s, "issue": s, "entry": s},
            ("project",),
        ),
        tool(
            "retarget_issue",
            "Move an issue whose target was superseded onto the live head of "
            "that target's supersession chain (list_issues shows it as "
            "`successor`). There is no target to pass -- anywhere else is a "
            "new issue. Refused when the target is still live, or when the "
            "chain forks. The old target stays in the issue's history.",
            "POST",
            "/projects/{project}/issues/{iid}/retarget",
            {"project": s, "iid": s},
            ("project", "iid"),
        ),
        tool(
            "get_reconciliation",
            "The open issue queue grouped into one repair batch per target "
            "slice, in dependency order. Run this after every wave, not once "
            "per layer. Each batch carries its re-run scope: the entries that "
            "consumed a meaning one of its issues says has moved, computed at "
            "entry level, so usually a handful rather than a column; "
            "`additive_only` true means nothing re-runs; `raised_at` gives "
            "the first/last issue time. Intent issues come first, in a batch "
            "named `intent`. `escalations` are the issues that are not "
            "repairs -- past the two-round cap, semantically reaching back "
            "into a wave that is already finished, or `unowned` (no slice "
            "holds the target) -- and those need a human. This returns the "
            "batches as data; running a repair session is the caller's job.",
            "GET",
            "/projects/{project}/reconcile",
            {"project": s},
            ("project",),
        ),
        tool(
            "get_waves",
            "The order the slices may be worked in, computed from the "
            "dependency graph rather than chosen. Slices in one wave have no "
            "edge between them, so they can be worked in parallel with "
            "nothing to coordinate; every earlier wave is complete before the "
            "next begins, so each reads its dependencies as frozen. "
            "`chain: true` means every "
            "wave is one slice wide -- nothing can be done in parallel, and "
            "the slices are probably too coupled. `unschedulable` is only "
            "non-empty when the gates have already refused the graph.",
            "GET",
            "/projects/{project}/waves",
            {"project": s},
            ("project",),
        ),
        tool(
            "propose_slicing",
            "The graph half of the grouping problem, before any slice "
            "exists: which behaviours share an intent parent, and how far "
            "each parent spreads. A parent whose children scatter widely is "
            "either constraint-shaped or evidence the "
            "cut runs across the grain of intent -- two opposite readings, "
            "which is why it is reported rather than acted on. Grouping by "
            "shared nouns is YOUR job: this unit never looks inside a body.",
            "GET",
            "/projects/{project}/slicing/candidates",
            {"project": s},
            ("project",),
        ),
        tool(
            "score_slicing",
            "Score a proposed partition WITHOUT creating it. `proposal` maps "
            "slice name to a list of entry ids. Runs every gate and every structural metric as "
            "though the cut were real, and commits nothing -- which is what "
            "makes trialling several slicings possible, since slices split "
            "and never merge. `legal` is computed; good is not. Nothing here "
            "gates or refuses anything.",
            "POST",
            "/projects/{project}/slicing/score",
            {
                "project": s,
                "proposal": {"type": "object"},
            },
            ("project", "proposal"),
        ),
        tool(
            "get_insights",
            "Everything measurable about how a project has gone. "
            "`change_locality` is the primary score and is not a proxy: a "
            "good slicing is one where a typical change lands inside one "
            "slice, and every request already records exactly which entries "
            "it produced. `corrections` is where defects entered, which "
            "reads as a pipeline diagnostic -- clustered at intent means the "
            "interview was shallow. Issue pairs measure co-change, but are "
            "endogenous: that history was produced under one particular cut. "
            "`cross_slice_writes` counts entries a unit wrote into another "
            "slice (only amendments that sent `writing_slice`; the rest are "
            "`unattributed_amendments`). "
            "Inputs to a judgement, never a judgement.",
            "GET",
            "/projects/{project}/insights",
            {"project": s},
            ("project",),
        ),
        tool(
            "get_context",
            "The read for working on entries: a target set at a chosen "
            "detail. With no selector it returns the overview -- live counts "
            "per layer and slice, open issues, stranded count, `sound` -- and "
            "no entries. Select with `ids` (comma list: the batch read) or "
            "`slice` and/or `layer` (I|B|A|S|T). `detail` is body (default), "
            "interface (S/T: code fences and Imports/Errors lines; I/B/A: "
            "first paragraph) or header (id, title, slice, layer, edges -- "
            "the spine row). A retired id comes back as a stub naming its "
            "`live_head`, followed by that head marked `requested_as`. Ids "
            "that do not exist are listed in `missing`. Served on an unsound "
            "graph. `relations` lists what comes back around the target "
            "(comma list; empty or `none` = the target alone). The default "
            "is the author read: parents (body), dependencies (signature: "
            "the Imports/Errors lines and the unindented declaration lines "
            "of each fence), importers, tests and children (header). "
            "Opt-in: same-slice siblings (header), ancestors above the "
            "parents (id + title), `untested` (target S with no test), "
            "`open_issues` (issue headers against the targets) and "
            "`comments`. A test row says what it `judges` and whether it is "
            "`implemented`. Any entry under a correction carries "
            "`stranded_by` (retired id -> live head) or `outdated` "
            "(\"root X, via Y\"). A stranded target also carries "
            "`upstream_changed`: for each retired entry it hangs from, "
            "{old_id, new_id, hunks: [{old, new}]} word by word, or "
            "`old_body` when more than half of it changed. A reviewer's read is "
            "`relations=parents,comments&detail=header,parents:title`. "
            "An entry appears once, under "
            "the first of those; an edge into a retired id shows its live "
            "head with `edge_points_at`. Raise a level with "
            "`detail=<relation>:<level>` pairs beside the target's level, "
            "e.g. `detail=header,importers:body`. The reply always fits in "
            "60000 chars and is never refused: a part that would not fit "
            "comes back at a lower level (body > interface > signature > "
            "header > title > ids > count, where count returns no rows), "
            "and `reduced` names each such part with `asked`, `given` and "
            "`count`. Read a reduced part again by its ids, or one entry "
            "in full with get_entry.",
            "GET",
            "/projects/{project}/context",
            {"project": s, "ids": s, "slice": s, "layer": enum(ALL_LAYERS),
             "detail": s, "relations": s},
            ("project",),
        ),
        tool(
            "list_events",
            "The project lifecycle in order -- requests as they were "
            "actually worded, derivations, corrections and the layer each "
            "entered at, refusals, and every assumption an agent had to make "
            "because it could not derive something. This is what the graph "
            "cannot tell you: a gate that failed and was then fixed leaves "
            "no trace in the fixed graph. Pass `since` (a seq) to page. "
            "`actor` keeps only events naming that actor (every mutation; "
            "derivation, correction and issue events recorded since the "
            "field was added). `limit` (default 200, `all` for every row) "
            "caps the reply: with `since`, the first N after it; without, "
            "the last N; `more` says whether rows were left out. "
            "Analysis, not operation -- never load this during ordinary work.",
            "GET",
            "/projects/{project}/events",
            {"project": s, "kind": enum(lc.KINDS),
             "since": {"type": "integer"}, "actor": s,
             "limit": {"oneOf": [{"type": "integer", "minimum": 1},
                                 {"type": "string", "enum": ["all"]}]}},
            ("project",),
        ),
        tool(
            "get_slice_context",
            "One slice assembled for READING: its spec entries with full "
            "bodies, the justification chain for each, read-only context "
            "from the slices this one depends on (projected from the "
            "entries' own edges, never declared beside them). For reviewing or authoring a column, "
            "not for building it -- a slice's files are not disjoint from "
            "other slices' files, so a slice is not a safe branch scope. "
            "Execution scope is a work unit: see get_work_unit. Also "
            "carries `scenarios` -- the test entries already written against "
            "this column's contracts, spine only, each naming what it judges "
            "and whether a file implements it yet -- and `untested`, the "
            "contracts with no scenario at all. Read both before writing "
            "scenarios: the first is what not to repeat, the second is the "
            "work list. Refused if the graph is unsound. Use it as the ONE "
            "read before authoring or auditing a slice at a layer, rather "
            "than fetching entries one by one: `layer` is B, A, S (default) "
            "or T (intent is not sliced); `neighbours` gives each depends_on "
            "entry outside the set as its title plus interface lines "
            "(Imports, Errors, top-level signatures) and no body; "
            "`open_issues` lists the slice's open issues. `max_chars` "
            "(default 60000; 0 for no cap) is a budget for the ANCESTORS "
            "only: over it, ancestor bodies are dropped from the top layer "
            "down, each named in `truncated` (fetch one by id if you need "
            "it). `entries` are always whole, so a large slice can exceed "
            "the cap; read a big slice's entries with review_layer, which "
            "pages.",
            "GET",
            "/projects/{project}/slice-context",
            {"project": s, "slice": s, "layer": enum([l for l in layers if l != INTENT]),
             "max_chars": {"type": "integer"}},
            ("project", "slice"),
        ),
        tool(
            "get_work_unit",
            "One work unit and everything needed to build it, addressed "
            "EITHER by its key, exactly as the unit listing reports it, OR by "
            "ANY entry it contains, spec or test. A work unit is ONE spec "
            "entry together with every module implementing it -- one unit is "
            "one branch and one ticket. A test unit is the scenarios derived "
            "from one spec entry and the files implementing those; its key is "
            "the spec entry it is anchored to, plus `-T` (`S-01-T`) -- and that key is a "
            "key only, never an entry identifier, so pass it as the key. "
            "Its `write_set` is module PATHS, and those paths are NOT "
            "exclusive: a file implementing several spec entries is written "
            "by several units. `overlap` names the units this one shares a "
            "file with. Here it is not an order (it feeds no wave); on the "
            "tracker Ship orders them, earlier (wave, then id) first, as "
            "native blocked_by -- so it is reported separately from `follows`. "
            "`file_scope` is the other half of that: for each file in the "
            "write set, the other contracts it must eventually serve, with "
            "bodies. Read it before designing anything. A unit is one "
            "contract but a file is not, and whichever unit reaches a file "
            "first decides its shape for all of them. "
            "Also carries the entries "
            "with full bodies, ONE justification chain for the whole unit -- every "
            "entry in a unit shares an anchor and so an ancestry -- a "
            "spine-only read set "
            "of what it depends on elsewhere, "
            "`follows` -- the units this one waits on -- and `size`, for "
            "deciding how many units one session should take. A unit holding "
            "test "
            "modules is one of those: the unit implementing a spec entry "
            "follows the unit holding the scenarios derived from it, which is "
            "how "
            "documentation-first, tests-second, code-last is ordered rather "
            "than asked for. `tests` lists the scenarios judging this unit "
            "that exist as files, with the paths to run; `tests_pending` "
            "lists the ones written but not yet built, which are not yet "
            "expected to pass. Computed from the live graph, so it answers "
            "what to build now; the stored cut is get_units. Refused if the "
            "graph is unsound.",
            "GET",
            "/projects/{project}/units/{entry}",
            {
                "project": s,
                "entry": {
                    "type": "string",
                    "description": "A unit key as the listing reports it "
                    "(`S-01`, `S-01-T`), or any entry the unit contains "
                    "(`S-01`, `T-30`). Iterating the listing's keys is the "
                    "normal use and works for both kinds of unit.",
                },
            },
            ("project", "entry"),
        ),
        tool(
            "get_units",
            "The current cut -- the work units a person last decided to cut "
            "the project into -- plus `drift`, how far the live graph has "
            "moved since, and the live projection itself. Drift is one shape "
            "rather than a vocabulary: each group names what a set of units "
            "`was` and what it is `now`, so a split reads as one was and two "
            "now, a merge the reverse, and an empty `now` means gone. That is "
            "what answers whether a piece of work is still the same piece. "
            "Both the cut and the live projection carry `edges` -- what waits "
            "on what, the contract a consumer honours -- and `overlap`, which "
            "units share files. Edges order the projection; overlap does not, "
            "but Ship orders it on the tracker (wave, then id). "
            "`waves` is a view over the edges, with test units shown "
            "immediately before the work they precede.",
            "GET",
            "/projects/{project}/units",
            {"project": s},
            ("project",),
        ),
        tool(
            "list_cuts",
            "Every cut taken, oldest first, headers only. Which cut a piece "
            "of work came from is answerable only because this exists -- the "
            "graph cannot recover it.",
            "GET",
            "/projects/{project}/units/cuts",
            {"project": s},
            ("project",),
        ),
        tool(
            "declare_module",
            "Record which spec entries -- or which test entries -- a module "
            "implements. The bottom layer's backlink: code is not an entry in "
            "this graph, so this is the only thing tying a file to the "
            "reasoning that produced it. Replaces rather than merges: "
            "declaring an empty list removes the module. Spec and test "
            "identifiers are accepted, but never together in one module: a "
            "a unit's write set is every module implementing ITS OWN "
            "entries, so a file claiming both kinds would put the test file "
            "inside the implementation unit's write set -- letting the agent "
            "edit the tests that judge it. "
            "A module claiming an architecture entry is refused outright -- "
            "it has skipped the layer that says how. `path` is the file, "
            "repository-relative, and is what a work unit hands out as its "
            "write set. Many files? Send `modules: [{path, implements}]` "
            "instead of `path`/`implements`: one call, applied atomically "
            "(one bad row refuses all). `closes_issue` (issue ids) resolves "
            "those issues in the same call, and is refused unless each "
            "issue's target is among the declared `implements`.",
            "POST",
            "/projects/{project}/modules",
            {"project": s, "path": s, "implements": strings,
             "modules": {"type": "array", "items": {
                 "type": "object",
                 "properties": {"path": s, "implements": strings},
                 "required": ["path", "implements"]}},
             "closes_issue": strings},
            ("project",),
        ),
        tool(
            "list_modules",
            "Every module backlink, and every relation computable from "
            "it. Each row carries `slices` -- which slices the file reaches, "
            "most-represented first, because a file may serve more than one "
            "and a single value would be an assertion rather than a fact -- "
            "and one link direction: `covers` on a test file (the "
            "implementation files holding the contracts its tests judge) or "
            "`covered_by` on an implementation file (the test files judging "
            "its contracts). Both are computed from the graph and stored "
            "nowhere, so they cannot fall out of step with `implements`. "
            "Three reports: `untested`, contracts nothing says how to "
            "falsify; `unimplemented_tests`, tests written but not yet "
            "built, which order nothing and are not yet expected to pass; "
            "and `uncovered_tests`, test files judging a contract nobody has "
            "built. For spec entries no module implements, read "
            "`unimplemented` from get_units -- an entry nothing implements "
            "is exactly an entry in no work unit.",
            "GET",
            "/projects/{project}/modules",
            {"project": s},
            ("project",),
        ),
        # The generated spec view (docs/SPEC_VIEW_CONTRACT.md). mu-spec never
        # writes a page; a view session does, through submit_view_generation.
        tool(
            "get_view_overview",
            "Everything the spec view's Overview draws, in one read: the "
            "corpus status (gates, findings by kind, unserved, unassigned "
            "tests, what waits on a person, stale pages), live entries per "
            "layer, the I entries verbatim, every slice in reading order with "
            "its B/A/S counts, deepest layer reached and test count, plus the "
            "latest authored slots (intent, slice one-liners, which slice "
            "slots are explained, topics) with their stale marks, the latest "
            "generation, unread counts, the read mark and any pending "
            "regenerate request. Each slice and topic carries `shape` (3, 4 or "
            "null); topics also `question`, `backlinks`, `removed_links` and, for a "
            "slice, `coverage` {behaviour, architecture: {cited, total}, missing} (reported only); "
            "`status.same_visual_kinds` reports pages alike (never refused). "
            "Every number is computed on this call.",
            "GET", "/projects/{project}/view/overview", {"project": s}, ("project",),
        ),
        tool(
            "get_view_coverage",
            "The behaviour -> test matrix: every live behaviour with the "
            "number of live tests reachable down B -> A -> S -> T, untested "
            "first, plus totals and unassigned tests. Computed.",
            "GET", "/projects/{project}/view/coverage", {"project": s}, ("project",),
        ),
        # Both a button and a tool, on purpose (Andrey 12-23): a person asks
        # from the page, an agent from MCP or Telegram. It only records a
        # request; a second ask while one is pending returns the same one.
        tool(
            "request_view_regenerate",
            "Regenerate the spec view: mu-spec sweeps the corpus against the "
            "last run and records run `vr-N` (= generation N) with its work "
            "items -- `slots` always, a `slice:<name>` per slice that is new, "
            "changed since, or stale, a `topic:<id>` per topic whose cites "
            "moved. Sessions run elsewhere claim the items. While a run is "
            "open, asking again returns it (`replayed: true`). Refused when "
            "the project has no intent entries. `full: true` plans EVERY page, "
            "changed or not (e.g. after the page prompts changed). `only: "
            "[\"slice:<name>\" | \"topic:<id>\"]` plans exactly those pages and "
            "nothing else -- the way to ask for one page to be redone -- with an "
            "optional `comment`: what is wrong with the page or what to change, "
            "handed to the session that rewrites it. A targeted ask while a run "
            "is open is refused (ask again when it completes). mu-spec writes "
            "no page itself.",
            "POST", "/projects/{project}/view/requests",
            {"project": s, "kind": {"type": "string", "enum": ["regenerate"]},
             "full": {"type": "boolean"},
             "only": {"type": "array", "items": {"type": "string"}},
             "comment": {"type": "string"}},
            ("project", "kind"),
        ),
        tool(
            "list_view_requests",
            "The spec view's regenerate runs: each `{id, n, at, status: open|"
            "complete, items: [{id, kind, target, status: open|claimed|done}], "
            "done, total}`.",
            "GET", "/projects/{project}/view/requests",
            {"project": s, "status": {"type": "string", "enum": ["open", "complete"]}},
            ("project",),
        ),
        tool(
            "define_view_topic",
            "Create, update or retire a CUSTOM spec-view topic -- only on a "
            "person's request (Andrey 12-23: every slice is already its own "
            "topic; custom ones are added on request, never invented). "
            "`id` lowercase letters/digits/'-', never a slice name and never "
            "a retired id; `title` <= 80; `line` <= 160; "
            "`slice` the slice it sits under (omit for project-wide); "
            "`entries` the live entries it is about -- a change to any of them "
            "regenerates this topic and no other. `retire: true` with `id` "
            "removes it. The page is written by a page session on the next "
            "regenerate.",
            "POST", "/projects/{project}/view/topics",
            {"project": s, "id": s, "title": s, "line": s, "slice": s,
             "entries": {"type": "array", "items": {"type": "string"}},
             "retire": {"type": "boolean"}},
            ("project", "id"),
        ),
        tool(
            "claim_view_work",
            "A view session's first call: take the oldest open work item of "
            "your kind -- `slots` (view.slots: intent, changes, slice index, "
            "topic list) or `page` (view.pages: one slice or topic page) -- "
            "across all projects. Returns `{project, run, n, item, kind, "
            "target, scope}`, or `{item: null}` when nothing waits. The scope "
            "is everything you read: see get_view_scope. A claim older than "
            "an hour is taken over.",
            "POST", "/view/work/claim",
            {"kind": {"type": "string", "enum": ["slots", "page"]}, "session": s},
            ("kind",),
        ),
        tool(
            "get_view_scope",
            "Exactly what one work item's session reads, and nothing more: "
            "`read` (entry ids by layer -- for a slice its entries and their "
            "tests, for a topic its cites one hop out, for slots the I and B "
            "layers), `changed` (ids in that scope created or retired since "
            "the previous run, each with its live successor `now` and `area`; "
            "null on the first run), `stale` (the page's cites retired since "
            "it was written), `page` (the stored slot, to update rather than "
            "rewrite). A page item also gets `topics` [{id, kind, title, "
            "question}] (what a v4 page may link to) and `visual_kinds` {page: "
            "[kind]} (the kinds other pages use; make yours differ), and `glossary` (the "
            "project's core terms: use them, defined the same way), and for a slice page "
            "`uncovered` (its B and A entries the page does not yet explain). Read the "
            "ids with get_context (ids=..., detail as needed).",
            "GET", "/projects/{project}/view/scope",
            {"project": s, "run": s, "item": s}, ("project", "run", "item"),
        ),
        tool(
            "submit_view_generation",
            "Submit your claimed work item into its run (`run`, `item`): a "
            "`slots` item writes only intent, changes, slice_index and glossary; a "
            "`slice:<name>` or `topic:<id>` item writes only that slot. A slot "
            "not sent keeps its last version. Topics are never named here: "
            "every slice IS its own topic (its `slice:<name>` page), and "
            "custom topics are defined on request (define_view_topic). The "
            "item closes; the run completes when all are done. Slots: "
            "`intent` {headline, body:[para], cites}; `changes` [{area: slice|"
            "'project', text, cites}] (never on the first generation); "
            "`slice_index` {order:[slice], lines:{slice:{text, cites}}}; `glossary` "
            "[{term, means, cites}] (1-16 core terms in plain words: term 40, means 240); "
            "`slice:<name>` and `topic:<id>` are topic pages. WRITE v4 (contract "
            "§3b, get_doc 'spec_view_contract'; the visual is a kit spec, get_doc "
            "'kit'): {lead:{question, answer, cites}, sections:[{question, "
            "caption, cites, details?, visual?:<kit spec>, fallback?:<static "
            "diagram>, noVisual?:{reason}, deeper?:<custom topic>}], links?:"
            "[{target, why}], intro?:{body:[para] (1-5, <= 1200), visual?: any kit kind but sim, cites}} "
            "(v5: the problem first; a slice page title is the slice name). v4 caps: lead question 240 (one sentence, '?'), "
            "answer 240 (one sentence), section question 120 ('?'), caption 360 "
            "and <= 3 sentences, details 1500, why/reason 160, 1-12 sections, at "
            "most 1 in 5 without a visual, a sim needs a static fallback, note + "
            "entries on every node and actor, every entry live, href "
            "'#/topic?page=<id>' of a live topic. The older v3 shape is still "
            "accepted: {blocks:[block], "
            "illustration?:{srcdoc, controls}}. A diagram is a CHAIN {nodes:[{label}], "
            "edges:[{label}], cites} with one edge fewer than nodes; a rule is "
            "{name, says, cites} (a case is a rule row); a block is {type: "
            "text|diagram|rules, title, ...}. Every text item cites >= 1 live "
            "entry; cites go in `cites`, never an identifier in the reading "
            "text. Caps (chars): headline 120, intent body 2400, change line "
            "160 (1400 total), slice line 240, diagram "
            "400, blocks 4000 per page, "
            "block title 80, controls 200, srcdoc 60000. Never write a number "
            "a reader could get from the graph: counts are computed on load. "
            "One refusal (a 400 naming slot and rule) refuses the whole "
            "generation; nothing is stored.",
            "POST", "/projects/{project}/view/generations",
            {"project": s, "run": s, "item": s, "slots": {"type": "object"}},
            ("project", "run", "item", "slots"),
        ),
        tool(
            "list_view_generations",
            "Every spec-view generation, newest first: `{n, at, covered, "
            "in_response_to, read_at, changes}`, each change line with a "
            "computed `scope` {layers, entries, areas} from its cites.",
            "GET", "/projects/{project}/view/generations", {"project": s}, ("project",),
        ),
        tool(
            "get_view_pages",
            "Every authored spec-view slot as of generation `as_of` (default "
            "the latest): per slot `{n, value, stale}`, where `n` is the "
            "generation that wrote it and `stale` lists each cite retired "
            "since, with its live successor (`now`) and that successor's "
            "slice (`area`). A page slot also carries `section_stale` (one "
            "stale list per v4 section), `removed_links` (targets no longer "
            "live) and `backlinks` [{from, why}] (pages pointing here). Read "
            "this before regenerating: re-write only stale or moved slots.",
            "GET", "/projects/{project}/view/pages",
            {"project": s, "as_of": {"type": "integer"}}, ("project",),
        ),
        tool(
            "get_plan",
            "The spec-level diff since a mark, resolved into a write set "
            "(modules implementing a changed entry -- editable) and a read "
            "set (modules that consumed a changed meaning but did not "
            "themselves change -- context only). `since` is the `mark` a "
            "previous plan returned; omit it for a first iteration, where the "
            "whole spec layer is the diff. This is the planner's input, and "
            "deliberately NOT a git diff: reasoning from code makes code the "
            "source of truth and the spec layer decorative within a few "
            "cycles. Refused while the graph is unsound.",
            "GET",
            "/projects/{project}/plan",
            {"project": s, "since": {"type": "integer"}},
            ("project",),
        ),
        tool(
            "audit_diff",
            "Compare the files actually touched against the write set that "
            "was declared. This is where a git diff belongs -- afterwards, as "
            "evidence rather than as input. YOU run git and pass the paths in "
            "`touched`; this unit never executes anything. Pass "
            "`editable_paths`, or pass `since` and let it derive them. A file "
            "touched outside the set is a gate failure: either the planner "
            "missed a dependency or the executor freelanced.",
            "POST",
            "/projects/{project}/audit",
            {
                "project": s,
                "touched": strings,
                "editable_paths": strings,
                "since": {"type": "integer"},
            },
            ("project", "touched"),
        ),
        tool(
            "record_audit",
            "Record that you ran an audit, once per run, as soon as it ends. "
            "Record a PASS too: an audit that found nothing leaves no other "
            "trace, and an unrecorded pass is indistinguishable from an audit "
            "that never ran. `scope` is what you audited -- entry ids and/or "
            "`slice:<name>`. `layer` is the layer letter you audited, or "
            "`slice`, `final` or `delta`. `questions` are the ids of the "
            "audit questions you asked (e.g. S1, T4). `outcome` is `pass` or "
            "`flagged`; when flagged, raise each problem with raise_issue "
            "FIRST and list the iss-NNNN ids in `issues` (empty on a pass). "
            "The one exception is a `slice` audit, whose findings go to a "
            "person rather than onto entries: it may flag with no issues if "
            "`note` says what was flagged. `note` is optional free text "
            "otherwise. "
            "`auditor` and `run_id` are free text naming you and the run. "
            "This stores references only: it never judges, scores or gates "
            "anything, and refuses only a name that does not exist. Read "
            "audits back with list_events, kind `audit`." + SHORT,
            "POST",
            "/projects/{project}/audits",
            {
                "full": boolean,
                "project": s,
                "scope": strings,
                "layer": enum(AUDIT_LAYERS),
                "questions": strings,
                "outcome": enum(AUDIT_OUTCOMES),
                "issues": strings,
                "note": s,
                "auditor": s,
                "run_id": s,
            },
            ("project", "scope", "layer", "outcome"),
        ),
        tool(
            "review_layer",
            "Read one layer with each entry's justification chain, what "
            "serves it, and the comments attached to it -- so a reviewer sees "
            "the decision and what it claims to serve in one place. `layer` "
            "is one of " + ", ".join(f"{l} ({LAYER_NAMES[l]})" for l in layers)
            + ". T reads the scenarios, which is where the second source of "
            "truth gets reviewed. `gates` is the check_gates report narrowed "
            "to the entries on this page; at S, `missing_member` is where "
            "sibling contracts disagree on a shared interface. Paged: a reply stays "
            "under `max_chars` (default 60000; 0 for no cap) and gives "
            "`next_after` -- pass it back as `after` for the next page; null "
            "means the last page. Pass `slice` to read one column at a time.",
            "GET",
            "/projects/{project}/review",
            {"project": s, "layer": enum(layers), "slice": s, "after": s,
             "max_chars": {"type": "integer"}},
            ("project", "layer"),
        ),
        tool(
            "get_spine",
            "Every entry's identifier, one-line title and all three edge "
            "lists, with no bodies. Load this first, decide from the "
            "structure what you need, then fetch those bodies by identifier. "
            "`layer` is one of " + ", ".join(
                f"{l} ({LAYER_NAMES[l]})" for l in layers)
            + "; omit it for the whole graph. Filtering to T is how you see "
            "which scenarios already exist before writing more.",
            "GET",
            "/projects/{project}/spine",
            {"project": s, "layer": enum(layers)},
            ("project",),
        ),
        tool(
            "get_entry",
            "One entry's full body, its parents, and what derives from it. "
            "`view=interface` gives the header plus the interface (S/T: "
            "every code fence and the Imports/Errors lines; I/B/A: the first "
            "paragraph); `view=header` the header alone. Every view carries "
            "`rendered` (a test's file, a spec's modules), `stranded_by` "
            "(retired parent -> its live head) and `outdated` ({root, via} "
            "when a stranded entry lies upstream). `history=false` turns a "
            "retired id into a stub naming its `live_head`.",
            "GET",
            "/projects/{project}/entries/{id}",
            {"project": s, "id": s, "view": enum(service.ENTRY_VIEWS),
             "history": {"type": "boolean"}},
            ("project", "id"),
        ),
        tool(
            "check_gates",
            "Soundness (blocks work) and completeness (the to-do list; "
            "blocks nothing). Every finding carries a `remedy`. **Blocking**: "
            "`orphan`, `bad_dependency`, `dependency_cycle`, `stranded` (a "
            "parent was retired; the finding names its live head -- "
            "re-derive: restate, or reaffirm if it still holds), `bad_import` "
            "(an Imports name with no depends_on edge), `missing_section` (a "
            "new S without its interface fence or `Interface: none`), and, "
            "refusing cuts not amendments, `bad_module_import` and "
            "`undeclared_path`. **Reported**: `unserved`, `untested`, "
            "`no_imports_line`, `imports_id`, `missing_member` (a fence "
            "reads `X.y` that no dependency's fence declares), "
            "`split_ownership` (one per file), `two_successors`, "
            "`undeclared_test_path`, `unplaced` (a live B/A/S in no slice once "
            "slices exist -- place_entries), and `no_module` (also refuses the cut: "
            "no work unit could carry it). `retired_mention` comes back in "
            "`cosmetic` only when `kinds` names it. A kind no longer "
            "computed comes back in `dropped` when named. "
            "`summary=true` returns the blocking findings in full and every "
            "other kind as `counts` per kind; `kinds` (comma list) returns "
            "the named kinds in full (with summary: as well as the blocking "
            "ones). `scope` (a slice, or a layer letter I|B|A|S|T) narrows "
            "the lists; `sound`/`complete`/`clean` always describe the whole "
            "project.",
            "GET",
            "/projects/{project}/gates",
            {"project": s, "summary": {"type": "boolean"}, "kinds": s, "scope": s},
            ("project",),
        ),
        tool(
            "submit_proposal",
            "Submit a proposed slicing for ratification: a mapping of slice "
            "name to the entry identifiers it would own, and a note carrying the rationale. Creates nothing -- a "
            "partition is not a partition until a human rules on it. While a "
            "proposal is pending no further slicing session is dispatched. "
            "An entry proposed for two slices is refused here rather than at "
            "the ratification gate.",
            "POST",
            "/projects/{project}/slicing/proposal",
            {"project": s, "proposal": {"type": "object"}, "note": s},
            ("project", "proposal"),
        ),
        tool(
            "get_proposal",
            "The slicing proposal currently awaiting ratification, if any, "
            "with the note that came with it and the reason the last one was "
            "rejected. `status` is 'pending' or 'none'.",
            "GET",
            "/projects/{project}/slicing/proposal",
            {"project": s},
            ("project",),
        ),
        tool(
            "list_projects",
            "Every project this unit holds, and `rows` (omit with "
            "`rows=false` for names only): per "
            "project its state (drafting / ready / implementing / implemented; "
            "`checking` until soundness is known), open issues and the oldest's "
            "age, open work units (from GitHub when `checked_at` is set), size "
            "and last write -- the /stats row.",
            "GET",
            "/projects",
            {"rows": {"type": "boolean"}},
        ),
        tool(
            "get_emission",
            "How far an emission of this project's work units into its issue "
            "tracker has got, and what previous runs created. `running` says "
            "whether one is in flight; when it is, `processed` of `total` is "
            "the progress and `phase` is `creating` or `wiring`. That run "
            "status is in memory and a restart erases it. The durable answer "
            "for a run id is its lifecycle event: done = a `tickets_emitted` "
            "event with that `run_id`, failed = a `ship_failed` event with "
            "that `run_id` (`error` or `reason`), both read with list_events "
            "(`GET /projects/{project}/events?kind=...`) and both surviving a "
            "restart. `all=true` adds `emissions`, the completed runs from "
            "the durable emission log. `already` maps the units "
            "of the CURRENT cut that have issues to those issues -- so the "
            "number a run would newly create is the cut's units minus these, "
            "which is not the same as the unit count and is the number worth "
            "knowing before starting one. `token` says whether this unit holds "
            "a tracker token at all -- a boolean, never the value, and the one "
            "precondition nothing in the project can answer. `build` is the "
            "commit this process serves (null if unknown). `shipped` is what a "
            "`shipped` press would create (`create`, keys) and how many units it "
            "would hold (`held`), null while a run is in flight. "
            "`unassigned_tests` (T ids no test module declares, so no test "
            "unit carries them) and `undeclared_test_paths` (`[{t, path}]`, "
            "files a T names that no module declares, so no write set can "
            "create them) are what this press would ship without tests; "
            "always present, empty when clean, never a refusal. Starting an "
            "emission is a person's decision and is not offered here -- "
            "except under a delegation, through auto_ship. `journal` (the "
            "last `tail` Ship journal rows, default 20: every tracker write, "
            "before and after) and `holds` (issues a `mu-spec:editing` hold "
            "may still sit on) are read from the journal, never GitHub; "
            "`all=true` without `tail` leaves them out.",
            "GET",
            "/projects/{project}/emit",
            {"project": s, "tail": {"type": "integer"}, "all": {"type": "boolean"}},
            ("project",),
        ),
        tool(
            "check_ship_access",
            "Ask GitHub, now, whether this unit's token is live and can write "
            "to the project's repository -- before a Ship or an auto_ship. "
            "`ok` true means both; otherwise `reason` says which failed: no "
            "token, no repo, a token GitHub rejects (expired, revoked, "
            "mistyped), a repo the token cannot see, or read-only access "
            "(issues carry labels, which need write access). Also `identity` "
            "(the account issues will be authored by) and `push`. Read-only: "
            "it changes nothing and refuses nothing. The token is never "
            "returned.",
            "GET",
            "/projects/{project}/emit/check",
            {"project": s},
            ("project",),
        ),
        tool(
            "get_test_rules",
            "This project's rules for NEW test entries. `test_rules.harness` "
            "true means every new or rewritten T must carry a `Harness:` line "
            "naming what the scenario runs in (a fixture, launcher, store "
            "builder or fake a spec entry declares, or `Harness: none`); a T "
            "without it is refused. Stored entries are never checked. Who set "
            "it (`actor`), when (`at`) and why (`note`). `test_rules.acceptance` "
            "true (B+C) means: a new T derives from one B and checks its promise "
            "on the public surface, no new T derives from an S, an old T on "
            "an S is never patched (fold it into its S's `Tests:` and retire "
            "it), a new or rewritten S carries a numbered `Tests:` clause, "
            "and `untested` asks of B. Setting it is a person's decision and is not offered here.",
            "GET",
            "/projects/{project}/test-rules",
            {"project": s},
            ("project",),
        ),
        tool(
            "get_acceptance_context",
            "Everything an acceptance-test author reads for one behaviour "
            "promise, in one call, bodies included: `behaviour` (the B), "
            "`depends_on` (the B entries it depends on, as context, not under "
            "test), `harness` (the S entries declaring the harness `Harness "
            "<name>:` -- `harness` given, else every name its existing "
            "acceptance tests' `Harness:` lines give), `harness_reads` (what "
            "those S depend on or mention, one hop: the wire and the answer "
            "shapes), `scenarios` (its live acceptance tests, so you do not "
            "repeat one) and `unresolved` (named harnesses no live S declares). "
            "Write tests against the public surface only, through that harness.",
            "GET",
            "/projects/{project}/acceptance-context",
            {"project": s, "id": s, "harness": s},
            ("project", "id"),
        ),
        tool(
            "get_delegation",
            "Whether a person has delegated Ship for this project to agents: "
            "`delegation.enabled`, with who granted or revoked it (`actor`), "
            "when (`at`) and their `note`. Never granted reads as "
            "`enabled: false`. Granting is a person's decision and is not "
            "offered here; check this before calling auto_ship.",
            "GET",
            "/projects/{project}/delegation",
            {"project": s},
            ("project",),
        ),
        tool(
            "auto_ship",
            "Cut the project and Ship it, on your own judgement, under a "
            "person's standing delegation (D2). Use it after a repair you "
            "made at S or T to units already on the tracker. It does "
            "nothing and answers 409 unless ALL hold, reported per name in "
            "`conditions` and listed in `failed`: `delegation` (granted and "
            "not revoked), `ready` (repo set, token held, no press in "
            "flight), `gates` (graph sound, modules declared, no dead-end "
            "citation, no loop in the units' own edges, no shipped unit "
            "waiting on a blocker with no live issue), `st_only` (since the "
            "cut the last press shipped, no I, B or A entry was added or "
            "superseded), `shipped` (every unit the change touches -- "
            "entries or edges -- already has an issue) and `tests_assigned` "
            "(no live T is in no test module -- `unassigned_tests` -- and no "
            "T names a file no module declares -- `undeclared_test_paths`, "
            "`[{t, path}]`; declare_module them first). A refusal is final "
            "for you: it is the person's press, so stop and say which "
            "condition failed, never work around it. When all hold it takes "
            "a cut and presses Ship exactly as the person's buttons do, "
            "except that it never creates an issue for a unit with none: "
            "it edits, follows up and withdraws. Answers 202 with a `run_id` "
            "(progress via get_emission) and `cut_seq`. Every finished run "
            "writes exactly one lifecycle event carrying that `run_id`: done "
            "= a `tickets_emitted` event, failed (it raised, `error`, or "
            "refused, `reason`) = a `ship_failed` event. Read them with "
            "list_events (`GET /projects/{project}/events?kind=tickets_emitted` "
            "or `?kind=ship_failed`); both survive a restart, while the "
            "in-flight run status in get_emission does not. `note` is kept "
            "on the cut and the `auto_ship` event.",
            "POST",
            "/projects/{project}/auto_ship",
            {"project": s, "note": s},
            ("project",),
        ),
        tool(
            "get_labels",
            "The labels added to every issue this project's work units become "
            "-- on top of the per-unit ones naming the anchor, the kind and "
            "each slice. Project-wide operating config, typically naming the "
            "team a consumer admits work for, and the reason a consumer can "
            "have one admission rule covering both generated issues and ones "
            "a person filed by hand. Also `pickup`: the labels a consumer adds "
            "when it picks an issue up. An issue carrying one is never edited "
            "or closed by a Ship, and with none configured nothing is edited. "
            "Ship itself puts `mu-spec:editing` on an issue while it rewrites "
            "it; a consumer skips an issue carrying it.",
            "GET",
            "/projects/{project}/labels",
            {"project": s},
            ("project",),
        ),
        tool(
            "get_repo",
            "The repository this project's work units become tickets in, as "
            "`owner/name`. `null` means none is configured, which is a normal "
            "answer and not a fault -- but nothing can be emitted until one "
            "is. Check this before assuming an emission failed for some more "
            "interesting reason. Setting it is a deployment decision and is "
            "not offered here.",
            "GET",
            "/projects/{project}/repo",
            {"project": s},
            ("project",),
        ),
        tool(
            "list_docs",
            "Index of this unit's own documentation: name, title, summary, size.",
            "GET",
            "/docs",
            {},
        ),
        tool(
            "get_doc",
            "One of this unit's documents, as Markdown. Names come from list_docs.",
            "GET",
            "/docs/{name}",
            {"name": s},
            ("name",),
        ),
    ]


def _config() -> list[dict[str, Any]]:
    """Every environment variable this unit reads, and what happens without it.

    `units.yaml` records what has been *set*. It cannot record what the unit
    *needs*, so a variable nobody has set yet is invisible to the node -- which
    is why nothing on the gateway's dashboard could show that mu-spec wants a
    PAT. This is the missing half.

    Hand-written, like `_tools()`: each entry needs a description a person can
    act on, and `required` is a judgement -- it means the unit cannot do some
    part of its job without the value, not that the value has no default.
    Deriving the list by scanning for `os.environ` would produce names and no
    reasons. Completeness *is* mechanical, so a test checks that against the
    source instead; a list that has drifted from what the code reads tells the
    same lie forever, and that is the only way this endpoint does harm.

    No value is ever carried here, and there is no write path. Setting a value
    is the gateway's job; a unit that configured itself would be answering a
    question nobody asked it, and one that read its own secret back out over
    HTTP would have turned a declaration into a leak.
    """

    def var(name, description, required=False, secret=False, default=None):
        return {
            "name": name,
            "description": description,
            "required": required,
            "secret": secret,
            "default": default,
        }

    return [
        var(
            service.TOKEN_ENV,
            "Personal access token used to create GitHub issues from a cut's "
            "work units. Needs the `repo` scope, since it writes issues and "
            "their dependencies. Without it emission is refused and "
            "GET /projects/{project}/emit reports `token: false`, so the Ship "
            "panel greys the button rather than failing at the press.",
            required=True,
            secret=True,
        ),
        var(
            "MU_SPEC_PORT",
            "Port this unit listens on. The gateway injects it; the default "
            "is what makes `python -m mu_spec.main` work with no gateway.",
            default="9006",
        ),
        var(
            "MU_SPEC_HOST",
            "Interface this unit binds. Loopback by default, because the "
            "gateway is the only thing that should be able to reach it.",
            default="127.0.0.1",
        ),
        var(
            "HOLONIC_STATE_DIR",
            "The directory this unit keeps its private storage under: the "
            "graph lives in <dir>/projects. The gateway injects it and creates "
            "it before this process starts. Not required only because there is "
            "a relative fallback for running standalone -- in the node, a "
            "wrong value writes an append-only graph somewhere nobody will "
            "look for it.",
            default="state",
        ),
        var(
            "MU_SPEC_ROOT",
            "Overrides the projects directory outright, ignoring "
            "HOLONIC_STATE_DIR. For running against a copy of a graph; unset "
            "in the node.",
        ),
        var(
            "MU_SPEC_PROMPTS_DIR",
            "Directory backing GET /prompts/<tier> -- this unit's "
            "self-description as a peer reads it. Absent, the tiers 404 and "
            "nothing else is affected.",
            default="prompts",
        ),
    ]


def _skills() -> dict[str, Any]:
    """The skills an effort against this unit expects to exist.

    None of them ship from here. Skills have no sharing standard in this
    system yet, and a unit that started shipping them would be setting that
    standard by accident. This declares the dependency and leaves obtaining
    it to whoever assembles the session -- the same way `peers.json` names
    units without carrying them.
    """
    def skill(name, why):
        return {"name": name, "why": why, "shipped_by_this_unit": False}

    return {
        "unit": UNIT_NAME,
        "prompt": "/prompts/wayfinding",
        "skills": [
            skill(
                "wayfinder",
                "Charts an effort as a map of decision tickets and works "
                "them one at a time. User-invoked: a person runs it, and it "
                "drives everything this unit stores.",
            ),
            skill(
                "grilling",
                "Settles what somebody actually means. The default way a "
                "decision gets resolved, and what replaced this unit's own "
                "intake interview.",
            ),
            skill(
                "domain-modeling",
                "Keeps a glossary of what the words mean. Complementary: "
                "this unit holds claims, that holds definitions.",
            ),
            skill(
                "research",
                "Resolves a fact a decision waits on, unattended. The one "
                "kind of ticket that needs no human in the loop.",
            ),
            skill(
                "prototype",
                "Answers 'how should it behave' with something cheap to "
                "react to, when arguing about it in prose is slower.",
            ),
        ],
    }


def _actions() -> list[dict[str, Any]]:
    """The second manifest: what a PERSON may press and an agent is never
    offered. Discovery never reads this -- nothing here becomes an MCP
    tool, and that is the one property to protect if this is refactored.

    Every POST the dashboard makes must appear here, and the cost of
    forgetting one is not a visible error: the node's proxy refuses an
    undeclared path with **405 before this unit is ever contacted**, so the
    button is dead, this unit's logs show nothing, and the page has no
    request to report on. `set_repo` and `emit_tickets` were both missing
    for exactly as long as it took someone to press them -- the whole Ship
    panel was unreachable through the node while every test here passed and
    a direct call to the unit worked. A test now asserts this list against
    the page in both directions.

    Declared paths are templates, spelled exactly as the routing table
    spells them -- the node matches `{name}` against one segment and never
    across a slash.

    This list is the whole surface a framed dashboard can write through,
    and it is bounded by nothing except this list. Do not add a path here
    to make something convenient. In particular `submit_amendment` is the
    pipeline's own write path and belongs to an agent citing a request,
    never to a button.

    What this buys, exactly: it is as strong as leaving a capability out
    of `/tools` already was -- not offered to the model -- and not one
    step stronger. A caller with a shell reaches this unit on loopback
    regardless. What it decides is which path is the supported one, and
    the supported one is audited.
    """
    return [
        {
            "name": "cut_units",
            "description": (
                "Cut the project into work units and record it as the cut "
                "work comes from. A person's decision and never automatic: "
                "every gate can be green while the author is still revising, "
                "and a projection that recomputed itself would move units "
                "under someone mid-sentence. Re-cutting is free. Refused "
                "only if the graph is unsound, or if no modules are declared "
                "-- a cut with no write sets is a list of entries nobody can "
                "be handed."
            ),
            "method": "POST",
            "path": "projects/{project}/units/cut",
            "input_schema": {
                "type": "object",
                "properties": {"note": {"type": "string"}},
            },
        },
        {
            "name": "ratify",
            "description": (
                "Ratify the pending slicing proposal, turning it into this "
                "project's slices. Refused if no proposal is pending, or if "
                "the cut would break the slice structure."
            ),
            "method": "POST",
            "path": "projects/{project}/slicing/proposal/ratify",
            "input_schema": {"type": "object", "properties": {}},
        },
        {
            "name": "reject",
            "description": (
                "Reject the pending slicing proposal. The note is kept and "
                "shown to the next slicing session as `last_rejection`, so "
                "it does not propose the same cut again."
            ),
            "method": "POST",
            "path": "projects/{project}/slicing/proposal/reject",
            "input_schema": {
                "type": "object",
                "properties": {"note": {"type": "string"}},
            },
        },
        {
            "name": "set_repo",
            "description": (
                "Point this project at the repository its work units become "
                "issues in, or clear it with null. A deployment decision and "
                "a person's to make, which is why it is a control here and "
                "never a tool: an agent that could repoint a project would "
                "choose where several hundred issues land. Accepts "
                "'owner/name' or a github.com URL to take one from, and "
                "reports what was stored rather than what was sent."
            ),
            "method": "POST",
            "path": "projects/{project}/repo",
            "input_schema": {
                "type": "object",
                "properties": {"repo": {"type": ["string", "null"]}},
                "required": ["repo"],
            },
        },
        {
            "name": "set_labels",
            "description": (
                "Replace the labels added to every issue this project emits, "
                "or clear them with an empty list. Project-wide rather than "
                "per-unit on purpose: which team owns a piece of work is an "
                "operating decision, and this graph is append-only, so a team "
                "recorded against a unit would outlive the arrangement that "
                "put it there. Because these are ordinary labels, the same "
                "one can be applied by hand to an issue this unit never "
                "generated -- which is what lets a consumer have one "
                "admission rule instead of two paths. Optional `pickup`: the "
                "labels the consumer adds when it picks an issue up; omitted "
                "leaves them as they are, [] clears them."
            ),
            "method": "POST",
            "path": "projects/{project}/labels",
            "input_schema": {
                "type": "object",
                "properties": {
                    "labels": {"type": "array", "items": {"type": "string"}},
                    "pickup": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["labels"],
            },
        },
        {
            "name": "emit_tickets",
            "description": (
                "Make the repository say what the current cut says "
                "(docs/TICKETS.md): create issues for new units within the "
                "horizon, edit in place an issue whose content changed and "
                "nobody has picked up, withdraw one whose unit left the cut, "
                "and report every picked-up issue instead of touching it. "
                "One live issue per unit across every cut, so a re-run or a "
                "new cut that says the same thing creates nothing. `waves` is "
                "the horizon: how many waves still holding an unshipped unit "
                "get issues in this press, or \"shipped\" for what work already "
                "out waits on, what its tests import, and new leaves whose "
                "blockers are out; omitted means all. `unit` presses one work "
                "unit only: created or edited, its orders wired, nothing else "
                "written -- the probe before a full batch. `build` is the commit "
                "the press was checked against; another build answering refuses "
                "(409). Refused too, before any write, when the token has no push "
                "access and so every label would be dropped. Answers "
                "immediately with a run id; progress is read back from GET "
                "on the same path. When the run finishes it writes one "
                "lifecycle event with that `run_id`: `tickets_emitted` when "
                "done, `ship_failed` (`error` or `reason`) when it raised or "
                "refused -- `GET /projects/{project}/events?kind=...`; both "
                "survive a restart, the in-flight status does not. Never "
                "refused for missing tests: the result carries "
                "`unassigned_tests` (T ids in no test module) and "
                "`undeclared_test_paths` (`[{t, path}]`, files a T names that "
                "no module declares), empty when clean -- a person may ship "
                "ahead of the tests."
            ),
            "method": "POST",
            "path": "projects/{project}/emit",
            "input_schema": {
                "type": "object",
                "properties": {
                    "waves": {"oneOf": [{"type": "integer", "minimum": 1},
                                        {"type": "string", "enum": ["shipped"]}]},
                    "unit": {"type": "string"},
                    "build": {"type": "string"},
                },
            },
        },
        {
            "name": "rollback_tickets",
            "description": (
                "Withdraw every live issue this unit created on the "
                "repository, from any cut: close each as `not_planned` rather "
                "than completed, and record it so those units can be emitted "
                "again. An issue somebody picked up or closed is skipped and "
                "reported, never overwritten. Closed, never deleted -- "
                "deletion is an admin-only GraphQL mutation and is not "
                "reversible. `cut_seq` is only recorded. An issue GitHub "
                "refuses to close is reported and stays live, so a stray "
                "issue is never duplicated."
            ),
            "method": "POST",
            "path": "projects/{project}/emit/rollback",
            "input_schema": {
                "type": "object",
                "properties": {"cut_seq": {"type": "integer"}},
            },
        },
        {
            "name": "set_test_rules",
            "description": (
                "Turn this project's rules for new test entries on or off: "
                "`harness` true makes mu-spec refuse a new or rewritten T "
                "without a `Harness:` line (PU e1cef87b: an undeclared harness "
                "was the one T feature that predicted implementation faults). "
                "Existing T stay valid. A person's decision, so never a tool: "
                "an agent could otherwise lift the rule it is held to."
            ),
            "method": "POST",
            "path": "projects/{project}/test-rules",
            "input_schema": {
                "type": "object",
                "properties": {"harness": {"type": "boolean"},
                               "note": {"type": "string"}},
                "required": ["harness"],
            },
        },
        {
            "name": "set_delegation",
            "description": (
                "Grant or revoke agents' standing leave to cut and Ship this "
                "project themselves (M33, D2) -- only for a change that is "
                "S/T only, on units already shipped, with every gate green. "
                "Anything touching I, B or A stays the person's press. A "
                "person's decision, so never a tool: an agent that could "
                "grant this would be delegating to itself. Recorded with the "
                "actor in the change log and as a `delegation` event."
            ),
            "method": "POST",
            "path": "projects/{project}/delegation",
            "input_schema": {
                "type": "object",
                "properties": {"enabled": {"type": "boolean"},
                               "note": {"type": "string"}},
                "required": ["enabled"],
            },
        },
        {
            "name": "request_view_regenerate",
            "description": (
                "Ask for the spec view to be regenerated: records a request "
                "(`vr-N`) that a session run elsewhere picks up. While one is "
                "pending, asking again returns the same request. `only` "
                "redoes just the named pages, with an optional `comment` for "
                "the session. mu-spec writes no page itself."
            ),
            "method": "POST",
            "path": "projects/{project}/view/requests",
            "input_schema": {
                "type": "object",
                "properties": {"kind": {"type": "string", "enum": ["regenerate"]},
                               "full": {"type": "boolean"},
                               "only": {"type": "array", "items": {"type": "string"}},
                               "comment": {"type": "string"}},
                "required": ["kind"],
            },
        },
        {
            "name": "mark_view_read",
            "description": (
                "Mark the spec view's changes read up to generation `n`. "
                "Moves forward only and is append-only. A person's statement "
                "(\"I have read up to here\"), so never a tool."
            ),
            "method": "POST",
            "path": "projects/{project}/view/read",
            "input_schema": {
                "type": "object",
                "properties": {"n": {"type": "integer", "minimum": 1}},
                "required": ["n"],
            },
        },
    ]


def read_prompt(prompts_dir: Path, tier: str) -> str | None:
    """A missing prompt file is a normal outcome, not an error. The tier is
    checked against a closed set *before* a path is built, so an arbitrary
    tier can never become an arbitrary file read."""
    if tier not in PROMPT_TIERS:
        return None
    try:
        text = (prompts_dir / f"{tier}.md").read_text(encoding="utf-8")
    except OSError:
        return None
    # MS-25 (E-Q2, D24): the entry rules, generated from the constants the
    # gates use, so a peer's description never drifts from what refuses.
    if tier in ("default", "reference"):
        text = text.rstrip("\n") + "\n\n" + bodies.rules_text()
    return text


_ROUTES: list[tuple[str, "re.Pattern[str]", str]] = [
    ("GET", re.compile(r"^/health$"), "health"),
    ("GET", re.compile(r"^/stats$"), "stats"),
    # The gateway pokes this on its schedule (every 10 min, MS-71).
    ("POST", re.compile(r"^/trigger$"), "trigger"),
    ("GET", re.compile(r"^/stats/structure$"), "structure"),
    ("GET", re.compile(r"^/tools$"), "tools"),
    # The second manifest: what a person may press. Never discovered,
    # never an MCP tool -- see _actions().
    ("GET", re.compile(r"^/actions$"), "actions"),
    # What a caller should already have. A declaration, not a
    # delivery mechanism -- this system has no standard for sharing
    # skills yet, and inventing one here would prejudge it.
    ("GET", re.compile(r"^/skills$"), "skills"),
    # What this unit reads from the environment. For the node's Settings
    # page, not for a model -- infrastructure about the unit, not an
    # operation on the graph, so it is absent from /tools.
    ("GET", re.compile(r"^/config$"), "config"),
    ("GET", re.compile(r"^/prompts/(?P<tier>[^/]+)$"), "prompts"),
    # Documentation: derived from the files this repo already ships. See
    # the node's docs/UNIT_STANDARDS.md, "Documentation: two endpoints".
    # For a human, not a model: page tier, rendered in a frame below the
    # node's chrome. Deliberately absent from /tools.
    ("GET", re.compile(r"^/dashboard$"), "dashboard"),
    ("GET", re.compile(r"^/docs$"), "docs_index"),
    ("GET", re.compile(r"^/docs/(?P<name>[^/]+)$"), "get_doc"),
    # The single external door.
    ("POST", re.compile(r"^/inbox$"), "post_inbox"),
    ("GET", re.compile(r"^/inbox$"), "list_inbox"),
    ("GET", re.compile(r"^/inbox/(?P<mid>[A-Za-z0-9_-]+)$"), "get_message"),
    ("POST", re.compile(r"^/inbox/(?P<mid>[A-Za-z0-9_-]+)/resolve$"), "resolve"),
    # The pipeline's own write path.
    ("POST", re.compile(r"^/projects$"), "create_project"),
    ("POST", re.compile(rf"^/projects/{_P}/fork$"), "fork_project"),
    ("POST", re.compile(rf"^/projects/{_P}/amendments$"), "amendment"),
    ("POST", re.compile(rf"^/projects/{_P}/reaffirm$"), "reaffirm"),
    (
        "POST",
        re.compile(rf"^/projects/{_P}/slices/(?P<slice>[A-Za-z0-9_-]+)/split$"),
        "split_slice",
    ),
    (
        "POST",
        re.compile(rf"^/projects/{_P}/slices/(?P<slice>[A-Za-z0-9_-]+)/place$"),
        "place_entries",
    ),
    # Emitting, and watching it happen. A person triggers the POST; the GET is
    # how anyone -- a dashboard, an agent checking -- sees how far it got.
    ("POST", re.compile(rf"^/projects/{_P}/emit$"), "emit_tickets"),
    ("POST", re.compile(rf"^/projects/{_P}/emit/rollback$"), "rollback_tickets"),
    ("GET", re.compile(rf"^/projects/{_P}/emit$"), "get_emission"),
    ("GET", re.compile(rf"^/projects/{_P}/emit/check$"), "check_ship_access"),
    # Delegated Ship (M33, D2). The grant is a person's and is withheld from
    # the tool manifest; reading it and using it are offered to an agent.
    ("POST", re.compile(rf"^/projects/{_P}/delegation$"), "set_delegation"),
    ("POST", re.compile(rf"^/projects/{_P}/test-rules$"), "set_test_rules"),
    ("GET", re.compile(rf"^/projects/{_P}/test-rules$"), "get_test_rules"),
    ("GET", re.compile(rf"^/projects/{_P}/delegation$"), "get_delegation"),
    ("POST", re.compile(rf"^/projects/{_P}/auto_ship$"), "auto_ship"),
    # Where this project's tickets go. One route, both methods: the write is a
    # deployment decision and is withheld from the tool manifest; the read is
    # offered, because an agent checking a project is configured before
    # anything ships is the point.
    ("POST", re.compile(rf"^/projects/{_P}/repo$"), "set_repo"),
    ("POST", re.compile(rf"^/projects/{_P}/labels$"), "set_labels"),
    ("GET", re.compile(rf"^/projects/{_P}/labels$"), "get_labels"),
    ("GET", re.compile(rf"^/projects/{_P}/repo$"), "get_repo"),
    # Reads.
    ("GET", re.compile(r"^/projects$"), "list_projects"),
    ("GET", re.compile(rf"^/projects/{_P}/spine$"), "spine"),
    ("GET", re.compile(rf"^/projects/{_P}/gates$"), "gates"),
    ("GET", re.compile(rf"^/projects/{_P}/waves$"), "waves"),
    # The internal queue: one part of the pipeline asking another for a fix.
    ("POST", re.compile(rf"^/projects/{_P}/issues$"), "raise_issue"),
    ("GET", re.compile(rf"^/projects/{_P}/issues$"), "list_issues"),
    (
        "POST",
        re.compile(rf"^/projects/{_P}/issues/(?P<iid>[A-Za-z0-9_-]+)/close$"),
        "close_issue",
    ),
    (
        "POST",
        re.compile(rf"^/projects/{_P}/issues/(?P<iid>[A-Za-z0-9_-]+)/retarget$"),
        "retarget_issue",
    ),
    ("GET", re.compile(rf"^/projects/{_P}/holds$"), "get_holds"),
    ("GET", re.compile(rf"^/projects/{_P}/reconcile$"), "reconcile"),
    # Analysis. Reported, never enforced -- no gate fires on any of it.
    ("GET", re.compile(rf"^/projects/{_P}/slicing/candidates$"), "candidates"),
    ("POST", re.compile(rf"^/projects/{_P}/slicing/score$"), "score_slicing"),
    # Proposed, then ruled on. A partition is not a partition until a human
    # says so, and before this the proposal had nowhere to wait.
    ("POST", re.compile(rf"^/projects/{_P}/slicing/proposal$"), "propose"),
    ("GET", re.compile(rf"^/projects/{_P}/slicing/proposal$"), "get_proposal"),
    ("POST", re.compile(rf"^/projects/{_P}/slicing/proposal/ratify$"), "ratify"),
    ("POST", re.compile(rf"^/projects/{_P}/slicing/proposal/reject$"), "reject_proposal"),
    ("GET", re.compile(rf"^/projects/{_P}/insights$"), "insights"),
    ("GET", re.compile(rf"^/projects/{_P}/context$"), "context"),
    ("GET", re.compile(rf"^/projects/{_P}/events$"), "events"),
    # Unit-wide: the only read that reaches a write naming no project.
    ("GET", re.compile(r"^/events$"), "unit_events"),
    ("POST", re.compile(rf"^/projects/{_P}/audits$"), "record_audit"),
    ("GET", re.compile(rf"^/projects/{_P}/entries/(?P<id>{_ID})$"), "entry"),
    ("GET", re.compile(rf"^/projects/{_P}/slice-context$"), "slice_context"),
    ("GET", re.compile(rf"^/projects/{_P}/acceptance-context$"), "acceptance_context"),
    # `cuts` is a literal and an entry identifier is [A-Z]·[0-9]+, so the two
    # cannot collide -- but the literal is listed first regardless.
    ("GET", re.compile(rf"^/projects/{_P}/units/cuts$"), "list_cuts"),
    ("GET", re.compile(rf"^/projects/{_P}/units$"), "get_units"),
    ("GET", re.compile(rf"^/projects/{_P}/units/(?P<entry>{_ID})$"), "work_unit"),
    ("POST", re.compile(rf"^/projects/{_P}/units/cut$"), "cut_units"),
    # Spec to code.
    ("POST", re.compile(rf"^/projects/{_P}/modules$"), "declare_module"),
    ("GET", re.compile(rf"^/projects/{_P}/modules$"), "list_modules"),
    # The generated spec view (docs/SPEC_VIEW_CONTRACT.md).
    ("GET", re.compile(rf"^/projects/{_P}/view/overview$"), "view_overview"),
    ("GET", re.compile(rf"^/projects/{_P}/view/coverage$"), "view_coverage"),
    ("POST", re.compile(rf"^/projects/{_P}/view/requests$"), "view_request"),
    ("GET", re.compile(rf"^/projects/{_P}/view/requests$"), "view_requests"),
    ("POST", re.compile(rf"^/projects/{_P}/view/generations$"), "view_submit"),
    ("GET", re.compile(rf"^/projects/{_P}/view/generations$"), "view_generations"),
    ("GET", re.compile(rf"^/projects/{_P}/view/pages$"), "view_pages"),
    ("POST", re.compile(rf"^/projects/{_P}/view/read$"), "view_read"),
    ("GET", re.compile(rf"^/projects/{_P}/view/scope$"), "view_scope"),
    ("POST", re.compile(rf"^/projects/{_P}/view/topics$"), "view_topic"),
    # Unit-wide: the pu watch reads open items, and a session claims the next.
    ("GET", re.compile(r"^/view/work$"), "view_work"),
    ("POST", re.compile(r"^/view/work/claim$"), "view_claim"),
    ("GET", re.compile(rf"^/projects/{_P}/plan$"), "plan"),
    ("POST", re.compile(rf"^/projects/{_P}/audit$"), "audit"),
    ("GET", re.compile(rf"^/projects/{_P}/review$"), "review"),
]


# How much of a request body and a response the change log keeps. Enough to
# see what was asked and what came back; not a second copy of the graph.
LOG_CLIP = 2048


def _clip(value: Any) -> Any:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= LOG_CLIP else text[:LOG_CLIP] + "..."


def _route_of(method: str, raw_path: str) -> tuple[str | None, dict[str, str]]:
    path = unquote(urlparse(raw_path).path).rstrip("/") or "/"
    for route_method, pattern, route_name in _ROUTES:
        match = pattern.match(path)
        if match and route_method == method:
            return route_name, match.groupdict()
    return None, {}


def _short(reply: dict, body: dict | None) -> dict:
    """`full: false` on a write (D16): only what the caller acts on. The
    echo stays the default until MS-83."""
    if (body or {}).get("full", True) is not False:
        return reply
    if "seq" in reply:  # an audit is an event: its id is the seq
        return {"id": reply["seq"], "status": reply["facts"]["outcome"]}
    return {k: reply[k] for k in ("id", "status", "round", "holds") if k in reply}


def handle(method: str, raw_path: str, *args, counters: "Counters | None" = None,
           telemetry=None, **kwargs) -> tuple[int, str, str]:
    """Resolve one request (see `_handle_logged`), counted per tool (MS-72)
    and, for a manifest tool, shipped to the log unit (MS-73, `telemetry`).
    `caller`/`actor` on a read is accepted and never checked (D26)."""
    counters = counters if counters is not None else _COUNTERS
    started = time.perf_counter()
    return _counted(method, raw_path, args, kwargs, counters, telemetry, started)


def _counted(method, raw_path, args, kwargs, counters, telemetry, started):
    out = _handle_logged(method, raw_path, *args, **kwargs)
    if method == "GET" and urlparse(raw_path).path.rstrip("/") == "/stats" and out[0] == 200:
        reply = json.loads(out[2])
        reply["metrics"]["tool_calls"] = counters.snapshot()
        reply["metrics"]["log_dropped"] = counters.log_dropped
        out = (out[0], out[1], json.dumps(reply))
    try:
        tool = _tool_of(method, raw_path)
        size, ms = len(out[2].encode("utf-8")), (time.perf_counter() - started) * 1000
        counters.record(tool, size, ms)
        if telemetry is not None and tool in {name for _m, _p, name in _TOOL_PATHS}:
            # Manifest tools only (section 4 item 16): a dashboard refresh is ~16 calls.
            query = {k: v[0] for k, v in parse_qs(urlparse(raw_path).query).items()}
            body = (args[2] if len(args) > 2 else kwargs.get("body")) or {}
            params = body if method == "POST" else query
            caller = (query.get("caller") or query.get("actor")
                      or (body.get("actor") if isinstance(body, dict) else None)
                      or kwargs.get("actor"))
            telemetry.record(tool=tool, project=_route_of(method, raw_path)[1].get("project", ""),
                             caller=caller, status=out[0], latency_ms=ms, reply_bytes=size,
                             params=params if isinstance(params, dict) else {})
    except Exception:  # noqa: BLE001 -- counting and shipping never break a request
        pass
    return out


def _handle_logged(
    method: str,
    raw_path: str,
    store: ProjectStore,
    prompts_dir: Path,
    body: dict | None = None,
    now_fn: Callable[[], float] = time.time,
    inbox: Inbox | None = None,
    issues: IssueLog | None = None,
    events: Lifecycle | None = None,
    runs: emitting.Runs | None = None,
    emit_client=None,
    identity_client=None,
    sha_fn: Callable[[], str | None] = git_sha,
    actor: str | None = None,
    drafts: "service.Drafts | None" = None,
    warm: Callable[[Callable[[], None]], None] | None = None,
) -> tuple[int, str, str]:
    """Resolve one request to (status, content_type, body).

    Every POST -- admitted, refused or unrouted -- leaves one `mutation` event:
    who sent it (`actor` in the body, else the X-Actor header, else
    "unknown"), what it carried, what came back, and for a manifest setter
    the value it replaced. Here and nowhere else, so a new route cannot
    forget to log.
    """
    events = events or Lifecycle(store.events_path())
    body = body or {}
    try:
        json.dumps(body, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        # JSON's "\ud800" decodes to a lone surrogate, which no store file can
        # hold: it failed deep in a write with the codec's text (11-28). Not
        # logged either -- the log line could not be written.
        return 400, JSON, json.dumps({"error": (
            "the body holds a lone surrogate (\\ud800-\\udfff without its pair); "
            "send a real character or a complete surrogate pair")})
    claimed = body.get("actor")
    who = claimed.strip() if isinstance(claimed, str) and claimed.strip() else (
        actor or "unknown"
    )
    args = (method, raw_path, store, prompts_dir, body, now_fn, inbox, issues,
            events, runs, emit_client, identity_client, sha_fn, who, drafts, warm)
    if method != "POST":
        return _handle(*args)

    name, params = _route_of(method, raw_path)
    project = params.get("project", "")
    try:
        was = service.prior_state(store, name, project, body)
    except Exception:  # noqa: BLE001 -- see below
        was = None
    status, content_type, text = _handle(*args)
    # Logging never breaks a request. The write has already happened by now;
    # reporting it as failed because its log line could not land would
    # invite a retry that does it twice.
    try:
        result = json.loads(text) if content_type == JSON else text
        if not project:
            for source in (body, result):
                if isinstance(source, dict) and isinstance(source.get("project"), str):
                    project = source["project"]
                    break
        facts: dict[str, Any] = {
            "route": name or "unrouted",
            "path": raw_path,
            "actor": who,
            "status": status,
            "body": _clip(body),
            "result": _clip(result),
        }
        if was is not None:
            facts["was"] = was
        events.record(lc.MUTATION, project or None, now_fn, **facts)
    except Exception:  # noqa: BLE001
        pass
    return status, content_type, text


def _press(store, project, body, runs, emit_client, events, now_fn, create=True):
    """One Ship press: inline without a registry (the suite), else a job.
    Shared by the person's route and the delegated one, so they cannot drift.

    Every finished press records one event here -- `tickets_emitted` or
    `ship_failed` -- and only here, so no press path can forget it."""
    cut = units.current_cut(store.units_path(project))
    cut_seq = cut.seq if cut else None

    def go(report=None):
        return service.emit_tickets(store, project, client=emit_client,
                                    now_fn=now_fn, on_progress=report, body=body,
                                    create=create)

    def finished(state):
        service.record_ship_finish(events, project, now_fn, run_id=state["run_id"],
                                   cut_seq=cut_seq, result=state["result"],
                                   error=state["error"], progress=state)
    if runs is None:
        result = go()
        service.record_ship_finish(events, project, now_fn, run_id=None,
                                   cut_seq=cut_seq, result=result)
        status = 200 if result.get("emitted") else 400 if result.get("refused") else 409
        return status, JSON, json.dumps(result)
    try:
        run = runs.start(project, go, on_finish=finished)
    except emitting.RunBusy as exc:
        return 409, JSON, json.dumps({"error": str(exc)})
    return 202, JSON, json.dumps({"project": project, "run_id": run.id, "started": True})


def _handle(
    method: str,
    raw_path: str,
    store: ProjectStore,
    prompts_dir: Path,
    body: dict,
    now_fn: Callable[[], float],
    inbox: Inbox | None,
    issues: IssueLog | None,
    events: Lifecycle,
    runs: emitting.Runs | None,
    emit_client,
    identity_client,
    sha_fn: Callable[[], str | None],
    actor: str,
    drafts: "service.Drafts | None" = None,
    warm: Callable[[Callable[[], None]], None] | None = None,
) -> tuple[int, str, str]:
    parsed = urlparse(raw_path)
    # Identifiers are ASCII now and need no encoding. The old U+00B7
    # spelling still resolves, so a link in an issue created before the
    # change is not dead, and percent-encoding it still works.
    # Without this every entry lookup 404s -- which is every identifier this
    # unit has ever issued.
    path = unquote(parsed.path).rstrip("/") or "/"
    # Blank values kept: `relations=` (none) differs from no `relations`.
    query = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
    body = body or {}

    name: str | None = None
    params: dict[str, str] = {}
    path_exists = False
    for route_method, pattern, route_name in _ROUTES:
        match = pattern.match(path)
        if match:
            path_exists = True
            if route_method == method:
                name, params = route_name, match.groupdict()
                break

    if name is None:
        if path_exists:
            return 405, JSON, json.dumps({"error": "method not allowed"})
        return 404, JSON, json.dumps({"error": "not found"})

    project = params.get("project", "")
    inbox = inbox or Inbox(store.inbox_path())
    issues = issues or IssueLog(store.issues_path())
    try:
        if name == "health":
            return 200, JSON, json.dumps({"status": "ok"})

        if name == "skills":
            return 200, JSON, json.dumps(_skills())

        if name == "config":
            return 200, JSON, json.dumps({"unit": UNIT_NAME, "config": _config()})

        if name == "propose":
            return 200, JSON, json.dumps(service.propose(store, project, body))

        if name == "get_proposal":
            return 200, JSON, json.dumps(service.get_proposal(store, project))

        if name == "ratify":
            return 200, JSON, json.dumps(service.ratify(store, project, body))

        if name == "reject_proposal":
            return (
                200,
                JSON,
                json.dumps(service.reject_proposal(store, project, body)),
            )

        if name == "stats":
            return (
                200,
                JSON,
                json.dumps(
                    {
                        "unit": UNIT_NAME,
                        "computed_at": now_fn(),
                        "metrics": {
                            **service.cached_unit_metrics(store, inbox, issues, now_fn, warm),
                            # Which store answers and which build: several
                            # instances once ran at once, and sessions
                            # verified against the wrong one.
                            "store_root": str(store.root().resolve()),
                            "git_sha": sha_fn(),
                            # MS-76: deploy.sh refuses while this is above 0.
                            "in_flight": runs.in_flight() if runs is not None else 0,
                        },
                    }
                ),
            )

        if name == "structure":
            return 200, JSON, json.dumps({
                "unit": UNIT_NAME, "computed_at": now_fn(),
                "metrics": service.unit_structure(store)})

        if name == "trigger":
            refresh = lambda: service.refresh_github(  # noqa: E731
                store, emit_client, now_fn, force=bool((body or {}).get("force")))
            if warm is None:  # no background runner (tests, a caller in-process)
                return 200, JSON, json.dumps(refresh())
            # The gateway's poke times out at 2 s (12-20): answer, then refresh.
            if not _REFRESHING.acquire(blocking=False):
                return 202, JSON, json.dumps({"started": False, "running": True})

            def run() -> None:
                try:
                    refresh()
                finally:
                    _REFRESHING.release()
            warm(run)
            return 202, JSON, json.dumps({"started": True})

        if name == "tools":
            return 200, JSON, json.dumps({"unit": UNIT_NAME, "tools": _tools()})

        if name == "actions":
            return 200, JSON, json.dumps({"unit": UNIT_NAME, "actions": _actions()})

        if name == "prompts":
            text = read_prompt(prompts_dir, params["tier"])
            if text is None:
                return (
                    404,
                    JSON,
                    json.dumps({"error": f"no prompt for tier {params['tier']!r}"}),
                )
            return 200, TEXT, text

        if name == "dashboard":
            page = dashboard.read_page()
            if page is None:
                return 404, JSON, json.dumps({"error": "no dashboard"})
            return 200, HTML, page

        if name == "docs_index":
            return (
                200,
                JSON,
                json.dumps({"unit": UNIT_NAME, "docs": docs.build_index()}),
            )

        if name == "get_doc":
            text = docs.read_doc(unquote(params["name"]))
            if text is None:
                return (
                    404,
                    JSON,
                    json.dumps({"error": f"no document named {params['name']!r}"}),
                )
            return 200, MARKDOWN, text

        if name == "list_projects":
            out: dict = {"projects": store.list_projects()}
            if str(query.get("rows", "")).lower() not in ("0", "false", "no"):
                # MS-74 (D23), default since MS-83; `rows=false` is names only.
                out["rows"] = service.project_rows(
                    store, (issues or IssueLog(store.issues_path())).list(), now_fn(), warm)
            return 200, JSON, json.dumps(out)

        if name == "post_inbox":
            return 201, JSON, json.dumps(service.post_to_inbox(inbox, body, now_fn, events))

        if name == "list_inbox":
            return 200, JSON, json.dumps(service.list_inbox(inbox, query))

        if name == "get_message":
            return 200, JSON, json.dumps(service.get_message(inbox, params["mid"]))

        if name == "resolve":
            return (
                200,
                JSON,
                json.dumps(
                    service.resolve_message(inbox, params["mid"], body, now_fn, actor)
                ),
            )

        if name == "create_project":
            return 201, JSON, json.dumps(service.create_project(store, inbox, body))

        if name == "fork_project":
            out = service.fork_project(store, inbox, issues, project, body, events, now_fn)
            return (409 if out.get("refused") else 201), JSON, json.dumps(out)

        if name == "spine":
            return (
                200,
                JSON,
                json.dumps(service.get_spine(store, project, query.get("layer"))),
            )

        if name == "candidates":
            return (
                200,
                JSON,
                json.dumps(service.propose_slicing(store, project)),
            )

        if name == "score_slicing":
            return (
                200,
                JSON,
                json.dumps(service.score_slicing(store, project, body or {})),
            )

        if name == "context":
            return 200, JSON, json.dumps(
                service.get_context(store, issues, project, query, inbox))

        if name == "insights":
            return (
                200,
                JSON,
                json.dumps(service.get_insights(store, inbox, issues, project, events)),
            )

        if name == "events":
            return (
                200,
                JSON,
                json.dumps(service.list_events(events, project, query)),
            )

        if name == "unit_events":
            return 200, JSON, json.dumps(service.list_events(events, None, query))

        if name == "record_audit":
            return 201, JSON, json.dumps(_short(service.record_audit(
                store, issues, project, body, events, now_fn, actor), body))

        if name == "raise_issue":
            return (
                201,
                JSON,
                json.dumps(_short(
                    service.raise_issue(store, issues, project, body or {}, now_fn, events, actor),
                    body)),
            )

        if name == "list_issues":
            return 200, JSON, json.dumps(service.list_issues(store, issues, project, query))

        if name == "close_issue":
            return (
                200,
                JSON,
                json.dumps(_short(
                    service.close_issue(
                        issues, params["iid"], body, now_fn, actor, events, store
                    ), body)),
            )

        if name == "retarget_issue":
            return 200, JSON, json.dumps(service.retarget_issue(
                store, issues, project, params["iid"], now_fn, events, actor))

        if name == "get_holds":
            return 200, JSON, json.dumps(service.get_holds(store, issues, project, query))

        if name == "reconcile":
            return (
                200,
                JSON,
                json.dumps(service.get_reconciliation(store, issues, project)),
            )

        if name == "waves":
            return 200, JSON, json.dumps(service.get_waves(store, project))

        if name == "gates":
            return 200, JSON, json.dumps(service.check_gates(store, project, query))

        if name == "entry":
            return (
                200,
                JSON,
                json.dumps(service.get_entry(store, project, params["id"], query)),
            )

        if name == "amendment":
            result = service.submit_amendment(
                store, inbox, project, body, events, now_fn, issues, actor, drafts
            )
            # A preview succeeded whatever it found; `admitted` says what the
            # commit would do.
            ok = result["admitted"] or result.get("dry_run")
            return (200 if ok else 409), JSON, json.dumps(result)

        if name == "reaffirm":
            result = service.reaffirm(store, inbox, project, body, events, now_fn, issues, actor)
            return (200 if result["admitted"] else 409), JSON, json.dumps(result)

        if name == "split_slice":
            result = service.split_slice(
                store, project, params["slice"], body or {}, events, now_fn
            )
            return (200 if result["split"] else 409), JSON, json.dumps(result)

        if name == "place_entries":
            result = service.place_entries(
                store, project, params["slice"], body or {}, events, now_fn
            )
            return (200 if result["placed"] else 409), JSON, json.dumps(result)

        if name == "emit_tickets":
            # Accepted, not completed: 358 paced writes is about six minutes,
            # and a synchronous route would time out between the bridge and the
            # browser. With no registry -- which is every test that does not
            # ask for one -- it runs inline instead, so the suite stays
            # deterministic and thread-free.
            # A ticket naming a superseded entry is a 400, answered before a job
            # starts: the press would write nothing, and saying so takes no job.
            # The build the press was checked against (M30): the pane sends the
            # one it read. Another process answering -- a redeploy since, or
            # two builds live at once (DARK cross-10) -- refuses before a job.
            expected = body.get("build")
            if isinstance(expected, str) and expected.strip():
                running = sha_fn()
                if not running or not running.startswith(expected.strip()):
                    return 409, JSON, json.dumps({
                        "emitted": False, "project": project, "build": running,
                        "reason": f"this press was checked against build {expected.strip()}, "
                                  f"but this process is {running or 'a build it cannot name'}"
                                  ". Reload the page, check again, and press."})
            refusal = service.emission_refusal(store, project) if runs is not None else None
            if refusal is not None:
                return 400, JSON, json.dumps(refusal)
            return _press(store, project, body, runs, emit_client, events, now_fn)

        if name == "auto_ship":
            # The delegated exception (M33, D2): every condition is checked
            # before anything is written, then the person's cut and the
            # person's press run -- the same code, under the agent's name.
            busy = bool(runs and (runs.status(project) or {}).get("phase") == "running")
            # One world for check and cut (Andrey, 11-29): an amendment landing
            # between them went into a cut nobody had checked.
            with store.lock:
                check = service.auto_ship_conditions(store, project, busy=busy)
                if not check["allowed"]:
                    return 409, JSON, json.dumps(check)
                cut = service.auto_ship_cut(store, project, body, check, events, now_fn, actor)
            if not cut.get("cut"):
                return 409, JSON, json.dumps({**check, "cut": cut})
            status, ctype, text = _press(store, project, {}, runs, emit_client,
                                         events, now_fn, create=False)
            extra = {"cut_seq": cut["seq"], "base_cut": check["base_cut"],
                     "conditions": check["conditions"]}
            return status, ctype, json.dumps({**json.loads(text), **extra})

        if name == "get_delegation":
            return 200, JSON, json.dumps(service.get_delegation(store, project))

        if name == "get_test_rules":
            return 200, JSON, json.dumps(service.get_test_rules(store, project))

        if name == "set_test_rules":
            return 200, JSON, json.dumps(service.set_test_rules(store, project, body, now_fn, actor))

        if name == "set_delegation":
            return 200, JSON, json.dumps(
                service.set_delegation(store, project, body, events, now_fn, actor))

        if name == "rollback_tickets":
            # The same registry as emitting, which is what stops a rollback
            # running while an emission is still creating: the two would race
            # over the same log and the loser's writes would be invisible to
            # the winner.
            if runs is None:
                result = service.rollback_tickets(
                    store, project, body, client=emit_client, events=events,
                    now_fn=now_fn,
                )
                return (
                    (200 if result.get("rolled_back") else 409),
                    JSON,
                    json.dumps(result),
                )
            try:
                run = runs.start(
                    project,
                    lambda report: service.rollback_tickets(
                        store, project, body, client=emit_client, events=events,
                        now_fn=now_fn, on_progress=report,
                    ),
                )
            except emitting.RunBusy as exc:
                return 409, JSON, json.dumps({"error": str(exc)})
            return 202, JSON, json.dumps(
                {"project": project, "run_id": run.id, "started": True}
            )

        if name == "check_ship_access":
            return 200, JSON, json.dumps(
                service.check_ship_access(store, project, client=identity_client))

        if name == "get_emission":
            # The injected client answers the identity lookup too, so the
            # suite never opens a socket to report who a token belongs to.
            # `build`: which build answers, for the pane to show and send back
            # with a press (M30).
            return 200, JSON, json.dumps({
                **service.get_emission(store, project, runs,
                                       identity_client=identity_client, query=query),
                "build": sha_fn()})

        if name == "set_labels":
            return 200, JSON, json.dumps(service.set_labels(store, project, body))

        if name == "get_labels":
            return 200, JSON, json.dumps(service.get_labels(store, project))

        if name == "get_repo":
            return 200, JSON, json.dumps(service.get_repo(store, project))

        if name == "set_repo":
            return (
                200,
                JSON,
                json.dumps(service.set_repo(store, project, body or {})),
            )

        if name == "declare_module":
            return (
                200,
                JSON,
                json.dumps(service.declare_module(store, project, body or {},
                                                  issues, now_fn, actor, events)),
            )

        if name == "list_modules":
            return 200, JSON, json.dumps(service.list_modules(store, project))

        if name and name.startswith("view_"):
            return _view(name, store, project, body, query, now_fn, inbox, issues, events)

        if name == "plan":
            result = service.get_plan(store, project, query.get("since"))
            return (200 if result["issued"] else 409), JSON, json.dumps(result)

        if name == "audit":
            return (
                200,
                JSON,
                json.dumps(service.audit_diff(store, project, body or {})),
            )

        if name == "list_cuts":
            return 200, JSON, json.dumps(service.list_cuts(store, project))

        if name == "get_units":
            return 200, JSON, json.dumps(service.get_units(store, project))

        if name == "work_unit":
            result = service.get_work_unit(store, project, params["entry"])
            return (200 if result["issued"] else 409), JSON, json.dumps(result)

        if name == "cut_units":
            result = service.cut_units(store, project, body or {}, events, now_fn)
            return (200 if result["cut"] else 409), JSON, json.dumps(result)

        if name == "acceptance_context":
            return 200, JSON, json.dumps(service.get_acceptance_context(
                store, project, query.get("id"), query.get("harness")))
        if name == "slice_context":
            if not query.get("slice"):
                return 400, JSON, json.dumps({"error": "'slice' is required"})
            result = service.get_slice_context(
                store, project, query["slice"], layer=query.get("layer"),
                issues=issues, max_chars=query.get("max_chars"))
            return (200 if result["issued"] else 409), JSON, json.dumps(result)

        if name == "review":
            if not query.get("layer"):
                return 400, JSON, json.dumps({"error": "'layer' is required"})
            return (
                200,
                JSON,
                json.dumps(
                    service.review_layer(
                        store, inbox, project, query["layer"], query.get("slice"),
                        after=query.get("after"), max_chars=query.get("max_chars"),
                    )
                ),
            )

    except InboxError as exc:
        return 400, JSON, json.dumps({"error": str(exc)})
    except UnknownProject:
        return 404, JSON, json.dumps({"error": f"unknown project {project!r}"})
    except (FileExistsError, service.IdempotencyConflict) as exc:
        return 409, JSON, json.dumps({"error": str(exc)})
    except (ServiceError, MalformedEntryFile, ValueError) as exc:
        # A caller error, reported as one. Distinct from the degrade-quietly
        # rule that governs optional inputs: a malformed write must never be
        # half-accepted, because a half-accepted write is how the graph rots.
        # A few carry their own status (a used draft 409, a gone one 410).
        return (getattr(exc, "status", 400), JSON,
                json.dumps({"error": str(exc), **getattr(exc, "extra", {})}))

    return 500, JSON, json.dumps({"error": "unrouted"})


def _view(name, store, project, body, query, now_fn, inbox, issues,
          events) -> tuple[int, str, str]:
    """The spec view's routes. Reads are computed on every load; writes are
    the authored-slot store, shape-checked (view.py)."""
    if name in ("view_overview", "view_coverage"):
        graph, manifest = store.load_graph(project), store.load_manifest(project)
        implemented = set().union(*manifest.modules.values()) if manifest.modules else set()
        unassigned = sum(1 for e in graph.entries()
                         if e.id.layer == TEST and e.id not in implemented)
        if name == "view_coverage":
            return 200, JSON, json.dumps(view.coverage(store, project, unassigned))
        report = service._gate_report(graph, manifest)
        return 200, JSON, json.dumps(view.overview(store, project, report, unassigned,
                                                   inbox or Inbox(store.inbox_path()),
                                                   issues or IssueLog(store.issues_path())))
    if name == "view_request":
        return 201, JSON, json.dumps(view.regenerate(store, project, body, events, now_fn))
    if name == "view_requests":
        return 200, JSON, json.dumps(view.list_runs(store, project, query.get("status")))
    if name == "view_topic":
        return 201, JSON, json.dumps(view.define_topic(store, project, body, now_fn))
    if name == "view_work":
        return 200, JSON, json.dumps(view.open_work(store))
    if name == "view_claim":
        return 200, JSON, json.dumps(view.claim(store, body, events, now_fn))
    if name == "view_scope":
        return 200, JSON, json.dumps(view.scope(store, project, query.get("run", ""),
                                                query.get("item", ""), events))
    if name == "view_submit":
        return 201, JSON, json.dumps(view.submit_generation(store, project, body, now_fn))
    if name == "view_generations":
        return 200, JSON, json.dumps(view.generations(store, project))
    if name == "view_pages":
        return 200, JSON, json.dumps(view.pages(store, project, query.get("as_of")))
    return 200, JSON, json.dumps(view.mark_read(store, project, body, now_fn))


def build_handler(
    store: ProjectStore, prompts_dir: Path, telemetry=None
) -> type[BaseHTTPRequestHandler]:
    # One registry per server, closed over rather than module-level: process
    # state, created where the process is, and substitutable in a test. An
    # emission is a job of several minutes, so it runs in a thread and this is
    # what a later request reads its progress from.
    runs = emitting.Runs()
    # MS-34: drafts are process state too, beside the run registry.
    drafts = service.Drafts()

    # One client for this process, beside the run registry and for the same
    # reason: process state, created where the process is. It remembers the
    # identity it authenticates as, so a poll every 900ms costs one call in
    # the life of the server rather than one per poll.
    clients: dict[str, object] = {}

    def github_client():
        """The real client. A handler built by hand in a test gets none, which
        is what keeps the suite off the network."""
        token = os.environ.get(service.TOKEN_ENV, "").strip()
        if not token:
            return None
        if clients.get("token") != token:
            clients["token"] = token
            clients["client"] = github.GitHub(token)
        return clients["client"]

    class _Handler(BaseHTTPRequestHandler):
        def _respond(self, method: str) -> None:
            payload = None
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    self._write(400, JSON, json.dumps({"error": "invalid JSON"}))
                    return
                if not isinstance(payload, dict):
                    self._write(
                        400, JSON, json.dumps({"error": "body must be an object"})
                    )
                    return
            status, content_type, body = handle(
                method, self.path, store, prompts_dir, payload, runs=runs, warm=_background,
                telemetry=telemetry,
                identity_client=github_client(), drafts=drafts,
                actor=self.headers.get("X-Actor"),
            )
            self._write(status, content_type, body)

        def _write(self, status: int, content_type: str, body: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:  # noqa: N802 -- stdlib's naming
            self._respond("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._respond("POST")

        def log_message(self, *_args: Any) -> None:
            """Silence stdlib's per-request stderr logging: the gateway polls
            /health on an interval and would otherwise drown anything real."""

    return _Handler


class _ExclusiveServer(ThreadingHTTPServer):
    """A server that will not share its port.

    The stdlib sets SO_REUSEADDR, and on Windows that lets a second process
    bind a port that is already serving: two builds then split the requests,
    and a stale one keeps answering after the kill caught only the other
    (two processes on :9016, m1102-18). Where SO_EXCLUSIVEADDRUSE exists the
    port is taken exclusively instead. Elsewhere SO_REUSEADDR never allows two
    listeners, and keeping it lets a restart rebind past TIME_WAIT.
    """

    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(
    host: str, port: int, store: ProjectStore, prompts_dir: Path, telemetry=None
) -> ThreadingHTTPServer:
    """Bound and ready. Raises OSError when the port is taken."""
    return _ExclusiveServer((host, port), build_handler(store, prompts_dir, telemetry))


def serve(host: str, port: int, store: ProjectStore, prompts_dir: Path) -> None:
    # MS-73: peers.json is the gateway's, written into this unit's directory.
    from mu_spec.telemetry import Shipper

    shipper = Shipper(Path("peers.json"), counters=_COUNTERS)
    make_server(host, port, store, prompts_dir, shipper).serve_forever()
