"""Entry bodies, read as facts.

Pure and deterministic: a body and its layer in, a frozen value out. No I/O,
the graph untouched, and nothing refused -- a malformed line is recorded in
`problems` for a report to show, never raised. The gates that consume these
facts decide what, if anything, they mean.

The graph needs only an id, the edge lists and a body (CLAUDE.md); these are
the conventions that constrain what goes *inside* a body (D4):

- S: a first line `Imports: S-41 Name, Name; pkg.mod Name; ...` and an
  optional line `Errors: ExcA, ExcB`.
- T: an optional line `Exercises: S-250, S-266`.

No heading is structural. Nothing here splits on `##`, so a heading inside a
body cannot truncate what follows it (e2764c1).
"""

from __future__ import annotations

import dataclasses
import re

from mu_spec import identifiers
from mu_spec.identifiers import SEPARATOR_CLASS, SPEC, TEST

_NAME = re.compile(r"[A-Za-z_]\w*$")
_DOTTED_NAME = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
_MODULE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")
_ID = re.compile(
    rf"(?<![A-Za-z0-9])[{''.join(identifiers.ALL_LAYERS)}]{SEPARATOR_CLASS}[0-9]+(?![0-9])"
)
# An entry id as prose writes it, either spelling. Public for the renderer,
# which rewrites retired ones; it must find exactly what `id_mentions` finds.
ID_RE = _ID


def in_string_literal(text: str, at: int) -> bool:
    """`at` sits inside a '...' or "..." literal on its own line: fixture
    data a test carries, not a file it writes or an id it cites (spec 12-28:
    T-647's texts[...] = ['Reads tests/t.py ...'] blocked every self-cut, and
    Ship respelled its 'Exercises: S-04' fixture to 'S-396 (was S-04)').
    Unescaped quotes of each kind before it on the line, odd = inside; an
    apostrophe inside a word (`S-01's`) is not a quote."""
    line = text[text.rfind("\n", 0, at) + 1:at]
    for q in "'\"":
        if len(re.findall(rf"(?<!\\)(?<!\w){q}|(?<!\\){q}(?!\w)", line)) % 2:
            return True
    return False


def quoted(match: "re.Match") -> bool:
    """The id sits between matching quotes -- `'S-1'`, `"I-1"` -- so it is a
    value in test data, not a citation (11-28, issue #280). `A-02's` is not."""
    text, start, end = match.string, match.start(), match.end()
    return 0 < start and end < len(text) and text[start - 1] in "'\"" \
        and text[end] == text[start - 1]
# A directory ending in `/`, or a file with an extension, under at least one
# directory. A bare `and/or` is neither.
_PATH = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)+(?:[\w-]+(?:\.[\w-]+)*\.[A-Za-z0-9]+)?(?![\w/])"
)
_TOP_LEVEL = re.compile(
    r"^(?:(?:async\s+)?def\s+(\w+)|class\s+(\w+)|([A-Z][A-Z0-9_]*)\s*(?::|=(?!=)))"
)
_PYTHON_FENCES = ("", "python", "py", "python3")

IMPORTS = "Imports:"
ERRORS = "Errors:"
EXERCISES = "Exercises:"


@dataclasses.dataclass(frozen=True)
class Import:
    target: str  # a canonical entry id (`S-41`) or a dotted module path
    names: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class BodyFacts:
    imports: tuple[Import, ...] = ()
    imports_line_present: bool = False
    errors: tuple[str, ...] = ()
    exercises: tuple[str, ...] = ()
    defines: tuple[str, ...] = ()
    id_mentions: tuple[str, ...] = ()
    path_mentions: tuple[str, ...] = ()
    problems: tuple[str, ...] = ()


