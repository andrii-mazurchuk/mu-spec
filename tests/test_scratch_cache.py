"""A dry run's scratch copy must not outlive it in the read cache. Each one
lives under a fresh temp path, so every key it cached was new and never
replaced: the node's process reached 2.6 GB (11-27)."""

from __future__ import annotations

from pathlib import Path

from mu_spec import storage
from mu_spec.graph import Entry
from mu_spec.identifiers import parse
from mu_spec.storage import ProjectStore, scratch_dir


def _keys_under(prefix: str) -> list:
    return [k for k in storage._MEMO
            if any(isinstance(part, str) and part.startswith(prefix) for part in k)]


def test_a_scratch_copy_leaves_nothing_cached_after_its_dir_closes(tmp_path):
    store = ProjectStore(tmp_path / "real")
    store.create_project("p")
    store.append("p", [Entry(id=parse("I-1"), body="x")])
    store.load_graph("p")

    with scratch_dir() as tmp:
        copy = store.scratch("p", Path(tmp) / "after")
        copy.load_graph("p")
        assert _keys_under(tmp)  # the copy was cached while it lived
    assert not _keys_under(tmp)
    assert _keys_under(str(tmp_path / "real"))  # the real store keeps its cache


def test_a_dry_run_amendment_leaves_no_cache_behind(tmp_path, monkeypatch):
    """The call site: preview_amendment must use scratch_dir."""
    from mu_spec import service
    seen = []
    real = storage.scratch_dir

    def spy():
        cm = real()
        seen.append(cm)
        return cm
    monkeypatch.setattr(service, "scratch_dir", spy)
    store = ProjectStore(tmp_path)
    store.create_project("p")
    service.preview_amendment(store, None, "p", {"entries": []}, None, lambda: 0.0)
    assert seen
