"""The derivation graph: entries, edges, traversal, and the spine.

Every entry carries an identifier, the identifiers it derives from, and a
body. Those two structural fields are the whole system -- they turn a pile of
markdown into a directed graph, and every operation worth having is a
traversal of it.

Deliberately knows nothing about layers beyond what `identifiers` already
defines, nothing about slices (that is the manifest's job), and nothing about
per-layer field shapes -- those are still undesigned and constrain only what
goes *inside* a body. Keeping them out means the shapes can land later
without touching this module.

Nothing here reads or writes the filesystem. A Graph is built from entries
someone else loaded, so the whole thing is testable without a store.
"""

from __future__ import annotations

import dataclasses
from typing import Iterable

from mu_spec.identifiers import Identifier, sort_key


class DuplicateIdentifier(ValueError):
    """Two entries claim the same identifier. A hard error: identifiers are
    never reused, and a last-one-wins merge would silently drop whatever the
    losing entry was serving."""


@dataclasses.dataclass(frozen=True)
class Entry:
    id: Identifier
    # Vertical: what this entry serves, exactly one layer up.
    derives_from: tuple[Identifier, ...] = ()
    # Horizontal: what this entry needs from its own layer. The two edge
    # kinds answer different questions -- derives_from is justification,
    # depends_on is order -- and conflating them was what made slice
    # dependency guesswork. Slice-level dependency is projected from these
    # and is never authored, so the manifest cannot drift from the truth.
    depends_on: tuple[Identifier, ...] = ()
    # History only. The cross-cutting slice type was removed 10-24 (D6) and
    # no new entry may carry this; one written before is loaded and stored
    # back verbatim, and nothing -- gate, wave, context, render -- reads it.
    emits_into: tuple[Identifier, ...] = ()
    # The one-line title the spine carries. Stored explicitly rather than
    # inferred, because the spine is the thing agents read to decide what to
    # load, and a title that silently changes when someone reflows a
    # paragraph is a bad foundation for that.
    title: str = ""
    # Free text, and only a test entry ever carries it: what the scenario is
    # for, read by whoever writes the test. Deliberately not a closed
    # vocabulary -- the test for one in this design is whether anything
    # mechanical branches on the value, and nothing does. Ordering follows
    # from what a test DERIVES FROM, never from what kind it claims to be,
    # so a vocabulary would be a second statement of a fact already held
    # elsewhere, and the maintained copy is the one that goes stale.
    purpose: str = ""
    body: str = ""
    # Set on the *replacement*, naming the entry it retires. Amendments are
    # append-only: the superseded entry stays in the file and stays
    # retrievable, it just stops participating in the live graph.
    supersedes: Identifier | None = None
    # The replacement changes nothing an entry pointing at the old one
    # consumed, so edges into the retired entry resolve to this one instead of
    # stranding. Since MS-30 (12-19) it is COMPUTED on a new supersession: the
    # body is identical, or its interface (Imports/Errors lines and every code
    # fence) is. Before MS-30 it was the author's declaration, and many such
    # claims were false (PU e1cef87b, V3: dark 52/276, arcanum 98/171), so an
    # old `True` is not evidence that the interface held.
    preserves_interface: bool = False
    # MS-30 (C-Q6): what the author claimed. Recorded, never acted on; since
    # MS-30 `preserves_interface` on a new supersession is computed.
    claimed_preserving: bool = False
    # The rule epoch the entry was admitted under. A rule added for new
    # amendments applies only to entries at or above the epoch that brought
    # it, so an existing corpus is grandfathered, never rewritten. A record
    # written before epochs existed loads as 1.
    rules: int = 1
    # A tombstone (PU 7d744849, 12-28): it supersedes one test entry and is
    # never live itself, so the test leaves the live graph with no successor.
    # It carries its own new identifier -- nothing is reused or renumbered --
    # and the reason in its body. Only a test may be retired: nothing derives
    # from a test, so retiring one strands nothing.
    retired: bool = False

    @property
    def display_title(self) -> str:
        """The explicit title, falling back to the body's first line for an
        entry written before titles were explicit. An entry with neither
        yields an empty string rather than raising -- a half-written entry
        must still be listable."""
        if self.title.strip():
            return self.title.strip()
        first = self.body.strip().splitlines()[0] if self.body.strip() else ""
        return first.lstrip("#").strip()


