"""T0-08: the MS-64b positive case. S-02-T is merged and its contract moves
(follow-up); S-02, which depends on it, has its own text moved in the same cut,
so it is re-blocked onto the follow-up instead of the merged original."""


def run(ctx):
    ctx.ship("first")
    repo = ctx.tracker.repo
    merged, dep = ctx.number("S-02-T"), ctx.number("S-02")
    ctx.tracker.close(merged, "completed")
    ctx.move("S-02-T")
    ctx.move("S-02", extra="\n\nRevised: readers also page.")
    ctx.cut()
    out = ctx.ship("moved")
    follow = [f["number"] for f in out["follow_ups"] if f["key"] == "S-02-T"]
    dep_now = ctx.number("S-02")
    blockers = sorted(b["number"] for b in ctx.tracker.blocked_by(repo, dep_now))
    ctx.fact("dependent_on_follow_up", bool(follow) and follow[0] in blockers)
    ctx.fact("dependent_off_merged", merged not in blockers)
    ctx.fact("same_dependent_issue", dep_now == dep)
