"""T0-10: the porchlight-v2 A-111 chain, replayed through the new tools on a copy
(implementation-plan §5 pre-run check; tool-surface-scenarios §2.2).

The original: A-111 → A-116 stranded S-158 → S-190 and T-228..230; 7 runs, $5.31.
The corpus can't be rewound, so the same SHAPE is replayed on today's graph: A-116
is superseded with A-111's old text, which strands today's S-190 and its tests the
way the original change did. Every reply an agent would read is measured against
the plan's estimate."""

A, S = "A-116", "S-190"


def run(ctx):
    sizes = {}
    old = ctx.call("GET", ctx.p("/entries/A-111?history=true"))
    cur = ctx.call("GET", ctx.p(f"/entries/{A}"))
    iss = ctx.call("POST", ctx.p("/issues"), {"target": A, "kind": "semantic",
                                              "claim": "replay: the load schedule reverts"})

    # 1. the repairing agent's one read
    ctx.call("GET", ctx.p(f"/context?ids={A}&relations=parents,children,importers,tests,open_issues"))
    sizes["1_gc_target"] = ctx.last_chars

    # 2. dry run: the preview names what would strand. The old entries exceed
    # today's caps (A-116's title is 454 chars, A-111's body 6029), so the
    # restatement is trimmed, as the cards tell a repair agent to.
    ctx.fact("old_title_chars", len(cur["title"]))
    ctx.fact("old_body_chars", len(old["body"]))
    entry = {"layer": "A", "title": cur["title"][:150].rstrip(), "derives_from": cur["derives_from"],
             "body": old["body"][:4900].rstrip(), "supersedes": A}
    dry = ctx.call("POST", ctx.p("/amendments"),
                   {"in_response_to": iss["id"], "entries": [entry], "dry_run": True})
    sizes["2_dry_run"] = ctx.last_chars
    ctx.fact("dry_admitted", bool(dry.get("admitted")))
    ctx.fact("dry_has_draft", bool(dry.get("draft")))
    strand = [w["id"] for w in dry.get("would_strand", [])]
    ctx.fact("dry_names_s", S in strand)
    ctx.fact("would_strand", strand)

    # 3. commit by draft id, closing the issue
    done = ctx.call("POST", ctx.p("/amendments"), {"draft": dry["draft"], "closes_issue": True})
    sizes["3_commit"] = ctx.last_chars
    ctx.fact("created_a", done.get("created"))

    # 4. what is stranded now, from the gate
    gates = ctx.call("GET", ctx.p("/gates?summary=true&kinds=stranded"))
    sizes["4_gates_summary"] = ctx.last_chars
    stranded = [f for f in gates.get("findings", []) if f.get("kind") == "stranded"]
    ctx.fact("s_stranded", any(f.get("id") == S for f in stranded))

    # 5. the S agent's one read: its body, the new parent, and what changed
    gc = ctx.call("GET", ctx.p(f"/context?ids={S}"))
    sizes["5_gc_stranded"] = ctx.last_chars
    ctx.fact("upstream_diff", "upstream_changed" in str(gc))

    # 6. what the preview named still holds: reaffirm it, upper layer first
    # (A-119 depends on A-116 and gates S-190's `ready`), so the tests carry
    # over instead of stranding. One call per layer: reaffirm is one layer.
    made = []
    for layer in "ABST":
        ids = [i for i in strand if i.startswith(layer + "-")]
        if ids:
            made += ctx.call("POST", ctx.p("/reaffirm"), {"entries": ids})["created"]
            sizes[f"6_reaffirm_{layer}"] = ctx.last_chars
    ctx.fact("reaffirmed", made)

    final = ctx.call("GET", ctx.p("/gates?summary=true&kinds=stranded"))
    ctx.fact("stranded_after", len([f for f in final.get("findings", []) if f.get("kind") == "stranded"]))
    ctx.fact("sound_after", final.get("sound"))
    ctx.fact("blocking_after", sorted({(f["kind"], f.get("id"), f["detail"][:160])
                                       for f in final.get("findings", [])}))
    ctx.fact("sizes", sizes)
    ctx.fact("max_reply", max(sizes.values()))
    ctx.fact("total_reply", sum(sizes.values()))
