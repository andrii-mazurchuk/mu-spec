"""B0: $0 baseline mined from the local spec driver's records (cost, tokens, busy vs idle time).

    python -m scenarios.baseline <project>... [--root DIR]   (default root: C:/agents/teams/spec/state)
"""
import json, sys, glob, collections, datetime as dt

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else "C:/agents/teams/spec/state"
P = lambda s: dt.datetime.fromisoformat(s).timestamp()


def runs(proj):
    out = []
    for f in glob.glob(f"{ROOT}/{proj}/runs/*.json"):
        d = json.load(open(f, encoding="utf-8"))
        c = d.get("claude")
        if not isinstance(c, dict):
            continue
        s = dt.datetime.strptime(d["run_id"][:15], "%Y%m%dT%H%M%S").replace(tzinfo=dt.timezone.utc).timestamp()
        tok = collections.Counter()
        for m, u in (c.get("model_usage") or {}).items():
            for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"):
                tok[k] += u.get(k) or 0
        out.append(dict(start=s, end=s + (c.get("duration_ms") or 0) / 1000, unit=d.get("unit") or "?",
                        role=d.get("role"), round=d.get("round") or 0, cost=c.get("total_cost_usd") or 0,
                        turns=c.get("num_turns") or 0, tok=tok, pack=d.get("pack_chars") or 0))
    return sorted(out, key=lambda r: r["start"])


def events(proj):
    ev = []
    for line in open(f"{ROOT}/{proj}/ledger/events.jsonl", encoding="utf-8").read().split("\n"):
        if line.strip():
            e = json.loads(line)
            e["t"] = P(e["ts"])
            ev.append(e)
    return ev


for proj in [a for a in sys.argv[1:] if a != "--root" and a != ROOT]:
    R, E = runs(proj), events(proj)
    tot = sum(r["cost"] for r in R)
    print(f"\n######## {proj}: {len(R)} sessions, ${tot:.0f}")

    # --- where the money goes
    def table(title, key):
        agg = collections.defaultdict(lambda: [0, 0.0, 0.0, 0])
        for r in R:
            a = agg[key(r)]; a[0] += 1; a[1] += r["cost"]; a[2] += r["end"] - r["start"]; a[3] += r["turns"]
        print(f"-- {title}")
        for k, (n, c, s, t) in sorted(agg.items(), key=lambda kv: -kv[1][1]):
            print(f"   {str(k):<22} n={n:>3} ${c:>6.1f} {c/tot:>4.0%}  avg ${c/n:.2f} {s/n/60:.1f}min {t/n:.0f}turns")
    table("by role", lambda r: r["role"])
    table("by layer", lambda r: r["unit"].split("/")[-1] if "/" in r["unit"] else r["unit"])
    table("by round (0 = first pass)", lambda r: min(r["round"], 4))
    rounds = collections.defaultdict(int)
    for r in R:
        rounds[r["unit"]] = max(rounds[r["unit"]], r["round"])
    print("-- units by max repair round:", sorted(collections.Counter(rounds.values()).items()))

    # --- tokens
    T = sum((r["tok"] for r in R), collections.Counter())
    allin = sum(T.values())
    print("-- tokens: " + ", ".join(f"{k} {v/1e6:.1f}M ({v/allin:.0%})" for k, v in T.items()))
    print(f"   pack_chars avg {sum(r['pack'] for r in R)/len(R):.0f}")

    # --- where the time goes: busy vs idle, idle attributed to the last event before the gap
    wall = R[-1]["end"] - R[0]["start"]
    busy, cs, ce, gaps = 0, R[0]["start"], R[0]["end"], []
    for r in R[1:]:
        if r["start"] > ce:
            busy += ce - cs; gaps.append((ce, r["start"])); cs, ce = r["start"], r["end"]
        else:
            ce = max(ce, r["end"])
    busy += ce - cs
    sess = sum(r["end"] - r["start"] for r in R)
    print(f"-- time: wall {wall/3600:.1f}h, busy {busy/3600:.1f}h, idle {(wall-busy)/3600:.1f}h, "
          f"session-hours {sess/3600:.1f} (avg parallel while busy {sess/busy:.2f})")
    why = collections.defaultdict(float)
    notable = {"usage_limit", "escalated", "waiting_on_andrey", "stalled", "restarting", "no_progress", "ruling", "answered"}
    for a, b in gaps:
        g = b - a
        if g < 600:
            why["short gaps (<10 min, driver overhead)"] += g
            continue
        inside = [e["event"] for e in E if a - 120 <= e["t"] <= b and e["event"] in notable]
        why[",".join(sorted(set(inside))) or "no driver event (driver not running?)"] += g
        print(f"   gap {dt.datetime.utcfromtimestamp(a):%m-%d %H:%M} +{g/60:.0f}min: {sorted(set(inside)) or '-'}")
    print("-- idle by cause:")
    for k, v in sorted(why.items(), key=lambda kv: -kv[1]):
        print(f"   {v/3600:5.1f}h  {k}")
    c = collections.Counter(e["event"] for e in E)
    print(f"-- human touchpoints: escalated {c['escalated']}, questions {c['questions']}, rulings {c['ruling']}, "
          f"waiting_on_andrey {c['waiting_on_andrey']}, usage_limit {c['usage_limit']}, restarts {c['restarting']}")
