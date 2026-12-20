"""T0-05: a shipped test unit spanning two files grows past SPLIT_BUDGET: the
whole issue is withdrawn, one part per file is created, and its dependents'
links move onto the parts (MS-67)."""

GROWTH = "\n\nRevised, long form:\n" + "- the case holds under load as stated.\n" * 13


def run(ctx):
    ctx.ship("first")
    repo = ctx.tracker.repo
    whole, impl = ctx.number("S-05-T"), ctx.number("S-05")
    for entry in [str(e) for e in ctx.unit("S-05-T").entries[:2]]:
        ctx.move("S-05-T", entry=entry, extra=GROWTH)
    ctx.cut()
    ctx.fact("parts_in_cut", [k for k in ctx.cut_keys() if k.startswith("S-05-T")])
    out = ctx.ship("split")
    parts = sorted(c["number"] for c in out["created"] if c["key"].startswith("S-05-T"))
    ctx.fact("whole_closed", ctx.tracker.issue_state(repo, whole)["state"] == "closed")
    blockers = sorted(b["number"] for b in ctx.tracker.blocked_by(repo, impl))
    ctx.fact("impl_waits_on_parts", len(parts) == 2 and set(parts) <= set(blockers) and whole not in blockers)
