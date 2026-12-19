# mu-spec — analytics

How to analyse what agents do with mu-spec's tools. The live counters are in
`/stats` (`tool_calls`: calls, reply bytes and p90 latency per tool since the
last restart). History lives in the log unit — the peer with the `log_write`
capability — and deep analysis happens there, not here.

## What is logged

One entry per call to a tool in mu-spec's `/tools` manifest (dashboard
routes, `/stats` and `/health` are not logged):

- envelope: `source_unit` = `mu-spec`, `entry_type` = `system_message`
- payload: `kind` = `tool_call`, `tool`, `project`, `caller` (whatever the
  caller sent as `caller`/`actor`; null when nothing), `outcome` (`ok` /
  `error`), `status` (HTTP), `latency_ms`, `reply_bytes`, and `params`: each
  parameter's **size**, never its value. Entry bodies never leave mu-spec.

Entries leave through a bounded queue off the request path. A dropped entry
(queue full, log unit down) is counted in `/stats` as `log_dropped`, so a gap
in history is visible, never silent.

## Useful queries (log unit `GET /aggregate`)

Always filter `source_unit=mu-spec&entry_type=system_message&where=kind=tool_call`.

- Which tools cost the most context: `group_by=tool&metrics=count,sum:reply_bytes,avg:reply_bytes`
- Who reads what: `group_by=caller,tool&metrics=count,sum:reply_bytes`
- Slow tools: `group_by=tool&metrics=avg:latency_ms,max:latency_ms`
- Refusals: add `;outcome=error` to `where`, `group_by=tool,status`
- Per project over time: `group_by=project&bucket=day&metrics=count,sum:reply_bytes`

`reply_bytes` is the cost that matters: every byte of a reply enters an
agent's context. A tool whose `sum:reply_bytes` dominates is the first place
to look for a narrower call (for example `get_context` selectors, or
`check_gates kinds=`).

## Reading it honestly

- `caller` is self-reported and never checked; treat it as a label.
- Counts restart with the process; the log does not. Compare windows in the
  log, not across restarts in `/stats`.
- A tool with many `error` outcomes is usually an agent sending the wrong
  shape, not a defect here: look at `status` (400 = refused input) first.
