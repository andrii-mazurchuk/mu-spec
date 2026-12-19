"""Tool calls shipped to the log unit (MS-73, R-Q11, ST).

One `system_message` per manifest tool call, `kind: tool_call`, carrying the
tool, project, caller, outcome, latency, reply size and each parameter's
*size* -- never a value, never a body. The log unit is found in peers.json by
its `log_write` capability, never by name. Entries leave from a background
thread through a bounded queue; a full queue or a peer that is down drops
the entry and counts it (`log_dropped` in /stats). With no such peer nothing
is queued, and nothing ever fails a request.
"""

from __future__ import annotations

import json
import queue
import threading
import urllib.request
from pathlib import Path
from typing import Callable

CAPABILITY = "log_write"
SOURCE_UNIT = "mu-spec"


def _post(url: str, entry: dict) -> None:
    request = urllib.request.Request(
        url, data=json.dumps(entry).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=5):
        pass


class Shipper:
    def __init__(self, peers_path: Path, counters, send: Callable[[str, dict], None] = _post,
                 start: bool = True, max_queue: int = 1000) -> None:
        self._peers_path = Path(peers_path)
        self._send = send
        self._counters = counters
        self._queue: "queue.Queue[dict]" = queue.Queue(maxsize=max_queue)
        self._url: "str | None" = None
        self._stamp = None
        if start:
            threading.Thread(target=self._run, daemon=True).start()

    def _peer_url(self) -> "str | None":
        """The log peer's /entries, re-read when peers.json changes (the
        gateway rewrites it on every start)."""
        try:
            stat = self._peers_path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            return None
        if stamp != self._stamp:
            self._stamp, self._url = stamp, None
            try:
                units = json.loads(self._peers_path.read_text(encoding="utf-8")).get("units") or []
            except (OSError, ValueError, AttributeError):
                units = []
            for unit in units:
                if isinstance(unit, dict) and CAPABILITY in (unit.get("capabilities") or ()):
                    self._url = str(unit.get("base_url") or "").rstrip("/") + "/entries"
                    break
        return self._url

    def record(self, *, tool: str, project: str, caller: "str | None", status: int,
               latency_ms: float, reply_bytes: int, params: "dict | None") -> None:
        url = self._peer_url()
        if url is None:
            return
        payload = {
            "kind": "tool_call", "tool": tool, "project": project or None,
            "caller": caller or None, "outcome": "ok" if status < 400 else "error",
            "status": status, "latency_ms": round(latency_ms, 1), "reply_bytes": reply_bytes,
            # Sizes only: what was asked is the caller's business (never a body).
            "params": {str(k): len(v) if isinstance(v, str) else len(json.dumps(v))
                       for k, v in (params or {}).items()},
        }
        try:
            self._queue.put_nowait({"url": url, "entry": {
                "source_unit": SOURCE_UNIT, "entry_type": "system_message", "payload": payload}})
        except queue.Full:
            self._counters.log_dropped += 1

    def drain(self) -> None:
        """Send everything queued, on this thread (tests; the loop uses it too)."""
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            self._ship(item)

    def _ship(self, item: dict) -> None:
        try:
            self._send(item["url"], item["entry"])
        except Exception:  # noqa: BLE001 -- the peer being down is normal
            self._counters.log_dropped += 1

    def _run(self) -> None:
        while True:
            self._ship(self._queue.get())
