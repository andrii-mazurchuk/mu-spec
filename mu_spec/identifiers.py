"""Entry identifiers: parsing, formatting, and the layer ordering that
gives "upward" its meaning.

An identifier is a layer prefix, a separator, and a flat number -- `B-14`,
`A-07`, `S-31`. Two rules from the design doc govern everything here, and
both are the reason this module exists rather than the format being an
f-string at the call site:

- Identifiers are never reused and never renumbered. Renumbering silently
  rots every historical reference.
- Identifiers encode **layer and creation order only, never slice**. Slice
  membership lives in the manifest, as a set. Nothing in this module knows
  what a slice is, and nothing here may ever grow a slice field -- that is
  precisely what lets a slice split without renumbering anything.
"""

from __future__ import annotations

import dataclasses
import re

# Order is load-bearing: index in this tuple is a layer's depth, and "upward"
# means toward intent. Code is deliberately not a layer here -- it is
# represented by module backlinks to spec identifiers, not by entries in this
# graph, so it has no identifiers of its own to allocate.
#
# These are the ONLY place a layer is spelled. Every other module imports
# them: a hand-written `"S"` or `("I", "B")` elsewhere is a second copy of
# this set, and when the test layer arrived the copies were what it failed
# to reach (tests/test_layer_set.py enforces it).
INTENT = "I"
BEHAVIOUR = "B"
ARCHITECTURE = "A"
SPEC = "S"
LAYERS = (INTENT, BEHAVIOUR, ARCHITECTURE, SPEC)

# Tests are a valid layer that is deliberately NOT in the derivation chain.
#
# A test forks off spec rather than continuing downward from it: an
# implementation module implements spec entries, a test module implements
# test entries, and nothing ever derives from a test. Putting T inside
# LAYERS would make spec stop being the bottom of the chain, and the
# completeness gate -- which asks whether knowledge has reached the bottom
# -- would start reporting every untested spec entry as unserved. That is a
# different question with a different consequence, and it has its own report.
#
# What T *does* need is a position, so a spine sorts it last and so "one
# layer up from a test" resolves to spec by the same arithmetic everything
# else uses. Hence a depth past the end of the chain rather than a place in
# it.
TEST = "T"
ALL_LAYERS = LAYERS + (TEST,)

LAYER_NAMES = {
    INTENT: "intent",
    BEHAVIOUR: "behaviour",
    ARCHITECTURE: "architecture",
    SPEC: "spec",
    TEST: "test",
}

# Unsliced BY DESIGN. Intent, because slicing happens after behaviour and an
# intent entry never had a slice to lose. Tests, because a scenario's column
# is the column of the contract it judges, resolved on read through its
# parent rather than recorded. Every other layer belongs to exactly one slice.
UNSLICED = (INTENT, TEST)

# The kinds a module may implement, and so the kinds planned into work
# units. Everything above spec is carried down by derivation, not built.
IMPLEMENTED = (SPEC, TEST)

# ASCII HYPHEN-MINUS. It was U+00B7 MIDDLE DOT, which the design doc is
# written in and which read beautifully, and that is the whole of the case
# for it. Against it: an identifier is not only displayed. It is a label on a
# GitHub issue, a git branch name, a path segment, a shell argument, a dict
# key crossing a process boundary -- and every one of those is a place a
# non-ASCII character can be mangled by something with a different default
# encoding, silently, inside a comparison rather than a print. A separator is
# not a design choice worth defending; it is a hazard surface, and the
# smallest one available is a hyphen.
#
# Changing the SPELLING renumbers nothing. An identifier is a layer and a
# number, and `S-31` and `S-31` are the same identifier written twice --
# which is why the permanence rule above is untouched by this.
SEPARATOR = "-"

# The middle dot is still PARSED, forever, and never written. Three live
# projects and every history file in them hold it, and those files are
# append-only: rewriting an audit trail to change a separator is exactly the
# edit-in-place this unit refuses everywhere else. So old data reads, new
# data is written in ASCII, and the two are the same identifier.
LEGACY_SEPARATOR = "·"

