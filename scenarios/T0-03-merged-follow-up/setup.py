"""T0-03: a merged issue whose contract moves gets a follow-up and stays closed;
its dependent, whose own text did not move, is not re-blocked (MS-64a/64b)."""


def run(ctx):
    ctx.ship("first")
    repo = ctx.tracker.repo
    n, dep = ctx.number("S-02-T"), ctx.number("S-02")
    ctx.tracker.close(n, "completed")
    before = ctx.tracker.issue_state(repo, n)
    ctx.move("S-02-T")
    ctx.cut()
    out = ctx.ship("moved")
    after = ctx.tracker.issue_state(repo, n)
    ctx.fact("merged_untouched", (after["state"], after["body"]) == ("closed", before["body"]))
    follow = [f["number"] for f in out["follow_ups"]]
    ctx.fact("dependent_blockers", sorted(b["number"] for b in ctx.tracker.blocked_by(repo, dep)))
    ctx.fact("dependent_on_follow_up", any(f in ctx.out["facts"]["dependent_blockers"] for f in follow))
