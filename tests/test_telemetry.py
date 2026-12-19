"""MS-73: each tool call goes to mu-logs as one `system_message` (kind
tool_call), found by capability in peers.json, sent off the request path.
No peer, a full queue, or a peer that is down never breaks a request."""

from __future__ import annotations

import json

from mu_spec.server import Counters
from mu_spec.telemetry import Shipper


def _peers(tmp_path, with_log=True):
    units = [{"name": "anything", "base_url": "http://logs:1",
              "capabilities": ["log_write"] if with_log else ["other"]}]
    path = tmp_path / "peers.json"
    path.write_text(json.dumps({"units": units}), encoding="utf-8")
    return path


def _call(**kw):
    return {"tool": "get_entry", "project": "m", "caller": "spec-author", "status": 200,
            "latency_ms": 3.2, "reply_bytes": 512,
            "params": {"id": "S-01", "body": "a secret body " * 50}, **kw}


def test_sends_one_system_message_per_call(tmp_path):
    sent = []
    s = Shipper(_peers(tmp_path), send=lambda url, entry: sent.append((url, entry)),
                counters=Counters(), start=False)
    s.record(**_call())
    s.drain()
    (url, entry), = sent
    assert url == "http://logs:1/entries"
    assert (entry["source_unit"], entry["entry_type"]) == ("mu-spec", "system_message")
    p = entry["payload"]
    assert (p["kind"], p["tool"], p["outcome"], p["caller"]) == ("tool_call", "get_entry", "ok",
                                                                "spec-author")


def test_never_sends_bodies(tmp_path):
    sent = []
    s = Shipper(_peers(tmp_path), send=lambda url, entry: sent.append(entry),
                counters=Counters(), start=False)
    s.record(**_call())
    s.drain()
    text = json.dumps(sent)
    assert "secret" not in text and "S-01" not in text
    assert sent[0]["payload"]["params"] == {"id": 4, "body": len("a secret body " * 50)}


def test_no_peer_degrades(tmp_path):
    sent, counters = [], Counters()
    for peers in (_peers(tmp_path, with_log=False), tmp_path / "missing.json"):
        s = Shipper(peers, send=lambda url, entry: sent.append(entry), counters=counters,
                    start=False)
        s.record(**_call())
        s.drain()
    assert sent == [] and counters.log_dropped == 0


def test_queue_full_drops_and_counts(tmp_path):
    counters = Counters()
    s = Shipper(_peers(tmp_path), send=lambda url, entry: None, counters=counters,
                start=False, max_queue=2)
    for _ in range(5):
        s.record(**_call())
    assert counters.log_dropped == 3

    def down(url, entry):
        raise OSError("connection refused")

    s2 = Shipper(_peers(tmp_path), send=down, counters=counters, start=False)
    s2.record(**_call())
    s2.drain()
    assert counters.log_dropped == 4


def test_handle_ships_manifest_tools_only(tmp_path):
    from mu_spec.server import handle
    from test_stats import _project_in

    store = _project_in(tmp_path, "h")
    sent, counters = [], Counters()
    s = Shipper(_peers(tmp_path), send=lambda url, entry: sent.append(entry["payload"]),
                counters=counters, start=False)
    handle("GET", "/projects/m/entries/S-01?caller=author", store, store.root(),
           counters=counters, telemetry=s)
    handle("GET", "/stats", store, store.root(), counters=counters, telemetry=s)
    handle("GET", "/health", store, store.root(), counters=counters, telemetry=s)
    handle("POST", "/projects/m/issues", store, store.root(),
           {"target": "S-01", "kind": "additive", "claim": "never shipped text"},
           counters=counters, telemetry=s)
    s.drain()
    assert [(p["tool"], p["caller"], p["project"]) for p in sent] == [
        ("get_entry", "author", "m"), ("raise_issue", None, "m")]
    assert "never shipped text" not in json.dumps(sent)