def parse(body: str, layer: str) -> BodyFacts:
    body = body if isinstance(body, str) else ""
    lines = body.splitlines()
    problems: list[str] = []
    imports: list[Import] = []
    errors: tuple[str, ...] = ()
    exercises: tuple[str, ...] = ()
    present = False

    if layer == SPEC:
        found = [line.strip() for line in lines if line.strip().startswith(IMPORTS)]
        present = bool(found)
        if found:
            first = next(line.strip() for line in lines if line.strip())
            if not first.startswith(IMPORTS):
                problems.append("Imports not on first line")
            if len(found) > 1:
                problems.append("more than one Imports line")
            imports = _imports_line(found[0][len(IMPORTS):], problems)
        errors = _list_line(lines, ERRORS, _DOTTED_NAME.match, problems)
    elif layer == TEST:
        exercises = tuple(
            _canonical(item)
            for item in _list_line(lines, EXERCISES, _canonical, problems)
        )

    defines = _defines(lines, problems)
    ids = (_canonical(m.group(0)) for m in _ID.finditer(body) if not quoted(m))
    paths = [m.group(0) for m in _PATH.finditer(body)]
    paths += [i.target for i in imports if _MODULE.match(i.target)]
    return BodyFacts(
        imports=tuple(imports),
        imports_line_present=present,
        errors=errors,
        exercises=exercises,
        defines=defines,
        id_mentions=_unique(i for i in ids if i),
        path_mentions=_unique(paths),
        problems=tuple(problems),
    )


# A fixed-shape history line: a whole line, parenthesised (optionally in `*`
# or `_`), opening `Supersedes` or `Raised as iss-NNNN`. DARK wrote 192, all
# `*(Supersedes ... .)*`, some with `Raised as iss-NNNN` inside. A ruling
# (`iss-0181 ruled ...`, `*(Updated for ... iss-0181 ...)*`) is NOT one: it
# can carry contract text, so it is never matched.
_PROVENANCE = re.compile(
    r"\n*^[ \t]*([*_]?)\((?:Supersedes\b|Raised as iss-\d+)[^\n]*\)\1[ \t]*$", re.M
)


def strip_provenance(body: str) -> str:
    """`body` without its provenance lines, and nothing else changed but the
    blank line each one stood behind."""
    body = body if isinstance(body, str) else ""
    out = _PROVENANCE.sub("", body)
    return out.lstrip("\n") if out != body else body


def _canonical(text: str) -> str | None:
    try:
        return str(identifiers.parse(text))
    except identifiers.InvalidIdentifier:
        return None


def _unique(items) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _target(text: str) -> str | None:
    return _canonical(text) or (text if _MODULE.match(text) else None)


def _imports_line(rest: str, problems: list[str]) -> list[Import]:
    if not rest.strip():
        return []
    out = []
    for item in rest.split(";"):
        head, _, tail = item.strip().partition(" ")
        target = _target(head)
        if target is None:
            # MS-22 (E-Q7): a bare group of names, target "" -- the names a
            # dependency's fence defines; mu-spec finds which one.
            bare = tuple(n.strip() for n in item.split(","))
            if item.strip() and all(_NAME.match(n) for n in bare):
                out.append(Import("", bare))
            else:
                problems.append(f"malformed Imports item: {item.strip()!r}")
            continue
        names = tuple(n.strip() for n in tail.split(","))
        if not tail.strip() or not all(_NAME.match(n) for n in names):
            problems.append(f"malformed Imports item: {item.strip()!r}")
            continue
        out.append(Import(target, names))
    return out


def fence_text(body: str) -> str:
    """Every code fence's contents, any language, joined."""
    return "\n".join(_FENCE_SPLIT.split(body or "")[1::2])


def defines(body: str, name: str) -> bool:
    """MS-22's name rule: `name` is a whole token inside one of the fences."""
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", fence_text(body)) is not None


