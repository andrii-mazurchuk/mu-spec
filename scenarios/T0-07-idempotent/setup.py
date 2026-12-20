"""T0-07: Ship twice with nothing changed; the second press writes nothing."""


def run(ctx):
    ctx.ship("first")
    ctx.ship("again")
