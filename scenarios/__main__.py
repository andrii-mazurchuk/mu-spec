"""python -m scenarios run <id>... | run --tier 0 | run --all [--github real] [--repeat N]
                    index | compare <id> <base-sha> <cand-sha> | fixture add <store_root>

Exit code 1 when any run is not `pass`, so a scenario can gate CI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scenarios import fixtures, runner


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scenarios")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("ids", nargs="*")
    r.add_argument("--tier", type=int)
    r.add_argument("--all", action="store_true")
    r.add_argument("--github", choices=("fake", "real"), default="fake")
    r.add_argument("--repeat", type=int, default=1)
    sub.add_parser("index")
    c = sub.add_parser("compare")
    c.add_argument("id"), c.add_argument("base"), c.add_argument("cand")
    f = sub.add_parser("fixture")
    f.add_argument("action", choices=("add",))
    f.add_argument("store_root", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "index":
        (runner.HERE / "index.md").write_text(runner.index(), encoding="utf-8")
        print(runner.HERE / "index.md")
        return 0
    if args.cmd == "compare":
        print(json.dumps(runner.compare(args.id, args.base, args.cand), indent=1))
        return 0
    if args.cmd == "fixture":
        print(fixtures.add(args.store_root))
        return 0
    if not (args.ids or args.tier is not None or args.all):
        ap.error("name scenario ids, --tier N or --all")
    chosen = runner.pick(args.ids or None, args.tier)
    if not chosen:
        print("no scenario matches", file=sys.stderr)
        return 1
    bad = 0
    for spec in chosen:
        for _ in range(args.repeat):
            rec = runner.run_one(spec, github=args.github)
            failed = [a["name"] for a in rec.get("assertions", []) if not a["ok"]]
            print(f"{rec['verdict']:12} {spec['id']} v{spec['version']} "
                  f"{rec['metrics'].get('wall_s', '?')}s writes={rec['metrics'].get('writes')}"
                  + (f"  failed: {failed}" if failed else "") + (f"  {rec['reason']}" if rec.get("reason") else ""))
            bad += rec["verdict"] != "pass"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