def _list_line(lines, label, valid, problems) -> tuple[str, ...]:
    """The comma-separated items of the first line starting with `label`."""
    line = next((l.strip() for l in lines if l.strip().startswith(label)), None)
    if line is None or not line[len(label):].strip():
        return ()
    good = []
    for item in (i.strip() for i in line[len(label):].split(",")):
        if valid(item):
            good.append(item)
        else:
            problems.append(f"malformed {label[:-1]} item: {item!r}")
    return tuple(good)


def _defines(lines, problems) -> tuple[str, ...]:
    """Top-level def / class / CONSTANT names in python code fences. Column 0
    is top level; a regex rather than `ast`, because a spec's code is stubs
    and fragments (`...`, `…`) that need not parse."""
    names, fence = [], None
    for line in lines:
        if line.lstrip().startswith("```"):
            fence = None if fence is not None else line.lstrip()[3:].strip().lower()
            continue
        if fence in _PYTHON_FENCES:
            m = _TOP_LEVEL.match(line)
            if m:
                names.append(next(g for g in m.groups() if g))
    if fence is not None:
        problems.append("unclosed code fence")
    return _unique(names)


def interface(body: str) -> list[str]:
    """What a neighbour needs of an entry without its body: the `Imports:` and
    `Errors:` lines, and each top-level def / class / CONSTANT line in its
    python fences, verbatim (11-15)."""
    out, fence = [], None
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            fence = None if fence is not None else stripped[3:].strip().lower()
            continue
        if fence is None and stripped.startswith((IMPORTS, ERRORS)):
            out.append(stripped)
        elif fence in _PYTHON_FENCES and _TOP_LEVEL.match(line):
            out.append(line.rstrip())
    return out


# Caps in characters, (soft, hard), for new amendments only (MS-20; values
# from the entry-size grilling Q5/Q10, 12-18). Soft is reported, hard
# refuses. The one place these live: /prompts serves them (MS-25).
CAPS = {identifiers.INTENT: (1000, 2500), identifiers.BEHAVIOUR: (1000, 2500),
        identifiers.ARCHITECTURE: (2000, 5000), SPEC: (2000, 5000), TEST: (1000, 2500)}
TITLE_CAPS = (80, 160)
PURPOSE_CAPS = (200, 500)


# What a body holds per layer (entry-size grilling Q6/Q12, 12-18; MS-21
# enforces only `required`). Served by /prompts (MS-25), never retyped.
SECTIONS = {
    identifiers.INTENT: {
        "required": [],
        "keep": ["one prose paragraph", "Done / People / Entry points as short lines"],
        "drop": []},
    identifiers.BEHAVIOUR: {
        "required": [],
        "keep": ["Promise"],
        "drop": ["Falsifiable from outside when it quotes the intent"]},
    identifiers.ARCHITECTURE: {
        "required": [],
        "keep": ["Decision", "Rejected", "Boundary", "Carried down"],
        "drop": ["free-standing rationale prose"]},
    SPEC: {
        "required": ["a code fence holding the interface, or a line `Interface: none`",
                     "an `Imports:` first line, names only, when depends_on is non-empty"],
        "keep": ["Imports", "the signature fence", "Errors", "contract prose complete for the module run",
                 "Tests: one line per obligation"],
        "drop": ["Forced by", "Free choices", "module line (rendered)", "provenance notes"]},
    TEST: {
        "required": [],
        "keep": ["Catches", "Harness", "Arrange", "Assert"],
        "drop": ["File (rendered)", "Reachability", "provenance notes"]},
}


