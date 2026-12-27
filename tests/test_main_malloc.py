"""PU 9e8bf822: glibc's per-thread arenas grew the node process ~100 MB/h.
Repro (python:3.12-slim, real threaded server, 6 clients, 11 min): 188 -> 281 MB
uncapped, 141 -> 149 MB with two arenas and a periodic trim."""

from mu_spec import main


class FakeLibc:
    def __init__(self):
        self.calls = []

    def mallopt(self, param, value):
        self.calls.append(("mallopt", param, value))
        return 1

    def malloc_trim(self, pad):
        self.calls.append(("malloc_trim", pad))
        return 1


def test_caps_arenas_and_trims_on_a_timer():
    libc, ticks = FakeLibc(), []
    trim = main.limit_malloc(load=lambda: libc, every=lambda fn: ticks.append(fn))
    assert libc.calls == [("mallopt", main.M_ARENA_MAX, main.ARENAS)]
    assert len(ticks) == 1 and trim is ticks[0]
    ticks[0]()
    assert libc.calls[-1] == ("malloc_trim", 0)


def test_no_glibc_is_a_no_op():
    def missing():
        raise OSError("no libc.so.6")
    assert main.limit_malloc(load=missing, every=lambda fn: None) is None


def test_a_libc_without_the_symbols_is_a_no_op():
    class Musl:
        pass
    assert main.limit_malloc(load=lambda: Musl(), every=lambda fn: None) is None
