# mu-spec

The memory unit holding the derivation graph of a project: a five-layer
specification — intent, behaviour, architecture, implementation spec, code —
in which every entry declares what it derives from.

Those edges make the blast radius of a change mechanically computable, so
work and review can be scoped to the radius instead of to whole documents.

## Asking it for something

**Everything from outside goes to `POST /inbox`.** You never name a layer
and never write an entry — you say what you want, and the request's `type`
decides how deep the change may reach:

- `initiate` — start a project from a raw idea
- `feature` — something the product does not do yet

`targets` is optional and usually omitted. You are not expected to know how
the design is laid out — that is generally why you are asking.

Something wrong with an existing entry, a question about it, or a request
for scenarios that would catch it failing is not a request: file it with
`raise_issue(project, target=<entry>, kind, claim)` against that entry.
(`correction`, `verification`, `comment` and `question` requests already
stored still load and filter; new ones are refused.)

There is deliberately no way to edit the spec directly. Fixing something low
while the layers above still say the old thing is how the artifacts start
lying, so a correction has to enter at the layer it is filed against and be
carried down from there.

## Asking it a question

Ask mu-spec for: what an entry says, what derives from it, what it derives
from, which entries a change touches, what order the slices may be worked in,
and whether the graph currently holds together. **Read with `get_context`
first**: it returns an entry (or a slice-layer) with exactly what an author
needs around it — parents in full, dependencies at their interface, importers
and children as headers — and never refuses: a reply that would be too big
steps down and says `reduced`. `get_entry` reads one entry by id (`view=` for
less), `check_gates` says what is broken or left to do (`summary=true`,
`kinds=` to stay small).

## Writing and changing it (agents operating the graph)

`submit_amendment` writes entries of one layer, citing the request or the
issue they answer. Preview with `dry_run: true` and commit that preview by its
`draft`; change a few words with a patch (`edits`) instead of resending a
body. A retired parent strands what depended on it: carry each stranded entry
over with `reaffirm` when it still holds word for word, or restate it.
Something wrong with an entry is `raise_issue` against it (a semantic one
replies with what it holds — `get_holds`); `list_issues`, `close_issue` and
`retarget_issue` work the queue. A module run declares files with
`declare_module` (many at once, `closes_issue` for what they answer) and reads
them back with `list_modules`; auditors leave `record_audit`. Every write takes
an `idempotency_key`: a timed-out write may still have landed. This unit's own
documents are `list_docs` / `get_doc`.

Two health questions, reported separately. **Sound** means every edge lands
where it should: nothing derives from something missing, retired or out of
layer, no slice cycle, no concern reaching into a feature slice. Unsound
blocks work. **Complete** means knowledge has reached spec on every branch;
incomplete is just the to-do list, and never blocks.

## What it does not do

mu-spec computes; it does not reason and does not execute. It stores entries
and answers questions about the graph. Deciding what a request means,
interviewing whoever sent it, grouping behaviours by what they are about,
ruling whether a slicing is any good, and writing the derived entries all
belong to whoever calls it. It does not run git either — the diff audit takes
the paths you touched as an argument.

It also measures itself: how many slices a typical change had to touch, where
corrections entered, how cohesive each slice is, and the whole lifecycle of a
project in order. All of that is **reported and never enforced** — no gate
fires on any of it.

Two further tiers say how to use it. `GET /prompts/reference` is the
authoring contract: the shape of an entry, what will be refused and why, and
how to read without loading everything. `GET /prompts/wayfinding` is the
other half: how to run an effort that fills the graph in, one layer per map,
and which skills resolve which kind of open question.

`GET /skills` names those skills. None of them ship from here — this system
has no standard for sharing skills yet, and a unit that started shipping
them would be setting that standard by accident.

Identifiers are permanent — never reused, never renumbered — and encode
layer and creation order only, never slice. Amendments are append-only.
Retrieval is graph traversal, not similarity search.