class Graph:
    def __init__(self, entries: Iterable[Entry]) -> None:
        self._entries: dict[Identifier, Entry] = {}
        for entry in entries:
            if entry.id in self._entries:
                raise DuplicateIdentifier(f"identifier {entry.id} used twice")
            self._entries[entry.id] = entry

        # id -> the entry that superseded it. Built once here rather than
        # scanned per query; supersedes is declared on the replacement, so
        # this is the inverse index. An id two entries both supersede would
        # keep only the last of them here, silently, so every claim is also
        # kept in `_claims` and `contested()` hands the doubles to the gate.
        self._claims: dict[Identifier, list[Identifier]] = {}
        for entry in self._entries.values():
            if entry.supersedes is not None:
                self._claims.setdefault(entry.supersedes, []).append(entry.id)
        self._superseded: dict[Identifier, Identifier] = {
            old: new[-1] for old, new in self._claims.items()
        }

        self._live: dict[Identifier, Entry] = {
            ident: entry
            for ident, entry in self._entries.items()
            if ident not in self._superseded and not entry.retired
        }

        # An edge into an entry retired by an interface-preserving
        # supersession is read as an edge into its successor -- one hop at a
        # time, and only across preserving hops. The stored record keeps what
        # was written; this is how the live graph reads it.
        def carried(target: Identifier) -> Identifier:
            seen = {target}
            while target in self._superseded:
                successor = self._superseded[target]
                if not self._entries[successor].preserves_interface or successor in seen:
                    break
                seen.add(successor)
                target = successor
            return target

        for ident, entry in list(self._live.items()):
            edges = {
                name: tuple(carried(t) for t in getattr(entry, name))
                for name in ("derives_from", "depends_on")
            }
            if any(edges[n] != getattr(entry, n) for n in edges):
                entry = dataclasses.replace(entry, **edges)
                self._live[ident] = entry
                self._entries[ident] = entry

        # Reverse edges, live entries only, so children() is a lookup rather
        # than a scan of every entry on every call.
        self._children: dict[Identifier, list[Identifier]] = {}
        self._dependents: dict[Identifier, list[Identifier]] = {}
        for entry in self._live.values():
            for parent in entry.derives_from:
                self._children.setdefault(parent, []).append(entry.id)
            for needed in entry.depends_on:
                self._dependents.setdefault(needed, []).append(entry.id)

    # -- lookup -------------------------------------------------------------

    def entries(self) -> tuple[Entry, ...]:
        """Live entries in spine order -- by layer, then numerically."""
        return tuple(sorted(self._live.values(), key=lambda e: sort_key(e.id)))

    def get(self, identifier: Identifier) -> Entry | None:
        """Any entry, live or superseded. History stays retrievable: excluded
        from the live graph is not the same as deleted."""
        return self._entries.get(identifier)

    def superseded(self) -> tuple[Identifier, ...]:
        """Every retired id, in spine order."""
        return tuple(sorted(self._superseded, key=sort_key))

    def superseded_by(self, identifier: Identifier) -> Identifier | None:
        return self._superseded.get(identifier)

    def contested(self) -> dict[Identifier, tuple[Identifier, ...]]:
        """Every id that two or more entries, live or retired, supersede."""
        return {
            old: tuple(sorted(new, key=sort_key))
            for old, new in self._claims.items()
            if len(new) > 1
        }

    def __contains__(self, identifier: object) -> bool:
        return identifier in self._live

    # -- edges --------------------------------------------------------------

    def parents(self, identifier: Identifier) -> tuple[Identifier, ...]:
        entry = self._live.get(identifier)
        return entry.derives_from if entry else ()

    def children(self, identifier: Identifier) -> tuple[Identifier, ...]:
        return tuple(sorted(self._children.get(identifier, ()), key=sort_key))

    def dependencies(self, identifier: Identifier) -> tuple[Identifier, ...]:
        """What this entry needs from its own layer."""
        entry = self._live.get(identifier)
        return entry.depends_on if entry else ()

    def dependents(self, identifier: Identifier) -> tuple[Identifier, ...]:
        """Which entries need this one. The re-run scope of a change: if this
        entry's meaning moved, exactly these consumed the old meaning."""
        return tuple(sorted(self._dependents.get(identifier, ()), key=sort_key))

    def consumers(self, changed: Iterable[Identifier]) -> tuple[Identifier, ...]:
        """Everything that depends on a change at any distance: `dependents`,
        closed. Excludes the changed entries, as `blast_radius` does."""
        changed = list(changed)
        return self._walk(changed, self.dependents, exclude=set(changed))

    def ancestors(self, identifier: Identifier) -> tuple[Identifier, ...]:
        return self._walk([identifier], self.parents)

    def descendants(self, identifier: Identifier) -> tuple[Identifier, ...]:
        return self._walk([identifier], self.children)

    def blast_radius(self, changed: Iterable[Identifier]) -> tuple[Identifier, ...]:
        """Everything downstream of a change -- the entries whose
        justification now depends on something that moved.

        Excludes the changed entries themselves: the caller already knows what
        it changed, and including them makes "this touches N entries"
        misleading."""
        changed = list(changed)
        return self._walk(changed, self.children, exclude=set(changed))

    def _walk(
        self,
        start: list[Identifier],
        step,
        exclude: set[Identifier] | None = None,
    ) -> tuple[Identifier, ...]:
        """Breadth-first closure, `seen` guarding against cycles. Layer
        direction makes a cycle impossible in a valid graph, but an invalid
        one has to stay inspectable rather than hang the process -- the gates
        can only report on a graph they can walk.

        An edge pointing at an identifier no live entry claims is skipped
        rather than yielded: traversal results are used to fetch bodies, so
        returning an identifier that resolves to nothing would push the
        problem onto every caller. Detecting the dangling edge is the
        orphan gate's job, and it reads `derives_from` directly."""
        seen: set[Identifier] = set()
        queue = list(start)
        while queue:
            current = queue.pop(0)
            for nxt in step(current):
                if nxt not in seen and nxt in self._live:
                    seen.add(nxt)
                    queue.append(nxt)
        if exclude:
            seen -= exclude
        return tuple(sorted(seen, key=sort_key))

    # -- spine --------------------------------------------------------------

    def spine(self) -> list[dict]:
        """Identifier, one-line title, and every edge -- nothing else.

        Roughly fifty tokens an entry (measured; the old "fifteen" was
        optimistic). This is what gets loaded
        unconditionally, with bodies pulled by identifier only once the agent
        knows from the spine which ones it actually needs. A spine carrying
        bodies would defeat the entire scheme.

        Every edge kind is here because the spine is what an agent decides
        from. If the horizontal edges only appeared inside bodies, it would
        have to load bodies to work out which bodies it needs.

        Rows are dicts rather than tuples: a positional row means every reader counts fields correctly forever."""
        return [
            {
                "id": str(e.id),
                "title": e.display_title,
                "derives_from": [str(d) for d in e.derives_from],
                "depends_on": [str(d) for d in e.depends_on],
            }
            for e in self.entries()
        ]
