"""/stats under load (gateway 12-28): a spec batch pushed it past the proxy's
5 s, the deploy guard read 'stats unreadable, assumed busy', and a deploy
stalled. The heavy metrics are served from a cache at most STATS_TTL_S old;
a stale answer comes back at once while one background refresh runs."""

from __future__ import annotations

from mu_spec import service


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_fresh_is_cached_stale_is_served_and_refreshed_in_the_background(tmp_path, monkeypatch):
    calls, queued = [], []
    monkeypatch.setattr(service, "unit_metrics",
                        lambda *a, **k: (calls.append(1), {"n": len(calls)})[1])
    clock = Clock()

    class Store:
        def root(self):
            return tmp_path

    store = Store()
    first = service.cached_unit_metrics(store, None, None, clock, queued.append)
    assert first["n"] == 1 and first["stats_age_s"] == 0.0
    clock.t += 10
    assert service.cached_unit_metrics(store, None, None, clock, queued.append)["n"] == 1
    assert queued == []                                   # fresh: nothing recomputed
    clock.t += service.STATS_TTL_S
    stale = service.cached_unit_metrics(store, None, None, clock, queued.append)
    assert stale["n"] == 1 and stale["stats_age_s"] >= service.STATS_TTL_S
    assert len(queued) == 1                               # one refresh, off the request
    service.cached_unit_metrics(store, None, None, clock, queued.append)
    assert len(queued) == 1, "a refresh already running is not started twice"
    queued[0]()
    assert service.cached_unit_metrics(store, None, None, clock, queued.append)["n"] == 2
