"""`mu-spec` entry point. The gateway launches this via the unit's
`start_cmd`; host and port come from the environment the gateway injects,
with defaults for running it by hand.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import threading
import time
from pathlib import Path

from mu_spec.server import serve
from mu_spec.storage import ProjectStore

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9006

# The one directory this unit keeps private state under. The gateway
# injects HOLONIC_STATE_DIR and creates it before this process starts --
# see holonic-node/docs/UNIT_STANDARDS.md, "Private storage". The
# fallback is what lets mu-spec run standalone, with no gateway.
STATE_DIR_ENV = "HOLONIC_STATE_DIR"
DEFAULT_STATE_DIR = "state"
PROJECTS_SUBDIR = "projects"


def state_dir() -> Path:
    return Path(os.environ.get(STATE_DIR_ENV, DEFAULT_STATE_DIR))


def default_root() -> Path:
    """Resolved at call time, not import time, so the environment the
    gateway injects is honoured however this module gets loaded. The
    graph is this unit's whole reason to exist and is append-only and
    identifier-stable -- writing it to the wrong directory is not a
    recoverable mistake, so the resolution order is pinned by tests."""
    return state_dir() / PROJECTS_SUBDIR


M_ARENA_MAX = -8  # glibc's mallopt parameter
ARENAS = 2
TRIM_SECONDS = 60.0


def _every(fn, seconds: float = TRIM_SECONDS) -> None:
    def loop():
        while True:
            time.sleep(seconds)
            fn()
    threading.Thread(target=loop, daemon=True).start()


def limit_malloc(load=lambda: ctypes.CDLL("libc.so.6"), every=_every):
    """PU 9e8bf822: one thread per request let glibc open up to 8 arenas per
    core, each keeping what Python freed; the node process grew ~100 MB/h to
    1.6 GB with ~300 MB live. Two arenas plus a periodic trim held a replay
    flat (188->281 MB uncapped vs 141->149 MB, 11 min). Must run before the
    server starts its threads. No glibc (Windows, musl) is a no-op."""
    try:
        libc = load()
        libc.mallopt(M_ARENA_MAX, ARENAS)
        trim = lambda: libc.malloc_trim(0)  # noqa: E731
    except (OSError, AttributeError):
        return None
    every(trim)
    return trim


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mu-spec")
    parser.add_argument("--host", default=os.environ.get("MU_SPEC_HOST", DEFAULT_HOST))
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("MU_SPEC_PORT", DEFAULT_PORT))
    )
    parser.add_argument(
        "--prompts-dir",
        default=os.environ.get("MU_SPEC_PROMPTS_DIR", "prompts"),
        help="directory backing GET /prompts/<tier>",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="this unit's private storage -- where projects live "
        f"(default: <{STATE_DIR_ENV}>/{PROJECTS_SUBDIR}; MU_SPEC_ROOT "
        "still overrides it)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    # MU_SPEC_ROOT predates the standard and still wins, so an existing
    # deployment pinning it keeps working untouched.
    root = Path(args.root or os.environ.get("MU_SPEC_ROOT") or default_root())

    print(f"mu-spec serving on http://{args.host}:{args.port} (root: {root})")
    store = ProjectStore(root)
    root.mkdir(parents=True, exist_ok=True)
    limit_malloc()
    try:
        serve(args.host, args.port, store, Path(args.prompts_dir))
    except OSError as exc:
        # Exit rather than share: a second server on a taken port leaves it
        # unclear which store answers.
        print(f"mu-spec cannot bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