# Either spelling, as a regex character class -- for the places that must find
# an identifier inside text or a URL rather than parse one they were handed.
# Spelling the separator there by hand is what broke four things at once when
# it changed (tests/test_layer_set.py bans it outside this module and units).
SEPARATOR_CLASS = "[" + re.escape(SEPARATOR + LEGACY_SEPARATOR) + "]"

_PATTERN = re.compile(rf"^([A-Z]){SEPARATOR_CLASS}([0-9]+)$")

# Rendered width of the number. Purely cosmetic -- `A-07` is how the design
# doc writes it, and spines are read by humans -- and never used for parsing
# or comparison, both of which are numeric.
_PAD = 2


class InvalidIdentifier(ValueError):
    """Raised when a string is not a well-formed identifier. A hard error, not
    a degraded empty value: a malformed identifier means the graph would
    silently lose an edge, which is the one failure this unit exists to make
    impossible."""


@dataclasses.dataclass(frozen=True)
class Identifier:
    layer: str
    number: int

    def __post_init__(self) -> None:
        if self.layer not in ALL_LAYERS:
            raise InvalidIdentifier(
                f"unknown layer {self.layer!r}, expected one of {ALL_LAYERS}"
            )
        if self.number < 1:
            raise InvalidIdentifier(
                f"identifier numbers start at 1, got {self.number}"
            )

    def __str__(self) -> str:
        return f"{self.layer}{SEPARATOR}{self.number:0{_PAD}d}"

    @property
    def depth(self) -> int:
        """Position in the derivation chain. Lower is closer to intent.

        A test sits one past the end. That is what makes `derives_legally`
        resolve a test's parent to spec without a special case, and what
        sorts tests last in a spine -- while keeping spec the bottom of the
        chain for anything asking how far knowledge has been carried down.
        """
        if self.layer == TEST:
            return len(LAYERS)
        return LAYERS.index(self.layer)

    @property
    def layer_name(self) -> str:
        return LAYER_NAMES[self.layer]


def parse(text: str) -> Identifier:
    match = _PATTERN.match(text.strip() if isinstance(text, str) else "")
    if match is None:
        raise InvalidIdentifier(f"malformed identifier: {text!r}")
    return Identifier(layer=match.group(1), number=int(match.group(2)))


def merge_ids(earlier: list[str], new: list[str]) -> list[str]:
    """`earlier` then `new`, each identifier once, in its canonical spelling.

    A recorded list (what an amendment produced) is fed from several calls
    that may spell one id two ways; a plain string compare kept both. Text
    that is not an identifier is kept as given, once."""
    out: list[str] = []
    for item in [*earlier, *new]:
        try:
            item = str(parse(item))
        except InvalidIdentifier:
            pass
        if item not in out:
            out.append(item)
    return out


def derives_legally(source: Identifier, target: Identifier) -> bool:
    """True when `source` may declare `target` as a parent: `target` must sit
    exactly one layer closer to intent.

    Adjacent only -- skipping is refused. A spec entry deriving straight from
    intent claims a derivation that was never written down, so the layer it
    jumped over cannot be reviewed and cannot be re-derived when the intent
    changes. It also keeps the two edge kinds unambiguous: `derives_from` is
    exactly one layer up, `depends_on` is exactly the same layer, and nothing
    else is expressible.

    Tests need no case of their own. A test sits one past spec, so "exactly
    one layer up" already means spec and nothing else -- and since no layer
    sits past a test, nothing can legally derive from one. Both halves of
    the test contract fall out of the arithmetic rather than being asserted
    on top of it.

    One pair is spelled out rather than computed: a test may also derive from
    a behaviour (B+C, Andrey 12-27, PU e4755074). That is an acceptance test,
    which judges a promise on the public surface instead of one contract. The
    read path accepts it always, so switching the project rule off later
    orphans nothing; only the write path asks the switch
    (`test_rules.acceptance`), and before the switch no stored corpus could
    hold such an edge.
    """
    if source.layer == TEST and target.layer == BEHAVIOUR:
        return True
    return target.depth == source.depth - 1


def sort_key(identifier: Identifier) -> tuple[int, int]:
    """Layer depth, then number *numerically*. Sorting the rendered strings
    would put B-10 before B-09 and quietly scramble every spine."""
    return (identifier.depth, identifier.number)
