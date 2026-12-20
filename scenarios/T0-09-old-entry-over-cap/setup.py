"""T0-09: an entry written before today's rules (dark S-77: title 184, body
5001, rules=1) loads and serves unchanged, but superseding it verbatim is
refused on the caps; a compliant restatement (caps met, MS-21 sections) is
admitted. The compat rule: new rules bind new amendments only."""

from mu_spec.identifiers import parse

OLD = "S-77"


def run(ctx):
    graph = ctx.store.load_graph(ctx.project)
    old = graph.get(parse(OLD))
    ctx.fact("old_served", ctx.attempt("GET", ctx.p(f"/entries/{OLD}"))[0] == 200)
    iss = ctx.call("POST", ctx.p("/issues"), {"target": OLD, "kind": "additive",
                                              "claim": "scenario: restate an old entry"})
    base = {"layer": "S", "derives_from": [str(i) for i in old.derives_from],
            "depends_on": [str(i) for i in old.depends_on], "supersedes": OLD}
    status, out = ctx.attempt("POST", ctx.p("/amendments"), {
        "in_response_to": iss["id"],
        "entries": [{**base, "title": old.title, "body": old.body + " One more sentence."}]})
    text = str(out)
    ctx.fact("verbatim_status", status)
    ctx.fact("verbatim_names_caps", "title" in text and "hard cap" in text)
    body = "Imports:\n\n" + old.body[:4700].rstrip() + "\n\nInterface: none"
    status, out = ctx.attempt("POST", ctx.p("/amendments"), {
        "in_response_to": iss["id"], "closes_issue": True,
        "entries": [{**base, "title": old.title[:150].rstrip(), "body": body}]})
    ctx.fact("compliant_status", status)
    ctx.fact("compliant_admitted", bool(out.get("admitted")))
