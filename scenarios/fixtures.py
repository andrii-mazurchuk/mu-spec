"""Starting stores for scenarios.

- `synthetic`: a small project built through the API (no model, no network), the
  CI fixture. Every unit ships; S-03 and S-04 share a file (overlap); S-05's
  tests span two files and sit just under SPLIT_BUDGET so one move splits them.
- a cached store: any store root registered with `fixture add`, kept outside
  git under the fixture cache and named by the sha256 of its bytes. A dark copy
  pulled from the node is the realistic variant.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from mu_spec.server import handle
from mu_spec.storage import ProjectStore

PROJECT = "lab"
PICKUP = "lab:admitted"
CACHE = Path(os.environ.get("MU_SPEC_FIXTURES", Path.home() / ".cache" / "mu-spec-scenarios"))

# Six report tests at ~1.9k: S-05-T starts near 11.4k, under SPLIT_BUDGET (12k);
# growing two of them by ~500 each (T hard cap 2.5k) pushes it past.
_LINE = "- the case holds under load exactly as stated above.\n"


def _call(store, method, path, body=None):
    status, _, raw = handle(method, path, store, store.root(), body, now_fn=lambda: 1.0)
    out = json.loads(raw)
    if status >= 300:
        raise RuntimeError(f"fixture: {method} {path} -> {status}: {out}")
    return out


def synthetic(root: Path) -> None:
    store = ProjectStore(root)
    mid = _call(store, "POST", "/inbox", {"type": "initiate", "title": "a lab", "project": PROJECT})["message_id"]
    _call(store, "POST", "/projects", {"project": PROJECT, "in_response_to": mid})
    manifest = store.load_manifest(PROJECT)
    from mu_spec.storage import Slice
    manifest.slices.setdefault("core", Slice(name="core"))
    store.save_manifest(PROJECT, manifest)

    def amend(entry, slice_=True):
        body = {"in_response_to": mid, "entries": [entry]}
        if slice_:
            body["slice"] = "core"
        return _call(store, "POST", f"/projects/{PROJECT}/amendments", body)["created"][0]

    amend({"layer": "I", "title": "Records are kept and reported"}, slice_=False)
    amend({"layer": "B", "title": "A user stores and reads records", "body": "Promise.", "derives_from": ["I-01"]})
    amend({"layer": "A", "title": "One store module, readers on top", "body": "Decision.", "derives_from": ["B-01"]})
    specs = [("store", [], "pkg/store.py"), ("reader", ["S-01"], "pkg/reader.py"),
             ("writer", ["S-01"], "pkg/shared.py"), ("audit", [], "pkg/shared.py"),
             ("report", ["S-02"], "pkg/report.py")]
    for name, deps, _ in specs:
        body = ("Imports:\n\n" if deps else "") + f"The {name} contract.\n\n```py\ndef {name}(): ...\n```"
        amend({"layer": "S", "title": f"The {name}", "body": body, "derives_from": ["A-01"],
               "depends_on": deps})
    modules: dict[str, list[str]] = {}
    for n, (_, _, path) in enumerate(specs, start=1):
        modules.setdefault(path, []).append(f"S-{n:02d}")
    for n, (name, _, _) in enumerate(specs, start=1):
        files = ([f"tests/test_{name}_a.py"] * 3 + [f"tests/test_{name}_b.py"] * 3
                 if name == "report" else [f"tests/test_{name}.py"] * 2)
        for k, path in enumerate(files):
            text = f"Arrange the {name}, case {k}. Assert it holds." + (
                "\n\n" + _LINE * 35 if name == "report" else "")
            t = amend({"layer": "T", "title": f"{name} case {k}", "purpose": f"{name} case {k}",
                       "body": text, "derives_from": [f"S-{n:02d}"]}, slice_=False)
            modules.setdefault(path, []).append(t)
    for path, ids in modules.items():
        _call(store, "POST", f"/projects/{PROJECT}/modules", {"path": path, "implements": ids})
    _call(store, "POST", f"/projects/{PROJECT}/labels", {"labels": ["team:lab"], "pickup": [PICKUP]})
    _call(store, "POST", f"/projects/{PROJECT}/repo", {"repo": "lab/fake"})
    _call(store, "POST", f"/projects/{PROJECT}/units/cut", {"note": "fixture"})


def digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def add(store_root: Path) -> str:
    """Register a store root in the cache; returns its sha256."""
    sha = digest(store_root)
    target = CACHE / sha
    if not target.exists():
        shutil.copytree(store_root, target)
    return sha


_BUILT: dict[str, Path] = {}


def materialise(spec: dict, into: Path) -> str:
    """Copy the scenario's fixture into `into` (a fresh store root); returns
    the project name the scenario works on."""
    if spec.get("builder", "synthetic") == "synthetic" and "sha256" not in spec:
        if "synthetic" not in _BUILT:  # built once per process, copied per run
            src = Path(tempfile.mkdtemp(prefix="mu-spec-synthetic-")) / "store"
            synthetic(src)
            _BUILT["synthetic"] = src
        shutil.copytree(_BUILT["synthetic"], into)
        return PROJECT
    src = CACHE / spec["sha256"]
    if not src.exists():
        raise FileNotFoundError(f"fixture {spec['sha256'][:12]} is not in {CACHE}; "
                                "register it with `python -m scenarios fixture add <store_root>`")
    shutil.copytree(src, into)
    return spec["project"]
