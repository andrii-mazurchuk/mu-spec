"""T0-02: a claimed issue whose contract moves gets a follow-up; the claimed
issue itself is never edited (MS-63)."""

from scenarios.fixtures import PICKUP


def run(ctx):
    ctx.ship("first")
    n = ctx.number("S-02-T")
    ctx.tracker.claim(n, PICKUP)
    before = ctx.tracker.issue_state(ctx.tracker.repo, n)["body"]
    ctx.move("S-02-T")
    ctx.cut()
    out = ctx.ship("moved")
    ctx.fact("claimed_untouched", ctx.tracker.issue_state(ctx.tracker.repo, n)["body"] == before)
    ctx.fact("follow_up_of_claimed", [f["follow_up_of"] for f in out["follow_ups"]] == [n])