def rules_text() -> str:
    """The entry rules, generated from the constants above: what /prompts
    appends to its default and reference tiers (MS-25)."""
    out = ["## Entry rules (generated from mu-spec's constants)", "",
           "Each entry states only what is new relative to its parent, and is "
           "complete for whoever builds from it. Caps are in characters: over "
           "the soft cap is reported, over the hard cap is refused.", "",
           f"- Title: soft {TITLE_CAPS[0]}, hard {TITLE_CAPS[1]}. "
           f"Test purpose: soft {PURPOSE_CAPS[0]}, hard {PURPOSE_CAPS[1]}."]
    for layer, (soft, hard) in CAPS.items():
        s = SECTIONS[layer]
        line = f"- {identifiers.LAYER_NAMES[layer]} ({layer}): body soft {soft}, hard {hard}."
        if s["required"]:
            line += " Required: " + "; ".join(s["required"]) + "."
        line += " Keep: " + ", ".join(s["keep"]) + "."
        if s["drop"]:
            line += " Drop: " + ", ".join(s["drop"]) + "."
        out.append(line)
    out += ["",
            f"- {HARNESS} the one line naming what a test scenario runs in: a fixture, launcher, store "
            "builder or fake that a spec entry declares, or `Harness: none` when it only calls its "
            "parent's interface in-process. Required on every new test entry in a project whose "
            "test rules turn it on (get_test_rules); never assume processes, ports, sockets, sleeps, "
            "browsers or a live-store copy the line does not name.",
            "- Test cost: check a promise at the smallest scale that can fail it -- sample the largest "
            "case plus a few instead of sweeping every value; a small store for in-process properties; "
            "ask the system for a free port, never a fixed one, so tests run in parallel; never re-run "
            "another check inside Arrange; one scenario under about a minute.",
            "",
            "When a project's test rules turn `acceptance` on (B+C, PU e4755074), for new entries:",
            "- An acceptance test derives from exactly one behaviour entry and checks its promise "
            "on the public surface only (CLI, HTTP, /tools), never an internal symbol: 1-3 per "
            "promise, the main path plus one per restricting clause. It arranges through a "
            f"declared harness (`{HARNESS} <name>`), sits in the behaviour's slice, and asserts "
            "shapes, rules and agreement between answers -- never amounts from live data. No new "
            "test entry derives from a spec entry.",
            f"- A spec entry carries `{TESTS}` with numbered items (`1.`, `2.`): its own test "
            "definition, which the build turns into tests and cites as `S-n#k`.",
            "- A harness is a spec entry's section `Harness <name>:` -- run kind, what exists "
            "before Arrange, resources, helpers -- and depends on the spec entries defining the "
            "wire and the answer shapes its helpers speak. A deployment fact in it is probed, "
            "never assumed. get_acceptance_context serves an author the promise, the promises "
            "it depends on, and the named harness with what it reads."]
    return "\n".join(out) + "\n"


TESTS = "Tests:"
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+\S")
_DECLARES = re.compile(r"^\s*Harness\s+([A-Za-z0-9_.-]+)\s*:")


def has_tests_clause(body: str) -> bool:
    """A `Tests:` line followed by at least one numbered item (`1.` or `1)`)
    before the next blank-line-separated paragraph (Andrey 12-27, PU e4755074)."""
    lines = (body or "").splitlines()
    for at, line in enumerate(lines):
        if line.strip() != TESTS:
            continue
        for item in lines[at + 1:]:
            if not item.strip():
                break
            if _NUMBERED.match(item):
                return True
    return False


def harness_declared(body: str) -> list[str]:
    """Names a spec body declares as harness sections: `Harness <name>:`."""
    return [m.group(1) for m in map(_DECLARES.match, (body or "").splitlines()) if m]


def harness_named(body: str) -> str | None:
    """The name a test's `Harness:` line gives (`none` included), first word
    only; None without the line."""
    for line in (body or "").splitlines():
        s = line.strip()
        if s.startswith(HARNESS) and s[len(HARNESS):].strip():
            return s[len(HARNESS):].split()[0]
    return None


HARNESS = "Harness:"


def names_harness(body: str) -> bool:
    """A line starting `Harness:` with something after it (Andrey 12-27)."""
    return any(l.strip().startswith(HARNESS) and l.strip()[len(HARNESS):].strip()
               for l in (body or "").splitlines())


