"""T0-06: a Ship dies right after its first hold lands. The hold is visible in
GET /emit (from the journal, MS-68); the next Ship resumes, releases it and
finishes the edit (MS-61)."""


def run(ctx):
    ctx.ship("first")
    ctx.move("S-01-T")
    ctx.cut()
    ctx.ship("killed", die_after_hold=1)
    ctx.fact("held_on_tracker", len(ctx.tracker.held()))
    ctx.fact("held_in_journal", len(ctx.call("GET", ctx.p("/emit"))["holds"]))
    ctx.ship("resumed")
    ctx.fact("held_after", ctx.tracker.held())
