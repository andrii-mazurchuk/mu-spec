"""T0-04: a superseded S under lineage keys keeps its unit and its issue: the
tests are restated onto the successor and the open issue is edited in place."""


def run(ctx):
    ctx.ship("first")
    n = ctx.number("S-05")
    [new_s] = ctx.move("S-05", extra="\n\nRevised: reports carry a total line.")
    ctx.fact("restated", ctx.restate_tests("S-05"))  # [] when MS-31 repointed them
    ctx.cut()
    out = ctx.ship("moved")
    ctx.fact("successor", new_s)
    ctx.fact("same_issue", ctx.number("S-05") == n)
    ctx.fact("edited_keys", sorted(e["key"] for e in out["edited"]))
