"""T0-01: Ship judges "changed" by the spec's fingerprint against its own
record, never by the text on GitHub: a hand-edited issue whose spec did not move
is left alone. And two units writing one file are ordered natively (MS-66).

Not here: the MS-65 restate wave. It needs an OLD renderer's record and the new
code in one run, which a single-version tier-0 run cannot produce honestly; the
12-19/20 lab covered it (PU 022c1d2d), and it happened once, at the deploy."""

from mu_spec.emit import _machine_block


def run(ctx):
    ctx.ship("first")
    repo = ctx.tracker.repo
    live = ctx.live()
    edited = live["S-01-T"]["number"]
    state = ctx.tracker.issue_state(repo, edited)
    ctx.tracker.update_issue(repo, edited, state["title"], state["body"] + "\n\nA person's note.")
    ctx.ship("again")
    ctx.fact("hand_edit_kept", ctx.tracker.issue_state(repo, edited)["body"].endswith("A person's note."))
    ctx.fact("held_after", ctx.tracker.held())
    shared = [_machine_block(ctx.tracker.issue_state(repo, live[k]["number"])["body"]).get("order", {})
              for k in ("S-03", "S-04")]
    ctx.fact("overlap_ordered", any("overlap" in o.values() for o in shared))