def cap_check(layer: str, title: str, body: str, purpose: str) -> tuple[list[str], list[dict]]:
    """(hard refusals, soft rows) for one new entry. A refusal names the
    remedy; a soft row is {field, chars, soft, hard}."""
    refusals, soft = [], []
    for field, text, (lo, hi) in (("title", title, TITLE_CAPS),
                                  ("body", body, CAPS[layer]),
                                  ("purpose", purpose, PURPOSE_CAPS)):
        n = len(text or "")
        if n > hi:
            refusals.append(
                f"{field} is {n} chars, over the {layer} hard cap of {hi} -- "
                f"split: {n - hi} over cap"
                + ("; a title is a one-line name" if field == "title" else ""))
        elif n > lo:
            soft.append({"field": field, "chars": n, "soft": lo, "hard": hi})
    return refusals, soft


_ISSUE_REF = re.compile(r"\biss-\d+\b")
_WORDS = re.compile(r"[A-Za-z0-9_]+")


def _prose(body: str) -> str:
    """The body outside its fences, without the Imports line."""
    pieces = _FENCE_SPLIT.split(body or "")[0::2]
    return "\n".join(line for line in "\n".join(pieces).splitlines()
                     if not line.strip().startswith(IMPORTS))


def _grams(text: str, n: int = 8) -> set:
    w = _WORDS.findall(text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def hints(body: str, layer: str, parent_bodies: list[str]) -> list[tuple[str, str]]:
    """MS-23: report-only hints on a new body -- structural facts mu-spec
    already holds (E-Q11, D27), repair history (E-Q16), more than one
    contract in an S, and restating the parent (grilling Q6/Q12). Each is
    (kind, detail); none ever refuses."""
    body = body or ""
    prose = _prose(body)
    out: list[tuple[str, str]] = []
    if layer == TEST and any(l.strip().startswith("File:") for l in body.splitlines()):
        out.append(("file_line", "the test's file is rendered from the module map -- drop the `File:` line"))
    ids = _unique(c for c in (_canonical(m.group(0)) for m in _ID.finditer(prose) if not quoted(m)) if c)
    if ids:
        out.append(("structural_id", f"the body cites {', '.join(ids)} -- edges hold ids; name the thing instead"))
    if layer in (SPEC, TEST):
        paths = _unique(m.group(0) for m in _PATH.finditer(prose))
        if paths:
            out.append(("module_path", f"{', '.join(paths)} -- module paths are rendered from the module map"))
    if _PROVENANCE.search(body) or _ISSUE_REF.search(prose):
        out.append(("provenance", "repair history in the body -- the lifecycle log keeps it; drop it"))
    fences = len(_FENCE_SPLIT.findall(body)) // 2
    if layer == SPEC and fences > 1:
        out.append(("definitions", f"{fences} code fences -- one contract per S; split if these are separate"))
    forced = any(l.strip().lower().startswith("forced by") for l in body.splitlines())
    mine = _grams(prose)
    overlap = max((len(mine & _grams(p)) / len(mine) for p in parent_bodies), default=0) if mine else 0
    if forced or overlap > 0.3:
        out.append(("restated_parent",
                    "restates its parent" + (f" ({overlap:.0%} of its 8-word runs)" if overlap > 0.3 else "")
                    + " -- state only what is new; readers get the parent"))
    return out


def interface_text(body: str, layer: str) -> str:
    """The interface of an entry in any language (E-Q6, D7). For S and T:
    the `Imports:`/`Errors:` lines and every code fence verbatim, fence lines
    included, in body order; an unclosed fence runs to the end. For I, B and
    A: the first paragraph that is not a heading."""
    lines = (body or "").splitlines()
    if layer not in (SPEC, TEST):
        for para in re.split(r"\n\s*\n", "\n".join(lines)):
            if para.strip() and not para.lstrip().startswith("#"):
                return para.strip()
        return ""
    out, in_fence = [], False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out.append(line)
        elif in_fence:
            out.append(line)
        elif stripped.startswith((IMPORTS, ERRORS)):
            out.append(stripped)
    return "\n".join(out)


_CLOSER = re.compile(r"^[\s)\]};,]*$")


def signature_text(body: str, layer: str) -> str:
    """A neighbour's interface, smaller than interface_text (Andrey 12-18):
    for S and T the Imports/Errors lines and only the unindented lines of
    each fence -- the declarations -- without lines that just close a
    bracket. I, B and A are the same as interface_text."""
    if layer not in (SPEC, TEST):
        return interface_text(body, layer)
    # ponytail: indentation stands in for a parser, so a python method (one
    # indent in) is dropped with its body; a per-language reader if that bites.
    out, in_fence = [], False
    for line in (body or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
        elif in_fence:
            if line[:1] not in (" ", "\t") and not _CLOSER.match(line):
                out.append(line)
        elif stripped.startswith((IMPORTS, ERRORS)):
            out.append(stripped)
    return "\n".join(out)


# The Python code reader (CodeFacts: classes, members, references, sweeps)
# went with the kinds that used it (MS-41, MS-42): the spec does not parse a
# language. Fences are read verbatim, by token.
_FENCE_SPLIT = re.compile(r"^[ \t]*```", re.M)


# -- LEGACY ------------------------------------------------------------------
#
# Best-effort reading of the pre-D4 prose form DARK was written in:
#   Module: `path`. <libs>. Imports `X`/`Y` (S·NN); `Z` from `pkg.mod`, ...
# It exists so DARK replays (V1, replay/harness.py) can feed the import gates.
# New bodies use the `Imports:` line and `parse`; do not extend this, delete
# it when nothing replays pre-D4 bodies.
#
# Within each sentence opening `Imports`: backticked names accumulate, and a
# parenthesised id list assigns them to each id in it (`(S·45, S·40)` gives
# both ids the same names -- the prose does not say which is whose). A
# backticked dotted module takes the pending names, or, with none pending,
# the names that trail it to the end of the sentence (`from `dark.record`:
# `A`, `B``). Names left with no target are dropped.

_LEGACY_START = re.compile(r"(?:^|(?<=\. )|(?<=\n))Imports\b(?!:)")
_LEGACY_TOKEN = re.compile(r"`([^`\n]*)`|\(([^)\n]*)\)")


def legacy_imports(body: str) -> tuple[Import, ...]:
    body = body if isinstance(body, str) else ""
    out: list[Import] = []
    for start in _LEGACY_START.finditer(body):
        # "... and reaches `X` only through `Y()`": X is not imported (S-80).
        sentence = _sentence(body, start.end()).split(" reaches ", 1)[0]
        pending: list[str] = []
        trailing = None
        for tok in _LEGACY_TOKEN.finditer(sentence):
            code, paren = tok.groups()
            if paren is not None:
                ids = [c for c in (_canonical(m.group(0)) for m in _ID.finditer(paren)) if c]
                if ids and pending:
                    out += [Import(i, tuple(pending)) for i in ids]
                    pending = []
            elif _NAME.match(code):
                pending.append(code)
            elif _MODULE.match(code):
                if pending:
                    out.append(Import(code, tuple(pending)))
                    pending = []
                else:
                    trailing = code
        if pending and trailing:
            out.append(Import(trailing, tuple(pending)))
    return tuple(out)


def _sentence(body: str, i: int) -> str:
    """From `i` to the first full stop outside backticks and parentheses, or a
    blank line."""
    tick, depth, j = False, 0, i
    while j < len(body):
        c = body[j]
        if c == "`":
            tick = not tick
        elif not tick and c == "(":
            depth += 1
        elif not tick and c == ")":
            depth = max(0, depth - 1)
        elif not tick and depth == 0 and c == "." and (j + 1 == len(body) or body[j + 1].isspace()):
            break
        elif body.startswith("\n\n", j):
            break
        j += 1
    return body[i:j]
