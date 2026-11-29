"""auto_ship's check and its cut are one world (Andrey, 11-29). An amendment
landing between them put an unchecked change -- an architecture entry
st_only exists to hold back -- into a cut shipped without a person's press."""

from __future__ import annotations

import threading

from mu_spec import service
from mu_spec.server import handle

from test_server import prompts, seed, store  # noqa: F401


def _held_elsewhere(lock) -> bool:
    """Whether another thread is shut out of the store lock right now."""
    got = []

    def probe():
        got.append(lock.acquire(timeout=0.05))
        if got[0]:
            lock.release()
    t = threading.Thread(target=probe)
    t.start()
    t.join()
    return not got[0]


def test_conditions_and_cut_both_run_under_the_store_lock(store, prompts, monkeypatch):
    seed(store, prompts)
    seen = {}

    def conditions(s, project, busy=False):
        seen["check"] = _held_elsewhere(s.lock)
        return {"allowed": True, "failed": [], "base_cut": None, "conditions": {}}

    def cut(s, project, body, check, events=None, now_fn=None, actor="unknown"):
        seen["cut"] = _held_elsewhere(s.lock)
        return {"cut": False, "reason": "test stops here"}

    monkeypatch.setattr(service, "auto_ship_conditions", conditions)
    monkeypatch.setattr(service, "auto_ship_cut", cut)
    status, _, _ = handle("POST", "/projects/m/auto_ship", store, prompts, {},
                          now_fn=lambda: 1.0)
    assert status == 409
    assert seen == {"check": True, "cut": True}
