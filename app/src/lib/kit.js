// COPY of projects/topic-pages/prototype/sim-test/kit/kit.js (sha256 d9328a59c045), verbatim, so the app builds alone.
// Never edit it here: change the prototype kit, run it through prototype/sim-test/run.ts, then re-copy.
// Topic-page kit v1.3. An agent writes ONE JSON spec (KIT.md); this file draws it as a static or dynamic diagram
// ("mode": "diagram"), a sequence diagram ("mode": "sequence") or runs it as a live simulation ("mode": "sim"), checks it,
// and shows "simulation unavailable" with the reason instead of anything it cannot confirm. No eval: expressions go through the small parser below. Runs in the locked 1000x440 frame.
// DOM contract (BRIEF.md): button[data-scenario][data-expect], [data-readout], html[data-result] = pass | fail.
(function () {
  "use strict"
  // The page passes its theme as <html data-theme>; the palettes are the node's own (light / dark), so a frame matches its page.
  // The page's own palette, when it sends one (<script type="application/json" id="theme">): the node's selected theme wins
  // over the built-in light/dark palettes below. Only plain colour values are taken (they go into the frame's CSS).
  const THEME = (() => { try { const t = JSON.parse((document.getElementById("theme") || {}).textContent || "{}"); return t && typeof t === "object" ? t : {} } catch (e) { return {} } })()
  const COLOR = /^(#[0-9a-fA-F]{3,8}|(rgb|rgba|hsl|hsla|oklch|oklab|lab|lch|color)\([0-9a-zA-Z.,%\s/+-]*\))$/
  const themed = o => { for (const k of Object.keys(o)) { const v = THEME[k]; if (typeof v === "string" && COLOR.test(v.trim())) o[k] = v.trim() } return o }
  const LIGHT = THEME.scheme === "light" || (THEME.scheme !== "dark" && document.documentElement.dataset.theme === "light")
  const PAL = themed(LIGHT ? { teal: "#0e6e77", ok: "#2e7a57", warn: "#a9741b", down: "#b23a3a", muted: "#67707f", "slice-1": "#2f6f6b", "slice-2": "#7a5cc4", "slice-3": "#9a6b12", "slice-4": "#2e7d4f", "slice-5": "#a13a2c", "slice-6": "#3a6ea5", "slice-7": "#9c4f7c", "slice-8": "#6b7a2f", "slice-9": "#a5622c", "slice-10": "#4a4f8c" } : { teal: "#4cc2ce", ok: "#4fb185", warn: "#d9a046", down: "#e06a6a", muted: "#7d8899", "slice-1": "#86aba9", "slice-2": "#b2a0dd", "slice-3": "#c4a976", "slice-4": "#86b499", "slice-5": "#c88d85", "slice-6": "#8dabcb", "slice-7": "#c699b3", "slice-8": "#a9b286", "slice-9": "#cba485", "slice-10": "#9699bc" })
  const C = themed(LIGHT ? { bg: "#e4e7ec", card: "#fafbfc", card2: "#eff1f5", track: "#e8ebf0", fg: "#10141c", soft: "#3d4654", dim: "#5a6271", rule: "#c7cdd8", line: "#7f8897" } : { bg: "#0c1016", card: "#141a22", card2: "#1a212b", track: "#1f2732", fg: "#e8ecf2", soft: "#b6c0ce", dim: "#7d8899", rule: "#262e3a", line: "#647289" })
  const FONT = `"Archivo", system-ui, "Segoe UI", Arial, sans-serif`
  const html = document.documentElement, NS = "http://www.w3.org/2000/svg"
  const css = `:root{${Object.entries({ ...C, ...PAL }).map(([k, v]) => `--${k}:${v}`).join(";")};--shadow:${LIGHT ? "#10141c22" : "#000a"};--pressed:color-mix(in srgb,var(--teal) 14%,var(--card));color-scheme:${LIGHT ? "light" : "dark"}}
  *{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--bg);color:var(--fg);font:13px/1.35 ${FONT};overflow:hidden}
  .kit{display:grid;gap:12px;height:440px;padding:10px}.kit.diagram{grid-template-columns:756px minmax(0,1fr)}.kit.diagram.static{grid-template-columns:1fr}.kit.sim{grid-template-columns:184px 420px minmax(0,1fr)}
  .ctl{display:flex;flex-direction:column;gap:6px;min-height:0;overflow:auto}.tag{font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:var(--teal);white-space:nowrap}
  h1{font-size:14px;margin:0 0 2px;font-weight:600;line-height:1.25}h2{font-size:10.5px;margin:0 0 6px;color:var(--dim);text-transform:uppercase;letter-spacing:.08em;font-weight:600}
  button{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--rule);border-radius:6px;cursor:pointer}button:hover{border-color:var(--line)}
  button:focus-visible,input:focus-visible{outline:2px solid var(--teal);outline-offset:1px}
  .scen{display:flex;flex-direction:column;gap:5px}.scen button{text-align:left;padding:5px 8px;width:100%}.scen button[aria-pressed=true]{border-color:var(--teal);background:var(--pressed)}
  .scen small{display:block;color:var(--dim);font-size:11px;line-height:1.3}.row{display:flex;gap:4px}.row button{font-size:12px;padding:3px 0;flex:1}
  .param label{display:flex;justify-content:space-between;gap:6px;font-size:12px;color:var(--soft)}.param output{color:var(--fg);font-variant-numeric:tabular-nums}
  input[type=range]{width:100%;accent-color:var(--teal);margin:2px 0 0;height:16px}
  .stage{min-width:0;display:flex;flex-direction:column;gap:6px}svg{display:block}.stage>svg{background:var(--card);border:1px solid var(--rule);border-radius:8px}
  .strip{display:flex;gap:16px;font-size:12px;color:var(--soft);min-height:22px;align-items:center}.strip b{color:var(--fg);font-variant-numeric:tabular-nums}
  .bar{display:inline-block;width:64px;height:4px;background:var(--track);border-radius:2px;margin-left:6px;vertical-align:middle;overflow:hidden}.bar i{display:block;height:100%;background:var(--teal)}
  .side{display:flex;flex-direction:column;gap:10px;min-height:0}.read{flex:1;min-height:0;overflow:auto;border-left:1px solid var(--rule);padding-left:10px}
  .log p{margin:0 0 5px;color:var(--soft);font-size:12px}.log p.new{color:var(--fg)}.log .out{margin-top:8px;padding:6px 8px;border:1px solid var(--teal);border-radius:6px;color:var(--fg)}
  .log .bad{border-color:var(--down)}.stats{font-size:11.5px;color:var(--soft);display:flex;flex-direction:column;gap:3px}.stats b{color:var(--fg);font-variant-numeric:tabular-nums;font-weight:600}
  .diagram .main{display:flex;flex-direction:column;gap:6px;min-width:0}.diagram .head{display:flex;gap:10px;align-items:baseline;min-width:0;height:22px}
  .diagram h1{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.diagram .scen b{display:block;font-weight:500}.diagram .side{overflow-y:auto}.diagram .read{flex:1 0 90px}
  .sim h1{font-size:13px}.diagram .side{gap:7px}.diagram .read{border-left:0;border-top:1px solid var(--rule);padding:6px 0 0}.diagram .strip{flex-direction:column;align-items:stretch;gap:3px}.diagram .strip:empty{display:none}
  .main{position:relative}.hint{margin-left:auto;font-size:11px;color:var(--dim);white-space:nowrap}.axes{font-size:11px;color:var(--soft);white-space:nowrap;padding-left:10px;border-left:1px solid var(--rule)}
  .tip{position:absolute;width:260px;background:var(--card2);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:12px;line-height:1.4;box-shadow:0 6px 18px var(--shadow);z-index:2;pointer-events:none}
  .tip b{display:block;margin-bottom:3px}.tip p{margin:0;color:var(--soft)}.tip .ent{margin-top:6px;display:flex;flex-wrap:wrap;gap:4px}.tip .ent span{font-size:10.5px;padding:0 6px;border:1px solid var(--line);border-radius:9px}
  .part{cursor:pointer;outline:none}.part:focus-visible .box,.part:hover .box{stroke:var(--teal)}.part:focus-visible>path:first-child{stroke:var(--teal)}
  .stats .k{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px}.chart{background:var(--card);border:1px solid var(--rule);border-radius:8px}`
  document.head.insertAdjacentHTML("beforeend", `<style>${css}</style>`)

  // ---------- helpers
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c])
  const arr = v => Array.isArray(v) ? v : []
  const obj = v => !!v && typeof v === "object" && !Array.isArray(v)
  const str = (v, max) => typeof v === "string" && v.trim() !== "" && v.length <= max
  const isId = v => typeof v === "string" && /^[A-Za-z_]\w{0,23}$/.test(v)
  const num = v => typeof v === "number" && isFinite(v)
  const problems = [], bad = m => problems.push(m)
  // messages to the embedding page (the frame is sandboxed; the page validates every message):
  // {type:"part", id, label, note, entries, href} when a part is opened; {type:"unavailable", why}; {type:"size", height}
  const tell = m => { try { parent.postMessage(m, "*") } catch (e) {} }
  const hueOf = (h, dflt) => h === undefined ? dflt : PAL[h] || (bad(`unknown hue "${h}" (allowed: ${Object.keys(PAL).join(", ")})`), dflt)
  const mctx = document.createElement("canvas").getContext("2d")
  const tw = (s, px, w = 400) => { mctx.font = `${w} ${px}px ${FONT}`; return mctx.measureText(s).width }
  const fit = (s, px, max, w) => { s = String(s); while (px > 10 && tw(s, px, w) > max) px -= 0.5; while (s.length > 1 && tw(s, px, w) > max) s = s.slice(0, -2) + "…"; return { s, px } }
  // wrap to at most `max` lines, shrinking the font (to 10px) before anything is cut; a cut is the last resort
  function wrap(s, px, w, weight = 400, max = 2) {
    for (s = String(s); ; px -= 0.5) {
      const out = []; let line = "", broke = false
      for (const word of s.split(/\s+/)) {
        const t = line ? line + " " + word : word
        if (tw(t, px, weight) <= w) { line = t; continue }
        if (line) out.push(line)
        line = word
        while (tw(line, px, weight) > w && line.length > 1) { broke = true; let k = line.length; while (k > 1 && tw(line.slice(0, k), px, weight) > w) k--; out.push(line.slice(0, k)); line = line.slice(k) }
      }
      if (line) out.push(line)
      if (out.length <= max && (!broke || px <= 10)) return { lines: out, px }  // shrink before splitting a word
      if (px <= 10) { out.length = max; out[max - 1] = fit(out[max - 1] + "…", px, w, weight).s; return { lines: out, px } }
    }
  }
  const svgEl = (tag, at, parent) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); parent && parent.appendChild(e); return e }
  const hit = (a, b, m = 0) => a.x < b.x + b.w + m && b.x < a.x + a.w + m && a.y < b.y + b.h + m && b.y < a.y + a.h + m
  const fmt = v => Math.abs(v) >= 100 || Number.isInteger(v) ? String(Math.round(v)) : v.toFixed(Math.abs(v) >= 10 ? 1 : 2)

  // ---------- expressions: numbers, names, + - * / %, comparisons, and/or/not, if(c,a,b), functions. Compiled to closures.
  const FN = { min: [2, Math.min], max: [2, Math.max], abs: [1, Math.abs], sqrt: [1, Math.sqrt], sin: [1, Math.sin], cos: [1, Math.cos], floor: [1, Math.floor], round: [1, Math.round], hypot: [2, Math.hypot], clamp: [3, (v, a, b) => Math.min(b, Math.max(a, v))] }
  const AGG = { sum: v => v.reduce((a, b) => a + b, 0), avg: v => v.length ? v.reduce((a, b) => a + b, 0) / v.length : 0, maxof: v => Math.max(...v), minof: v => Math.min(...v), count: v => v.filter(Boolean).length }
  let rng = () => 0
  function compile(src, scope) {
    if (num(src)) return () => src
    if (typeof src !== "string" || !src.trim()) throw new Error(`${JSON.stringify(src)} is not an expression`)
    const toks = [], re = /\s*(?:(\d+(?:\.\d+)?(?:e[-+]?\d+)?|\.\d+)|([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)|(<=|>=|==|!=|&&|\|\||[-+*/%(),<>!]))/y
    for (let i = 0; i < src.length && src.slice(i).trim();) {
      re.lastIndex = i; const m = re.exec(src)
      if (!m) throw new Error(`cannot read "${src.slice(i).trim().slice(0, 12)}" in "${src}"`)
      toks.push(m[1] !== undefined ? { n: +m[1] } : m[2] !== undefined ? { id: m[2] } : { op: m[3] }); i = re.lastIndex
    }
    let p = 0, sc = scope
    const is = (...ops) => { const t = toks[p], k = t && (t.op ?? t.id); if (k !== undefined && ops.includes(k)) { p++; return k } return null }
    const need = op => { if (!is(op)) throw new Error(`expected "${op}" in "${src}"`) }
    const B = v => v ? 1 : 0
    const CMP = { "<": (a, b) => a < b, "<=": (a, b) => a <= b, ">": (a, b) => a > b, ">=": (a, b) => a >= b, "==": (a, b) => Math.abs(a - b) < 1e-9, "!=": (a, b) => Math.abs(a - b) >= 1e-9 }
    function or() { let a = and(); while (is("or", "||")) { const l = a, r = and(); a = c => B(l(c) || r(c)) } return a }
    function and() { let a = not(); while (is("and", "&&")) { const l = a, r = not(); a = c => B(l(c) && r(c)) } return a }
    function not() { if (is("not", "!")) { const a = not(); return c => B(!a(c)) } return cmp() }
    function cmp() { const a = add(), op = is("<", "<=", ">", ">=", "==", "!="); if (!op) return a; const b = add(), f = CMP[op]; return c => B(f(a(c), b(c))) }
    function add() { let a = mul(); for (let op; (op = is("+", "-"));) { const l = a, r = mul(); a = op === "+" ? c => l(c) + r(c) : c => l(c) - r(c) } return a }
    function mul() { let a = neg(); for (let op; (op = is("*", "/", "%"));) { const l = a, r = neg(); a = op === "*" ? c => l(c) * r(c) : op === "/" ? c => l(c) / r(c) : c => l(c) % r(c) } return a }
    function neg() { if (is("-")) { const a = neg(); return c => -a(c) } return atom() }
    function atom() {
      const t = toks[p++]
      if (!t) throw new Error(`"${src}" ends too early`)
      if (t.n !== undefined) return () => t.n
      if (t.op === "(") { const a = or(); need(")"); return a }
      if (!t.id) throw new Error(`unexpected "${t.op}" in "${src}"`)
      if (t.id === "true" || t.id === "false") { const v = +(t.id === "true"); return () => v }
      if (!is("(")) { const r = sc.resolve(t.id); if (!r) throw new Error(`unknown name "${t.id}" in "${src}"`); return r }
      if (t.id === "random") { need(")"); return () => rng() }
      if (t.id === "if") { const q = or(); need(","); const a = or(); need(","); const b = or(); need(")"); return c => q(c) ? a(c) : b(c) }
      if (AGG[t.id]) {
        const k = toks[p++]
        if (!k || !k.id || !sc.kinds.has(k.id)) throw new Error(`${t.id}( needs a kind name first, e.g. ${t.id}(follower, err), in "${src}"`)
        need(","); const outer = sc; sc = outer.forKind(k.id); const e = or(); sc = outer; need(")")
        const f = AGG[t.id], list = sc.list
        return c => f(list(k.id).map(self => e({ self, msg: c.msg })))
      }
      const f = FN[t.id]
      if (!f) throw new Error(`unknown function "${t.id}" in "${src}"`)
      const args = [or()]; while (is(",")) args.push(or()); need(")")
      if (args.length !== f[0]) throw new Error(`${t.id}() takes ${f[0]} argument(s) in "${src}"`)
      return f[0] === 1 ? c => f[1](args[0](c)) : f[0] === 2 ? c => f[1](args[0](c), args[1](c)) : c => f[1](args[0](c), args[1](c), args[2](c))
    }
    const e = or()
    if (p < toks.length) throw new Error(`unexpected "${toks[p].op ?? toks[p].id ?? toks[p].n}" in "${src}"`)
    return e
  }

  // ---------- the page skeleton (shared by all modes)
  let spec
  try { spec = JSON.parse(document.getElementById("sim").textContent) } catch (e) { spec = {}; bad("the spec is not valid JSON: " + e.message) }
  const MODE = spec.mode, SIM = MODE === "sim", SEQ = MODE === "sequence", SCENE = MODE === "scene"
  if (!["diagram", "sequence", "sim", "scene"].includes(MODE)) bad(`"mode" must be "diagram", "sequence", "sim" or "scene"`)
  if (!str(spec.title, 90)) bad("title: 1–90 characters")
  const scen = arr(spec.scenarios)
  if (SIM ? scen.length < 2 || scen.length > 5 : scen.length > 5) bad(SIM ? "scenarios: 2–5" : "scenarios: at most 5 (none makes a static diagram)")
  scen.forEach((s, i) => {
    if (!isId(s.id) || scen.findIndex(o => o.id === s.id) !== i) bad(`scenario ${i + 1}: id must be a unique short name`)
    if (!str(s.label, 40) || !str(s.entry, 24) || !str(s.expect, 120)) bad(`scenario ${s.id}: label ≤ 40, entry ≤ 24, expect ≤ 120 characters`)
  })
  if (SEQ && scen.length) bad("a sequence never moves (time diagrams are static): drop its scenarios, or draw a dynamic diagram")
  const STATIC = !SIM && !scen.length
  const root = document.createElement("div")
  root.className = "kit " + (SIM ? "sim" : "diagram" + (STATIC ? " static" : ""))
  const head = `<div class="head"><span class="tag">${SIM ? "Simulation" : SEQ ? "Sequence" : SCENE ? "Scene" : STATIC ? "Diagram" : "Dynamic diagram"}</span><h1 title="${esc(spec.title)}">${esc(spec.title)}</h1>${SIM ? "" : `<span class="hint" hidden>hover or click a part for its note</span><span class="axes"></span>`}</div>`
  const btns = `<div class="scen">${scen.map(s => `<button type="button" data-scenario="${esc(s.id)}" data-expect="${esc(s.expect)}" aria-pressed="false" title="${esc(s.label + " (" + s.entry + "): " + s.expect)}"><b>${esc(s.label)}</b><small>${esc(s.entry)} · expect: ${esc(s.expect)}</small></button>`).join("")}</div>`
  const ctlRow = `<div class="row"><button type="button" data-replay>replay</button><button type="button" data-reset>reset</button>${SIM ? `<button type="button" data-pause>pause</button>` : ""}<button type="button" data-speed>1×</button></div>`
  const readout = `<div class="read" data-readout aria-live="polite"><h2>What just happened</h2><div class="log"></div></div>`
  root.innerHTML = SIM
    ? `<div class="ctl">${head}${btns}<div class="params"></div>${ctlRow}</div><div class="stage"><svg role="img" aria-label="${esc(spec.title)}"></svg><div class="stats"></div></div>
       <div class="side"><svg class="chart" width="352" height="176" role="img" aria-label="live chart"></svg>${readout}</div><div class="strip" hidden></div>`
    : `<div class="main stage">${head}<svg role="group" aria-label="${esc(spec.title)}"></svg><div class="tip" role="note" hidden></div><div class="stats" hidden></div></div><div class="side"${STATIC ? " hidden" : ""}>${btns}${ctlRow}<div class="strip"></div>${readout}</div>`
  document.body.appendChild(root)
  const stage = root.querySelector(".stage>svg"), logEl = root.querySelector(".log"), strip = root.querySelector(".strip"), stats = root.querySelector(".stats")
  let speed = 1, run = 0, current = null, fatal = null, dead = false
  const press = id => root.querySelectorAll("[data-scenario]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.scenario === id)))
  function say(t, cls) {
    logEl.querySelectorAll(".new").forEach(p => p.classList.remove("new"))
    const p = document.createElement("p"); p.textContent = t; p.className = cls || "new"; logEl.appendChild(p)
    while (logEl.children.length > 16) logEl.firstChild.remove()
    logEl.parentElement.scrollTop = 1e9
  }
  function unavailable(why) {
    dead = true; run++
    stage.replaceChildren(); stats.replaceChildren(); strip.hidden = true
    const chart = root.querySelector(".chart"), tip = root.querySelector(".tip"), axes = root.querySelector(".axes"); chart && chart.replaceChildren(); tip && (tip.hidden = true); axes && (axes.textContent = "")
    if (!SIM) { setSize(stage, STATIC ? 980 : 756, 392); root.style.height = ""; tell({ type: "size", height: 440 }) }
    const w = +stage.getAttribute("width") || 420, h = +stage.getAttribute("height") || 300
    if (!stage.getAttribute("width")) setSize(stage, w, h)
    const what = SIM ? "simulation" : SEQ ? "sequence" : SCENE ? "scene" : "diagram", spec0 = "the spec does not hold together: "
    const shown = String(why).startsWith(spec0) ? `This ${what}'s description has a problem, so it is not shown: ${String(why).slice(spec0.length)}` : `This ${what} was stopped because ${why}.`
    svgEl("text", { x: w / 2, y: h / 2 - 20, "text-anchor": "middle", fill: PAL.down, "font-size": 15, "font-weight": 600 }, stage).textContent = `${what} unavailable`
    const r = wrap(shown, 12, Math.min(w - 40, 640), 400, 4)
    r.lines.forEach((l, i) => { svgEl("text", { x: w / 2, y: h / 2 + 2 + i * 16, "text-anchor": "middle", fill: C.dim, "font-size": r.px }, stage).textContent = l })
    logEl.innerHTML = ""; say(`${what} unavailable. ${shown}`, "out bad")
    tell({ type: "unavailable", why: String(why) })
    if (current) say(`${current.entry} says: ${current.expect}`)
    html.dataset.result = "fail"
  }
  const setSize = (el, w, h) => { el.setAttribute("width", w); el.setAttribute("height", h); el.setAttribute("viewBox", `0 0 ${w} ${h}`) }
  root.querySelectorAll("[data-scenario]").forEach(b => b.onclick = () => play(scen.find(s => s.id === b.dataset.scenario)))
  root.querySelector("[data-speed]").onclick = e => { speed = speed === 1 ? 2 : speed === 2 ? 0.5 : 1; e.target.textContent = `${speed}×` }
  const engine = SIM ? simulation() : SCENE ? scene() : graph()
  const play = s => { current = s; press(s.id); if (fatal) return unavailable(fatal); engine.play(s) }
  root.querySelector("[data-replay]").onclick = () => current ? play(current) : engine.reset()
  root.querySelector("[data-reset]").onclick = () => { current = null; press(""); fatal ? unavailable(fatal) : engine.reset() }
  if (problems.length) fatal = "the spec does not hold together: " + problems.slice(0, 3).join("; ") + (problems.length > 3 ? ` (+${problems.length - 3} more)` : "")
  fatal ? unavailable(fatal) : engine.reset()

  // =====================================================================================================================
  // Modes "diagram" and "sequence": parts (nodes / actors) with notes, persistent labelled connections (edges / messages),
  // groups, wrapped text, optional fields and counters, and optional scenarios of timed steps checked by asserts.
  function graph() {
    const W = STATIC ? 980 : 756, H = 392  // a static diagram is then cropped (and zoomed if narrow) to its content: fitView
    setSize(stage, W, H)
    const NODE = SEQ ? "actor" : "node", EDGE = SEQ ? "message" : "edge"
    const nodes = arr(SEQ ? spec.actors : spec.nodes), edges = arr(SEQ ? spec.messages : spec.edges), groups = arr(spec.groups), counters = arr(spec.counters)
    const states = obj(spec.states) ? spec.states : {}
    const st = k => typeof states[k] === "string" ? { text: states[k], tone: "muted" } : states[k]
    for (const [k, v] of Object.entries(states)) if (!(str(v, 28) || (obj(v) && str(v.text, 28) && (v.tone === undefined || PAL[v.tone])))) bad(`state ${k}: text ≤ 28 characters, tone from the palette`)
    const ids = new Set(), uniq = (id, what) => { if (!isId(id) || ids.has(id)) bad(`${what} id "${id}" must be a unique short name`); ids.add(id) }
    const explain = (o, what) => { if (o.note !== undefined && !str(o.note, 200)) bad(`${what}: note ≤ 200 characters`); if (o.entries !== undefined && (!Array.isArray(o.entries) || o.entries.length > 8 || !o.entries.every(x => str(x, 24)))) bad(`${what}: entries = up to 8 ids`) }
    if (nodes.length < 2 || nodes.length > (SEQ ? 8 : 14)) bad(`${NODE}s: 2–${SEQ ? 8 : 14}`)
    const byId = {}
    nodes.forEach(n => {
      uniq(n.id, NODE); byId[n.id] = n; explain(n, `${NODE} ${n.id}`)
      if (!str(n.label, 22)) bad(`${NODE} ${n.id}: label ≤ 22 characters`)
      if (n.group !== undefined && (SEQ || !groups.some(g => g.id === n.group))) bad(`${NODE} ${n.id}: unknown group ${n.group}`)
      if (n.state !== undefined && !st(n.state)) bad(`${NODE} ${n.id}: unknown state ${n.state}`)
      if (n.href !== undefined && !(typeof n.href === "string" && /^#\/topic\?page=[a-z0-9-]+$/.test(n.href))) bad(`${NODE} ${n.id}: href must look like #/topic?page=<id>`)
      if (n.fields !== undefined && (!obj(n.fields) || Object.keys(n.fields).length > 3 || Object.entries(n.fields).some(([k, v]) => !str(k, 14) || !(num(v) || str(v, 24))))) bad(`${NODE} ${n.id}: fields = up to 3 {name ≤ 14: value ≤ 24}`)
      for (const k of ["start", "terminal"]) if (n[k] !== undefined && (SEQ || typeof n[k] !== "boolean")) bad(`${NODE} ${n.id}: ${k} must be true or false (diagram mode only)`)
    })
    if (edges.length > (SEQ ? 24 : 22) || (SEQ && !edges.length)) bad(`${EDGE}s: ${SEQ ? "1–24" : "at most 22"}`)
    edges.forEach(e => {
      uniq(e.id, EDGE); explain(e, `${EDGE} ${e.id}`)
      if (!byId[e.from] || !byId[e.to] || (!SEQ && e.from === e.to)) bad(`${EDGE} ${e.id}: from/to must be ${SEQ ? "actors" : "two different nodes"}`)
      if (e.label !== undefined && !str(e.label, SEQ ? 32 : 24)) bad(`${EDGE} ${e.id}: label ≤ ${SEQ ? 32 : 24}`)
      if (e.back !== undefined && (SEQ || typeof e.back !== "boolean")) bad(`${EDGE} ${e.id}: back must be true or false (diagram mode only)`)
    })
    const at = new Map(edges.map((e, i) => [e.id, i]))
    groups.forEach(g => {
      uniq(g.id, "group"); if (!str(g.label, 30)) bad(`group ${g.id}: label ≤ 30`); g.color = hueOf(g.hue, PAL["slice-6"])
      if (SEQ && !(at.has(g.first) && at.has(g.last) && at.get(g.first) <= at.get(g.last))) bad(`group ${g.id}: first and last must be messages, in order`)
    })
    if (SEQ) groups.forEach((a, i) => groups.slice(i + 1).forEach(b => { const [p, q, r, s] = [at.get(a.first), at.get(a.last), at.get(b.first), at.get(b.last)]
      if (!(q < r || s < p || (p <= r && s <= q) || (r <= p && q <= s))) bad(`groups ${a.id} and ${b.id} overlap without nesting`) }))
    if (!SEQ && spec.direction !== "right" && spec.direction !== "down") bad(`direction must be "right" or "down"`)
    if (counters.length > 3) bad("counters: at most 3")
    counters.forEach(c => { uniq(c.id, "counter"); if (!str(c.label, 18) || !num(c.value) || (c.of !== undefined && !num(c.of))) bad(`counter ${c.id}: label ≤ 18, numeric value and of`) })
    // every text a part can show, so its height is reserved up front (nothing grows or overflows while playing)
    const may = {}, seen = (id, k, v) => { const key = id + "." + k; (may[key] = may[key] || new Set()).add(String(v)) }
    nodes.forEach(n => { if (n.state !== undefined) seen(n.id, "", n.state); for (const [k, v] of Object.entries(obj(n.fields) ? n.fields : {})) seen(n.id, k, v) })
    const cnt = v => num(v) || (Array.isArray(v) && v.length === 2 && v.every(num))
    const isField = (id, k) => byId[id] && obj(byId[id].fields) && k in byId[id].fields
    const chk = (s, where, o) => {
      for (const [id, v] of Object.entries(obj(o.states) ? o.states : {})) if (!byId[id] || !st(v) || byId[id].state === undefined) bad(`${where}: state ${id}=${v} unknown (give the ${NODE} a start state)`); else seen(id, "", v)
      for (const [id, f] of Object.entries(obj(o.fields) ? o.fields : {})) for (const [k, v] of Object.entries(obj(f) ? f : { "?": 0 })) if (!isField(id, k) || !(num(v) || str(v, 24))) bad(`${where}: field ${id}.${k} unknown (fields must be declared on the ${NODE})`); else seen(id, k, v)
      for (const [id, v] of Object.entries(obj(o.counters) ? o.counters : {})) if (!counters.some(c => c.id === id) || !cnt(v)) bad(`${where}: counter ${id} unknown or not a number`)
    }
    scen.forEach(s => {
      let last = 0
      if (s.start) chk(s, `scenario ${s.id} start`, s.start)
      const steps = arr(s.steps)
      if (!steps.length) bad(`scenario ${s.id}: no steps`)
      for (const x of steps) {
        if (!num(x.at) || x.at < last) bad(`scenario ${s.id}: step times must be numbers in increasing order`); last = x.at
        const send = typeof x.send === "string" ? { edge: x.send } : x.send
        if (send && (!at.has(send.edge) || (send.label !== undefined && !str(send.label, 24)))) bad(`scenario ${s.id}: send names unknown ${EDGE} ${send.edge}`)
        chk(s, `scenario ${s.id} step at ${x.at}`, { states: x.set, fields: x.fields, counters: x.count })
        for (const h of arr(x.highlight)) if (!byId[h] && !at.has(h)) bad(`scenario ${s.id}: highlight ${h} unknown`)
        if (x.say !== undefined && typeof x.say !== "string") bad(`scenario ${s.id}: say must be text`)
        if (typeof x.say === "string" && x.say.length > 160) x.say = x.say.slice(0, 157) + "…"
      }
      if (last > 9000) bad(`scenario ${s.id}: last step after 9000 ms`)
      const a = obj(s.assert) ? s.assert : {}
      if (!["states", "fields", "counters"].some(k => obj(a[k]) && Object.keys(a[k]).length)) bad(`scenario ${s.id}: no assert, so its outcome cannot be checked`)
      chk(s, `scenario ${s.id} assert`, a)
    })
    // a part's text at width w: label and states wrap to 2 lines, field values too; height follows the real line counts
    // a field row: the name takes what it needs (≤ 45%), the value the rest
    const nameW = (k, w) => Math.min(tw(k, 10.5) + 8, (w - 18) * 0.45), valW = (k, w) => w - 18 - nameW(k, w)
    const textOf = (n, w) => {
      const lab = wrap(n.label, 12.5, w - 18, 600)
      const stL = n.state === undefined ? 0 : Math.max(...[...may[n.id + "."]].map(v => wrap(st(v).text, 11, w - 26).lines.length))
      const fL = Object.keys(obj(n.fields) ? n.fields : {}).map(k => Math.max(...[...may[n.id + "." + k]].map(v => wrap(v, 10.5, valW(k, w)).lines.length)))
      return { lab, stL, fL, h: 11 + 15 * lab.lines.length + 14 * stL + 13 * fL.reduce((a, b) => a + b, 0) }
    }
    const inside = r => r.x >= 0 && r.y >= 0 && r.x + r.w <= W && r.y + r.h <= H
    const L = problems.length ? null : SEQ ? seqLayout() : fitLayout()
    // auto-fit before refusing: try wider nodes (fewer wrapped lines) and tighter spacing; keep the first full layout
    // (positions, routes and labels) that passes every check
    function fitLayout() {
      const n0 = problems.length; let r
      const tries = spec.direction === "down" ? [[0.56, 8, 10], [0.56, 4, 5]] : STATIC ? [[0.68, 16, 14], [0.62, 16, 14], [0.56, 12, 12], [0.56, 4, 5], [0.68, 4, 5], [0.74, 4, 5]]
        : [[0.56, 8, 10], [0.56, 4, 5], [0.61, 4, 5], [0.66, 4, 5], [0.74, 4, 5]]  // static: widest nodes whose labels still fit
      for (const a of tries) {
        problems.length = n0; r = layout(...a)
        if (problems.length === n0) return r
      }
      return r
    }
    function layout(k, s1, s2) {
      const right = spec.direction === "right", idx = new Map(nodes.map((n, i) => [n.id, i]))
      // layer = longest path along the edges, ignoring edges that close a cycle (found by DFS from nodes nothing points to)
      const out = nodes.map(() => []), mark = nodes.map(() => 0), order = [], back = new Set(), layer = nodes.map(() => 0)
      edges.forEach(e => out[idx.get(e.from)].push(e))
      const dfs = i => { mark[i] = 1; for (const e of out[i]) { const j = idx.get(e.to); if (mark[j] === 1) back.add(e); else if (!mark[j]) dfs(j) } mark[i] = 2; order.push(i) }
      const fed = i => +edges.some(e => e.to === nodes[i].id)
      nodes.map((_, i) => i).sort((i, j) => fed(i) - fed(j)).forEach(i => mark[i] || dfs(i))
      edges.forEach(e => e.back === true && back.add(e))
      for (const i of order.reverse()) for (const e of out[i]) if (!back.has(e)) layer[idx.get(e.to)] = Math.max(layer[idx.get(e.to)], layer[i] + 1)
      const nL = Math.max(...layer) + 1
      // axis rule: a unit is a group, or a run of consecutive layers of ungrouped nodes; units whose layer ranges do not
      // overlap share one lane (they follow each other along the timeline); only units that run in parallel stack
      const units = []
      for (const g of groups) { const ls = nodes.flatMap((n, i) => n.group === g.id ? [layer[i]] : []); if (ls.length) units.push({ g, a: Math.min(...ls), b: Math.max(...ls), first: nodes.findIndex(n => n.group === g.id) }) }
      for (const l of [...new Set(nodes.flatMap((n, i) => n.group ? [] : [layer[i]]))].sort((x, y) => x - y)) {
        const u = units.find(u => !u.g && u.b === l - 1)
        if (u) u.b = l; else units.push({ g: null, a: l, b: l, first: nodes.findIndex((n, i) => !n.group && layer[i] === l) })
      }
      units.sort((x, y) => x.first - y.first)
      const lanes = []
      for (const u of units) { let ln = lanes.find(ln => ln.units.every(o => u.b < o.a || u.a > o.b)); if (!ln) lanes.push(ln = { units: [] }); ln.units.push(u) }
      const laneOf = i => lanes.find(ln => ln.units.some(u => (u.g ? u.g.id === nodes[i].group : !nodes[i].group) && layer[i] >= u.a && layer[i] <= u.b))
      for (const ln of lanes) { ln.cells = Array.from({ length: nL }, () => []); ln.g = ln.units.some(u => u.g) }
      nodes.forEach((_, i) => laneOf(i).cells[layer[i]].push(i))
      for (const ln of lanes) ln.slots = Math.max(...ln.cells.map(c => c.length))
      const M = 10, MS = nodes.some(n => n.start) ? 34 : M, GT = 20, GP = 6
      let gS = s1, gB = s2, nw
      const box = {}, fail = m => { bad(m); return null }
      if (right) {
        const col = (W - MS - M) / nL
        if (col * k < 80) return fail(`${nL} layers do not fit side by side; use "direction": "down" or a shorter chain`)
        const colH = c => c.reduce((a, i) => a + T[i].h, 0) + Math.max(0, c.length - 1) * gS, ext = ln => ln.inner + (ln.g ? GT + GP : 0), total = () => lanes.reduce((a, ln) => a + ext(ln), 0) + (lanes.length - 1) * gB
        nw = Math.min(STATIC ? 210 : k > 0.56 ? 170 : 150, col * k); gS = s1; gB = s2
        const T = nodes.map(n => textOf(n, nw))
        for (const ln of lanes) ln.inner = Math.max(...ln.cells.map(colH))  // each column stacks its real heights
        const need = total()
        if (need > H - 2 * M) return fail(`nodes stacked ${need}px high in ${H - 2 * M}px; use "direction": "down", shorter texts, fewer fields or fewer parallel groups`)
        const spare = Math.min(40, (H - 2 * M - need) / (lanes.length + 1))
        let y = M + (H - 2 * M - need - spare * (lanes.length - 1)) / 2
        for (const ln of lanes) {
          const y0 = y + (ln.g ? GT : 0)
          ln.cells.forEach((c, l) => { let yy = y0 + (ln.inner - colH(c)) / 2  // a lone node sits on the lane's midline
            for (const i of c) { box[nodes[i].id] = { x: MS + l * col + (col - nw) / 2, y: yy, w: nw, h: T[i].h, t: T[i] }; yy += T[i].h + gS } })
          y += ext(ln) + gB + spare
        }
      } else {
        const slots = lanes.reduce((a, ln) => a + ln.slots, 0), fixed = lanes.reduce((a, ln) => a + (ln.slots - 1) * gS + (ln.g ? 2 * GP : 0), 0) + (lanes.length - 1) * gB
        nw = Math.min(160, (W - 2 * M - fixed) / slots)
        if (nw < 80) return fail(`${slots} nodes side by side do not fit; use "direction": "right" or fewer parallel nodes`)
        const T = nodes.map(n => textOf(n, nw)), rowH = Array.from({ length: nL }, (_, l) => Math.max(...nodes.flatMap((n, i) => layer[i] === l ? [T[i].h] : [])))
        const top = lanes.some(ln => ln.g) ? GT : 0, avail = H - MS - M - top, sum = rowH.reduce((a, b) => a + b, 0)
        const gap = nL > 1 ? Math.min(90, (avail - sum) / (nL - 1)) : 0
        if (nL > 1 && gap < 34) return fail(`${nL} layers do not fit top to bottom; use "direction": "right", shorter texts or a shorter chain`)
        const ys = []; let y = MS + top + (avail - sum - gap * (nL - 1)) / 2
        rowH.forEach(h => { ys.push(y); y += h + gap })
        const ext = ln => ln.slots * nw + (ln.slots - 1) * gS + (ln.g ? 2 * GP : 0), need = lanes.reduce((a, ln) => a + ext(ln), 0) + (lanes.length - 1) * gB
        let x = M + (W - 2 * M - need) / 2
        for (const ln of lanes) {
          const x0 = x + (ln.g ? GP : 0)
          ln.cells.forEach((c, l) => c.forEach((i, k) => { box[nodes[i].id] = { x: x0 + (ln.slots - c.length) * (nw + gS) / 2 + k * (nw + gS), y: ys[l], w: nw, h: T[i].h, t: T[i] } }))
          x += ext(ln) + gB
        }
      }
      const grects = groups.map(g => { const ms = nodes.filter(n => n.group === g.id).map(n => box[n.id]); if (!ms.length) return null
        const x = Math.min(...ms.map(r => r.x)) - GP, y = Math.min(...ms.map(r => r.y)) - GT
        return { g, x, y, w: Math.max(...ms.map(r => r.x + r.w)) + GP - x, h: Math.max(...ms.map(r => r.y + r.h)) + GP - y } }).filter(Boolean)
      const marks = nodes.filter(n => n.start).map(n => { const r = box[n.id]; return right ? { id: n.id, x: r.x - 26, y: r.y + r.h / 2 - 6, w: 12, h: 12 } : { id: n.id, x: r.x + r.w / 2 - 6, y: r.y - 26, w: 12, h: 12 } })
      // geometry check: nothing overlaps, everything inside the stage
      nodes.forEach((a, i) => { if (!inside(box[a.id])) bad(`node ${a.id} falls outside the stage`); nodes.slice(i + 1).forEach(b => hit(box[a.id], box[b.id], 4) && bad(`nodes ${a.id} and ${b.id} overlap`)) })
      grects.forEach((a, i) => { if (!inside(a)) bad(`group ${a.g.id} falls outside the stage`); grects.slice(i + 1).forEach(b => hit(a, b, 2) && bad(`groups ${a.g.id} and ${b.g.id} overlap`))
        nodes.forEach(n => n.group !== a.g.id && hit(a, box[n.id]) && bad(`node ${n.id} lies on group ${a.g.id}`)) })
      marks.forEach(m => { if (!inside(m) || nodes.some(n => hit(m, box[n.id]))) bad(`no room for the start marker of ${m.id}`) })
      // edges: S-curves in the gaps between layers; an edge that skips layers runs straight through a free corridor of
      // each layer it crosses (nearest gap between that layer's nodes); same-layer edges bulge into the next gap
      const P = right ? 0 : 1, Q = 1 - P, lo = (r, a) => a ? r.y : r.x, len = (r, a) => a ? r.h : r.w, lim = right ? H : W
      const titles = grects.map(r => ({ x: r.x, y: r.y, w: Math.min(r.w, tw(r.g.label.toUpperCase(), 10.5, 600) + 18), h: GT - 2 }))
      const cols = Array.from({ length: nL }, (_, l) => { const bs = nodes.filter((_, i) => layer[i] === l).map(n => box[n.id])
        const a = Math.min(...bs.map(r => lo(r, P))), b = Math.max(...bs.map(r => lo(r, P) + len(r, P)))
        return { a, b, occ: [...bs, ...titles.filter(t => lo(t, P) < b && lo(t, P) + len(t, P) > a)].map(r => [lo(r, Q) - 6, lo(r, Q) + len(r, Q) + 6]) } })
      const freeAt = (l, want) => { const ok = v => v > 8 && v < lim - 8 && !cols[l].occ.some(([a, b]) => v > a && v < b)
        return ok(want) ? want : cols[l].occ.flatMap(([a, b]) => [a - 1, b + 1]).filter(ok).sort((x, y) => Math.abs(x - want) - Math.abs(y - want))[0] }
      const pt = u => right ? `${u[0].toFixed(1)},${u[1].toFixed(1)}` : `${u[1].toFixed(1)},${u[0].toFixed(1)}`
      const curve = (u, v) => { const m = (u[0] + v[0]) / 2; return ` C${pt([m, u[1]])} ${pt([m, v[1]])} ${pt(v)}` }
      const obstacles = [...Object.values(box), ...titles, ...marks], paths = {}
      // ports: edges meeting one side of a node spread along it, ordered by where their other end sits (no crowding)
      const lay = e => [layer[idx.get(e.from)], layer[idx.get(e.to)]]
      const sideOf = (e, end) => { const [la, lb] = lay(e); return la === lb ? +(la !== nL - 1) : +((lb > la) !== !!end) }  // 1 = far side
      const ports = {}, off = new Map(), mid = r => lo(r, Q) + len(r, Q) / 2
      const isBack = e => { const [la, lb] = lay(e); return lb < la }
      edges.forEach(e => [0, 1].forEach(end => { const k = (end ? e.to : e.from) + ":" + sideOf(e, end); (ports[k] = ports[k] || []).push({ e, end, o: isBack(e) ? 1e4 + 100 * (lay(e)[0] - lay(e)[1]) + edges.indexOf(e) : mid(box[end ? e.from : e.to]) }) }))
      for (const [k, list] of Object.entries(ports)) {
        const n = list.length, step = n > 1 ? Math.min(14, len(box[k.split(":")[0]], Q) * 0.7 / (n - 1)) : 0
        list.sort((a, b) => a.o - b.o || edges.indexOf(a.e) - edges.indexOf(b.e)).forEach((p, i) => off.set(p.e.id + ":" + p.end, (i - (n - 1) / 2) * step))
      }
      const span = e => lay(e)[0] - lay(e)[1], routeOrder = [...edges].sort((a, b) => isBack(a) - isBack(b) || (isBack(a) ? span(a) - span(b) : 0))
      for (const e of routeOrder) {
        const A = box[e.from], B = box[e.to], [la, lb] = lay(e)
        const cA = mid(A) + off.get(e.id + ":0"), cB = mid(B) + off.get(e.id + ":1")
        if (la !== lb) {
          const s = lb > la ? 1 : -1, end = [s > 0 ? lo(B, P) : lo(B, P) + len(B, P), cB]
          let prev = [s > 0 ? lo(A, P) + len(A, P) : lo(A, P), cA], d = "M" + pt(prev), lane
          if (s < 0) {  // a return edge gets one straight lane below (down: beside) everything it passes; shorter loops nest inside
            lane = Math.max(lo(A, Q) + len(A, Q), lo(B, Q) + len(B, Q)) + 9
            for (let moved = true; moved;) { moved = false
              for (let l = la - 1; l > lb; l--) for (const [a, b] of cols[l].occ) if (lane > a && lane < b) { lane = b + 1; moved = true } }
            if (lane > lim - 8) lane = undefined
          }
          for (let l = la + s; l !== lb; l += s) {
            const y = s < 0 ? lane : freeAt(l, cA + (cB - cA) * (l - la) / (lb - la))
            if (y === undefined) { bad(`edge ${e.id} finds no free path through layer ${l + 1}`); break }
            cols[l].occ.push(s < 0 ? [y - 8, y + 8] : [y - 5, y + 5])  // each return edge gets its own lane
            const r0 = [s > 0 ? cols[l].a : cols[l].b, y], r1 = [s > 0 ? cols[l].b : cols[l].a, y]
            d += curve(prev, r0) + " L" + pt(r1); prev = r1
          }
          paths[e.id] = d + curve(prev, end)
        } else {
          const s = la === nL - 1 ? -1 : 1, side = s > 0 ? lo(A, P) + len(A, P) : lo(A, P), bulge = side + s * 26
          paths[e.id] = `M${pt([side, cA])} C${pt([bulge, cA])} ${pt([bulge, cB])} ${pt([side, cB])}`
        }
      }
      const labels = placeLabels(paths, obstacles, right)
      const branch = nodes.some((_, i) => layer.filter(l => l === layer[i]).length > 1)
      return { box, grects, paths, labels, marks, right, back: new Set(edges.filter(isBack).map(e => e.id)),
        axes: `reads: main ${right ? "→" : "↓"}${branch ? ` · branch ${right ? "↓" : "→"}` : ""}${edges.some(isBack) ? " · returns dashed" : ""}` }
    }
    function placeLabels(paths, obstacles, right, fixed = {}) {
      // greedy along the curve; if some label finds no room, retry with the stuck ones placed first
      const probe = svgEl("path", {}, stage), pts = {}
      for (const e of edges) { probe.setAttribute("d", paths[e.id]); const t = probe.getTotalLength(); pts[e.id] = Array.from({ length: Math.ceil(t / 4) + 1 }, (_, i) => probe.getPointAtLength(Math.min(t, i * 4))) }
      // how many other edges run under a label spot (twins excepted): a label goes where it is crossed least, so it reads
      // as its own line's, away from where lines converge
      const crossed = (r, e) => edges.filter(o => o !== e && !(o.from === e.to && o.to === e.from) && pts[o.id].some(q => q.x > r.x - 1 && q.x < r.x + r.w + 1 && q.y > r.y - 1 && q.y < r.y + r.h + 1)).length
      const ts = [0.5]; for (let d = 0.05; d < 0.45; d += 0.05) ts.push(0.5 - d, 0.5 + d)
      let order = edges.filter(e => e.label), labels, stuck
      for (let tries = 0; tries < 4; tries++) {
        labels = {}; stuck = []
        const obs = [...obstacles]
        for (const e of order) {
          const lw = tw(e.label, 10.5, 500) + 10, lh = 16
          let spot = fixed[e.id] && fixed[e.id](lw, lh)
          if (!spot) {
            probe.setAttribute("d", paths[e.id]); const total = probe.getTotalLength()
            let cost = Infinity
            for (const t of ts) for (const k of [0, -1, 1]) {
              if (!cost) break
              const c = probe.getPointAtLength(total * t), r = { x: c.x - lw / 2 + (right ? 0 : k * (lw / 2 + 5)), y: c.y - lh / 2 + (right ? k * (lh / 2 + 4) : 0), w: lw, h: lh }
              if (!inside(r) || obs.some(o => hit(r, o, 2))) continue
              const n = crossed(r, e); if (n < cost) { cost = n; spot = r }
            }
          }
          if (spot) { labels[e.id] = spot; obs.push(spot) } else stuck.push(e)
        }
        if (!stuck.length) break
        order = [...stuck, ...order.filter(e => !stuck.includes(e))]
      }
      probe.remove()
      // pages must always render (Andrey 12-24): a label still stuck is left off its line (no refusal); hovering or opening
      // the edge still shows it, since the part's title carries the label
      return labels
    }
    // sequence: actors are columns with lifelines; messages are rows going down in their order (time is vertical)
    function seqLayout() {
      const M = 10, nA = nodes.length, col = (W - 2 * M) / nA, aw = Math.min(150, col - 14)
      if (aw < 76) { bad(`${nA} actors do not fit side by side`); return null }
      const T = nodes.map(n => textOf(n, aw)), hh = Math.max(...T.map(t => t.h)), box = {}
      nodes.forEach((n, i) => { box[n.id] = { x: M + i * col + (col - aw) / 2, y: M, w: aw, h: hh, t: T[i] } })
      const cx = id => box[id].x + aw / 2, ix = g => [at.get(g.first), at.get(g.last)], span = g => ix(g)[1] - ix(g)[0]
      const opens = edges.map((_, i) => groups.filter(g => ix(g)[0] === i).sort((a, b) => span(b) - span(a)))
      const closes = edges.map((_, i) => groups.filter(g => ix(g)[1] === i).sort((a, b) => span(a) - span(b)))
      const y0 = M + hh + 6, fixed = opens.reduce((a, o) => a + o.length * 18, 0) + closes.reduce((a, c) => a + c.length * 8, 0)
      const rowH = Math.min(44, (H - M - y0 - fixed) / edges.length)
      if (rowH < 26) { bad(`${edges.length} messages and ${groups.length} groups do not fit top to bottom; split the sequence`); return null }
      const ys = [], gtop = {}, gbot = {}, paths = {}, fixedLab = {}
      let y = y0
      edges.forEach((e, i) => {
        opens[i].forEach(g => { gtop[g.id] = y; y += 18 })
        y += rowH; ys.push(y - 7)
        closes[i].forEach(g => { y += 8; gbot[g.id] = y - 2 })
        const a = cx(e.from), b = cx(e.to), yy = ys[i]
        if (e.from === e.to) {
          paths[e.id] = `M${a},${yy - 11} h26 v11 h-24`
          fixedLab[e.id] = (lw, lh) => { const r = { x: a + 32, y: yy - 13, w: lw, h: lh }; if (r.x + lw > W - 2) r.x = a - 6 - lw; return r }
        } else {
          const s = b > a ? 1 : -1; paths[e.id] = `M${a + s * 2},${yy} L${b - s * 3},${yy}`
          fixedLab[e.id] = (lw, lh) => ({ x: Math.max(2, Math.min(W - lw - 2, (a + b) / 2 - lw / 2)), y: yy - lh - 3, w: lw, h: lh })
        }
      })
      const depth = g => groups.filter(o => o !== g && ix(o)[0] <= ix(g)[0] && ix(g)[1] <= ix(o)[1] && span(o) > span(g)).length
      const grects = groups.map(g => { const ms = edges.slice(ix(g)[0], ix(g)[1] + 1), xs = ms.flatMap(e => [cx(e.from), cx(e.to)]), d = depth(g) * 6
        const self = ms.some(e => e.from === e.to) ? 36 : 0, x = Math.max(2, Math.min(...xs) - 40 + d), x2 = Math.min(W - 2, Math.max(...xs) + 40 + self - d)
        return { g, seq: true, x, y: gtop[g.id], w: x2 - x, h: gbot[g.id] - gtop[g.id] } })
      const labels = placeLabels(paths, [], true, fixedLab)
      const all = Object.values(labels)
      all.forEach((r, i) => { if (!inside(r)) bad("a message label falls outside the stage"); all.slice(i + 1).forEach(o => hit(r, o) && bad("two message labels overlap")) })
      return { box, grects, paths, labels, marks: [], ys, life: STATIC ? Math.min(H - M, y + 16) : H - M, back: new Set(), axes: "reads: time ↓ · actors →" }
    }
    // ---- drawing, explanations and playing
    let cur, els, timers = [], pinned = null, view = { x: 0, y: 0, z: 1 }
    const tip = root.querySelector(".tip"), mainEl = root.querySelector(".main")
    // a short static frame (160-220 px) cannot hold a tip: while one is open the frame asks the page for the height it
    // needs (up to 440) and gives it back when the tip closes; the tip never runs past the frame's edge
    let frameH = 440, grownBy = 0
    const fitTip = () => {
      const need = Math.min(440, Math.ceil(tip.getBoundingClientRect().bottom + 10))
      if (need > frameH && need !== frameH + grownBy) { grownBy = need - frameH; tell({ type: "size", height: need }) }
    }
    const shrinkTip = () => { if (grownBy) { grownBy = 0; tell({ type: "size", height: frameH }) } }
    if ([...nodes, ...edges].some(o => o.note || o.entries)) root.querySelector(".hint").hidden = false
    function showTip(o, r, pin) {
      tip.innerHTML = `<b>${esc(o.title)}</b>${o.note ? `<p>${esc(o.note)}</p>` : ""}${o.entries && o.entries.length ? `<div class="ent">${o.entries.map(x => `<span>${esc(x)}</span>`).join("")}</div>` : ""}`
      tip.hidden = false
      // SVG elements have no offsetLeft: measure the stage against the panel the tip lives in
      const sb = stage.getBoundingClientRect(), mb = mainEl.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight
      const scr = q => ({ x: sb.left - mb.left + 1 + (q.x - view.x) * view.z, y: sb.top - mb.top + 1 + (q.y - view.y) * view.z, w: q.w * view.z, h: q.h * view.z })
      // the tip may use the whole frame height the page can give (440), not only the stage's
      const me = scr(r), lo = { x: sb.left - mb.left, y: sb.top - mb.top }, hi = { x: lo.x + sb.width - w, y: Math.max(lo.y + sb.height, 440 - 20 - (mb.top - 0)) - h }
      const others = [...Object.values(L.box), ...Object.values(L.labels)].filter(q => q !== r).map(scr)
      const clamp = (v, a, b) => Math.max(a, Math.min(Math.max(a, b), v)), area = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y))
      let best = null
      for (const [x0, y0] of [[me.x + me.w + 8, me.y], [me.x - w - 8, me.y], [me.x, me.y + me.h + 8], [me.x, me.y - h - 8], [me.x + me.w + 8, me.y + me.h - h], [me.x - w - 8, me.y + me.h - h]]) {
        const c = { x: clamp(x0, lo.x, hi.x), y: clamp(y0, lo.y, hi.y), w, h }
        const cost = (area(c, me) ? 1e9 : 0) + others.reduce((a, o) => a + area(c, o), 0)
        if (!best || cost < best.cost) best = { ...c, cost }
      }
      tip.style.left = best.x + "px"; tip.style.top = best.y + "px"
      if (STATIC) fitTip()
      if (pin !== undefined) pinned = pin ? o : null
    }
    const hideTip = force => { if (force || !pinned) { tip.hidden = true; pinned = null; shrinkTip() } }
    function explainable(el, o, r) {
      if (!o.note && !(o.entries && o.entries.length)) return
      el.classList.add("part"); el.setAttribute("tabindex", "0"); el.setAttribute("role", "button")
      el.setAttribute("aria-label", o.title + (o.note ? ": " + o.note : ""))
      const toggle = () => { if (pinned !== o) tell({ type: "part", id: o.id, label: o.label, note: o.note, entries: o.entries, href: o.href }); pinned === o ? hideTip(true) : showTip(o, r(), true) }
      el.addEventListener("mouseenter", () => pinned || showTip(o, r()))
      el.addEventListener("focus", () => pinned || showTip(o, r()))
      el.addEventListener("mouseleave", () => hideTip()); el.addEventListener("blur", () => hideTip())
      el.addEventListener("click", toggle)
      el.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle() } else if (ev.key === "Escape") hideTip(true) })
    }
    const TONE = k => PAL[st(k).tone || "muted"]
    function drawNode(n, r) {
      const g = svgEl("g", {}, stage), t = r.t
      const rect = svgEl("rect", { class: "box", x: r.x, y: r.y, width: r.w, height: r.h, rx: 6, fill: C.card2, stroke: C.line }, g)
      if (n.terminal) svgEl("rect", { x: r.x + 3, y: r.y + 3, width: r.w - 6, height: r.h - 6, rx: 4, fill: "none", stroke: C.line }, g)
      let y = r.y + 5, dot = null, stx = []
      t.lab.lines.forEach((l, i) => { svgEl("text", { x: r.x + 9, y: y + 12 + 15 * i, fill: C.fg, "font-size": t.lab.px, "font-weight": 600 }, g).textContent = l })
      y += 15 * t.lab.lines.length
      if (n.state !== undefined) { dot = svgEl("circle", { cx: r.x + 12.5, cy: y + 7, r: 3.5 }, g); for (let i = 0; i < t.stL; i++) stx.push(svgEl("text", { x: r.x + 21, y: y + 11 + 14 * i, fill: C.soft, "font-size": 11 }, g)); y += 14 * t.stL }
      const fv = {}
      Object.keys(obj(n.fields) ? n.fields : {}).forEach((k, j) => {
        const kf = fit(k, 10.5, nameW(k, r.w) - 4)
        svgEl("text", { x: r.x + 9, y: y + 10, fill: C.dim, "font-size": kf.px }, g).textContent = kf.s
        fv[k] = Array.from({ length: t.fL[j] }, (_, i) => svgEl("text", { x: r.x + r.w - 9, y: y + 10 + 13 * i, fill: C.fg, "font-size": 10.5, "text-anchor": "end" }, g))
        y += 13 * t.fL[j]
      })
      explainable(g, { id: n.id, label: n.label, href: n.href, title: n.label, note: n.note, entries: n.entries }, () => r)
      return { rect, dot, stx, fv, w: r.w }
    }
    // the frame takes the height its content needs: a static diagram keeps one text size (never zooms up, shrinks only to fit 980px) and
    // crops empty space above and below; a dynamic one keeps 440 for its controls. The page is told the height.
    function fitView() {
      if (!STATIC) { setSize(stage, W, H); view = { x: 0, y: 0, z: 1 }; return tell({ type: "size", height: 440 }) }
      const b = stage.getBBox(), pad = 10, bw = b.width + 2 * pad, bh = b.height + 2 * pad, SW = 980
      if (!b.width || !b.height) return // not laid out yet (hidden or off screen): the refits below measure it later
      const z = Math.min(1, SW / bw, H / bh), vw = SW / z, h = Math.max(110, Math.min(H, Math.ceil(bh * z))), vh = h / z
      view = { x: b.x - pad - (vw - bw) / 2, y: b.y - pad - (vh - bh) / 2, z }
      stage.setAttribute("width", SW); stage.setAttribute("height", h); stage.setAttribute("viewBox", `${view.x} ${view.y} ${vw} ${vh}`)
      root.style.height = h + 50 + "px"; frameH = h + 50; grownBy || tell({ type: "size", height: frameH })
    }
    function draw() {
      stage.replaceChildren(); hideTip(true); root.querySelector(".axes").textContent = L.axes
      const defs = svgEl("defs", {}, stage)
      for (const [id, col] of [["a", C.line], ["v", C.soft], ["n", PAL.teal]]) svgEl("path", { d: "M0,0 L8,4 L0,8 z", fill: col }, svgEl("marker", { id: "m" + id, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse", markerUnits: "userSpaceOnUse" }, defs))
      if (SEQ) for (const n of nodes) { const r = L.box[n.id]; svgEl("line", { x1: r.x + r.w / 2, x2: r.x + r.w / 2, y1: r.y + r.h, y2: L.life, stroke: C.line, "stroke-dasharray": "3 4" }, stage) }
      for (const r of L.grects) {
        svgEl("rect", { x: r.x, y: r.y, width: r.w, height: r.h, rx: r.seq ? 4 : 8, fill: r.g.color, "fill-opacity": LIGHT ? (r.seq ? 0.05 : 0.07) : (r.seq ? 0.09 : 0.13), stroke: r.g.color, "stroke-opacity": r.seq ? 0.6 : 0.5 }, stage)
        const f = fit(r.g.label.toUpperCase(), 10.5, r.w - 16, 600)
        if (r.seq) svgEl("rect", { x: r.x + 3, y: r.y + 2, width: tw(f.s, f.px, 600) + 12, height: 15, rx: 3, fill: C.card }, stage)
        svgEl("text", { x: r.x + 8, y: r.y + 13.5, fill: C.soft, "font-size": f.px, "font-weight": 600, "letter-spacing": ".06em" }, stage).textContent = f.s
      }
      for (const m of L.marks) {
        const cxm = m.x + 6, cym = m.y + 6, r = L.box[m.id]
        svgEl("path", { d: L.right ? `M${cxm + 5},${cym} L${r.x - 1},${cym}` : `M${cxm},${cym + 5} L${cxm},${r.y - 1}`, stroke: C.soft, "stroke-width": 1.5, "marker-end": "url(#mv)" }, stage)
        svgEl("circle", { cx: cxm, cy: cym, r: 5.5, fill: C.soft }, stage)
      }
      els = { n: {}, e: {} }
      for (const e of edges) {
        const g = svgEl("g", {}, stage), path = svgEl("path", { d: L.paths[e.id], fill: "none", stroke: C.line, "stroke-width": 1.5, "marker-end": "url(#ma)", ...(L.back.has(e.id) ? { "stroke-dasharray": "5 4" } : {}) }, g)
        const hitP = svgEl("path", { d: L.paths[e.id], fill: "none", stroke: "transparent", "stroke-width": 12 }, g)
        let text = null
        if (L.labels[e.id]) { const r = L.labels[e.id]
          svgEl("rect", { x: r.x, y: r.y, width: r.w, height: r.h, rx: 8, fill: C.bg, "fill-opacity": 0.9 }, g)
          text = svgEl("text", { x: r.x + r.w / 2, y: r.y + 11.5, "text-anchor": "middle", fill: C.soft, "font-size": 10.5, "font-weight": 500 }, g); text.textContent = e.label }
        explainable(g, { id: e.id, label: e.label || "", title: `${byId[e.from].label} → ${byId[e.to].label}${e.label ? ": " + e.label : ""}`, note: e.note, entries: e.entries }, () => L.labels[e.id] || hitP.getBBox())
        els.e[e.id] = { g, path }
      }
      for (const n of nodes) els.n[n.id] = drawNode(n, L.box[n.id])
    }
    const nowOff = () => { for (const n of Object.values(els.n)) { n.rect.setAttribute("stroke", C.line); n.rect.setAttribute("stroke-width", 1) } for (const e of Object.values(els.e)) if (e.path.getAttribute("stroke") === PAL.teal) { e.path.setAttribute("stroke", C.soft); e.path.setAttribute("marker-end", "url(#mv)") } }
    const nowOn = id => { const n = els.n[id], e = els.e[id]; if (n) { n.rect.setAttribute("stroke", PAL.teal); n.rect.setAttribute("stroke-width", 2) } if (e) { e.g.setAttribute("opacity", 1); e.path.setAttribute("stroke", PAL.teal); e.path.setAttribute("marker-end", "url(#mn)") } }
    const fill = (texts, r) => texts.forEach((t, i) => { t.textContent = r.lines[i] || ""; t.setAttribute("font-size", r.px) })
    function setState(id, v) { cur.st[id] = v; const n = els.n[id]; if (!n.dot) return; fill(n.stx, wrap(st(v).text, 11, n.w - 26)); n.dot.setAttribute("fill", TONE(v)) }
    function setField(id, k, v) { cur.f[id][k] = v; const n = els.n[id]; fill(n.fv[k], wrap(String(v), 10.5, valW(k, n.w))) }
    function setCount(id, v) { const [a, of] = Array.isArray(v) ? v : [v, cur.c[id][1]]; cur.c[id] = [a, of]; drawStrip() }
    function drawStrip() {
      strip.hidden = false; strip.innerHTML = counters.map(c => { const [v, of] = cur.c[c.id]; return `<div>${esc(c.label)} <b>${fmt(v)}${of !== undefined ? ` of ${fmt(of)}` : ""}</b>${of ? `<span class="bar"><i style="width:${Math.max(0, Math.min(100, 100 * v / of))}%"></i></span>` : ""}</div>` }).join("")
    }
    const apply = o => {
      for (const [id, v] of Object.entries(o.states || {})) setState(id, v)
      for (const [id, f] of Object.entries(o.fields || {})) for (const [k, v] of Object.entries(f)) setField(id, k, v)
      for (const [id, v] of Object.entries(o.counters || {})) setCount(id, v)
    }
    function reset() {
      run++; dead = false; timers.forEach(clearTimeout); timers = []
      draw(); fitView(); cur = { st: {}, f: {}, c: {} }
      // the first measure can come before layout or fonts: measure again when they settle and whenever the frame resizes
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitView)
      addEventListener("resize", fitView); setTimeout(fitView, 250); setTimeout(fitView, 1500)
      for (const n of nodes) { cur.f[n.id] = {}; if (n.state !== undefined) setState(n.id, n.state); for (const [k, v] of Object.entries(obj(n.fields) ? n.fields : {})) setField(n.id, k, v) }
      for (const c of counters) cur.c[c.id] = [c.value, c.of]
      drawStrip(); logEl.innerHTML = ""; delete html.dataset.result
      if (!STATIC) say(`Pick a scenario; the ${SEQ ? "sequence" : "diagram"} plays it step by step.`)
    }
    function send(e, label, my) {
      const pe = els.e[e.id].path, total = pe.getTotalLength(), dot = svgEl("circle", { r: 5, fill: PAL.teal, stroke: C.bg, "stroke-width": 2 }, stage)
      const tag = label ? svgEl("text", { fill: C.fg, "font-size": 11, "font-weight": 600, stroke: C.bg, "stroke-width": 3, "paint-order": "stroke" }, stage) : null
      if (tag) tag.textContent = label
      const t0 = performance.now(), dur = 750 / speed
      const tick = now => {
        if (my !== run) return
        const k = Math.min(1, (now - t0) / dur), { x, y } = pe.getPointAtLength(total * k)
        dot.setAttribute("cx", x); dot.setAttribute("cy", y)
        if (tag) { const lw = tw(label, 11, 600); tag.setAttribute("x", Math.max(2, Math.min(W - lw - 2, x + 8))); tag.setAttribute("y", Math.max(12, y - 9)) }
        if (k < 1) requestAnimationFrame(tick); else setTimeout(() => { dot.remove(); tag && tag.remove() }, 250 / speed)
      }
      requestAnimationFrame(tick)
    }
    function play(s) {
      reset(); const my = run; logEl.innerHTML = ""
      say(`${s.label} (${s.entry})`)
      if (SEQ) for (const e of Object.values(els.e)) e.g.setAttribute("opacity", 0.3)  // messages appear as they are sent
      if (s.start) apply(s.start)
      const steps = arr(s.steps)
      for (const x of steps) timers.push(setTimeout(() => {
        if (my !== run) return
        nowOff()
        const sd = typeof x.send === "string" ? { edge: x.send } : x.send
        if (sd) { nowOn(sd.edge); send(edges[at.get(sd.edge)], sd.label, my) }
        apply({ states: x.set, fields: x.fields, counters: x.count })
        for (const id of [...Object.keys(x.set || {}), ...Object.keys(x.fields || {}), ...arr(x.highlight)]) nowOn(id)
        if (x.say) say(x.say)
      }, x.at / speed))
      timers.push(setTimeout(() => {
        if (my !== run) return
        const a = s.assert, wrong = []
        for (const [id, v] of Object.entries(a.states || {})) if (cur.st[id] !== v) wrong.push(`${byId[id].label} is "${st(cur.st[id])?.text ?? "—"}", not "${st(v).text}"`)
        for (const [id, f] of Object.entries(a.fields || {})) for (const [k, v] of Object.entries(f)) if (String(cur.f[id][k]) !== String(v)) wrong.push(`${byId[id].label} ${k} is ${cur.f[id][k]}, not ${v}`)
        for (const [id, v] of Object.entries(a.counters || {})) { const [x, of] = Array.isArray(v) ? v : [v]; if (cur.c[id][0] !== x || (of !== undefined && cur.c[id][1] !== of)) wrong.push(`counter ${id} is ${cur.c[id][0]}, not ${x}`) }
        if (wrong.length) return unavailable(`the scenario ended with ${wrong.join("; ")}, which is not what ${s.entry} says`)
        nowOff(); say("Outcome: " + s.expect, "out"); html.dataset.result = "pass"
      }, ((steps.length ? steps[steps.length - 1].at : 0) + 1100) / speed))
    }
    return { play, reset }
  }

  // =====================================================================================================================
  // Mode "scene" (v5, Andrey 12-26): a pseudo-3D illustration that makes a problem tangible before any mechanism. Blocks
  // stand on a small isometric grid, optionally on platforms (slabs), joined by links; states show as badges; scenarios
  // add, remove, move, pulse and set blocks and send along links, then check their asserts. The kit owns all geometry.
  function scene() {
    const W = STATIC ? 980 : 756, H = 392
    setSize(stage, W, H)
    const grid = obj(spec.grid) ? spec.grid : {}, GW = grid.w, GD = grid.d
    const plats = arr(spec.platforms), blocks = arr(spec.blocks), links = arr(spec.links), counters = arr(spec.counters)
    const states = obj(spec.states) ? spec.states : {}
    const st = k => typeof states[k] === "string" ? { text: states[k], tone: "muted" } : states[k]
    for (const [k, v] of Object.entries(states)) if (!(str(v, 28) || (obj(v) && str(v.text, 28) && (v.tone === undefined || PAL[v.tone])))) bad(`state ${k}: text ≤ 28 characters, tone from the palette`)
    if (!scen.length && (Object.keys(states).length || counters.length)) bad("states and counters only with scenarios")
    const ids = new Set(), uniq = (id, what) => { if (!isId(id) || ids.has(id)) bad(`${what} id "${id}" must be a unique short name`); ids.add(id) }
    const explain = (o, what) => { if (o.note !== undefined && !str(o.note, 200)) bad(`${what}: note ≤ 200 characters`); if (o.entries !== undefined && (!Array.isArray(o.entries) || o.entries.length > 8 || !o.entries.every(x => str(x, 24)))) bad(`${what}: entries = up to 8 ids`) }
    const cellOk = (x, y) => Number.isInteger(x) && Number.isInteger(y) && x >= 0 && y >= 0 && x < GW && y < GD
    if (!Number.isInteger(GW) || !Number.isInteger(GD) || GW < 1 || GW > 8 || GD < 1 || GD > 6) bad("grid: {w: 1–8, d: 1–6} cells")
    if (plats.length > 4) bad("platforms: at most 4")
    const pById = {}, bById = {}, lById = {}
    plats.forEach(p => {
      uniq(p.id, "platform"); pById[p.id] = p; explain(p, `platform ${p.id}`)
      if (!str(p.label, 24)) bad(`platform ${p.id}: label ≤ 24 characters`)
      if (![p.x, p.y, p.w, p.d].every(Number.isInteger) || p.w < 1 || p.d < 1 || !cellOk(p.x, p.y) || !cellOk(p.x + p.w - 1, p.y + p.d - 1)) bad(`platform ${p.id}: x, y, w, d must place it inside the grid`)
      if (p.thickness !== undefined && p.thickness !== "thin" && p.thickness !== "low") bad(`platform ${p.id}: thickness is "thin" or "low"`)
      p.color = hueOf(p.hue, PAL["slice-6"])
    })
    plats.forEach((a, i) => plats.slice(i + 1).forEach(b => { if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.d && b.y < a.y + a.d) bad(`platforms ${a.id} and ${b.id} overlap`) }))
    if (blocks.length < 1 || blocks.length > 16) bad("blocks: 1–16")
    const taken = new Set()
    blocks.forEach(b => {
      uniq(b.id, "block"); bById[b.id] = b; explain(b, `block ${b.id}`)
      if (!str(b.label, 18)) bad(`block ${b.id}: label ≤ 18 characters`)
      if (!cellOk(b.x, b.y)) bad(`block ${b.id}: x, y must be a cell inside the grid`)
      const p = b.on === undefined ? null : pById[b.on]
      if (b.on !== undefined && !p) bad(`block ${b.id}: unknown platform ${b.on}`)
      if (p && !(b.x >= p.x && b.x < p.x + p.w && b.y >= p.y && b.y < p.y + p.d)) bad(`block ${b.id}: its cell is not on platform ${b.on}`)
      if (taken.has(b.x + "," + b.y)) bad(`block ${b.id}: another block already stands on cell ${b.x},${b.y}`); taken.add(b.x + "," + b.y)
      if (b.shape !== undefined && !["box", "slab", "stack"].includes(b.shape)) bad(`block ${b.id}: shape is box, slab or stack`)
      if (b.size !== undefined && !["s", "m", "l"].includes(b.size)) bad(`block ${b.id}: size is s, m or l`)
      if (b.hidden !== undefined && typeof b.hidden !== "boolean") bad(`block ${b.id}: hidden must be true or false`)
      if (b.state !== undefined && !st(b.state)) bad(`block ${b.id}: unknown state ${b.state}`)
      if (b.href !== undefined && !(typeof b.href === "string" && /^#\/topic\?page=[a-z0-9-]+$/.test(b.href))) bad(`block ${b.id}: href must look like #/topic?page=<id>`)
      b.color = hueOf(b.hue, PAL["slice-1"])
    })
    if (links.length > 12) bad("links: at most 12")
    links.forEach(l => {
      uniq(l.id, "link"); lById[l.id] = l; explain(l, `link ${l.id}`)
      if (!bById[l.from] || !bById[l.to] || l.from === l.to) bad(`link ${l.id}: from/to must be two different blocks`)
      if (l.label !== undefined && !str(l.label, 24)) bad(`link ${l.id}: label ≤ 24 (keep ≤ 14)`)
    })
    if (counters.length > 3) bad("counters: at most 3")
    counters.forEach(c => { uniq(c.id, "counter"); if (!str(c.label, 18) || !num(c.value) || (c.of !== undefined && !num(c.of))) bad(`counter ${c.id}: label ≤ 18, numeric value and of`) })
    const cnt = v => num(v) || (Array.isArray(v) && v.length === 2 && v.every(num))
    const chk = (where, o) => {
      for (const [id, v] of Object.entries(obj(o.set) ? o.set : {})) if (!bById[id] || !st(v)) bad(`${where}: state ${id}=${v} unknown`)
      for (const [id, v] of Object.entries(obj(o.count) ? o.count : {})) if (!counters.some(c => c.id === id) || !cnt(v)) bad(`${where}: counter ${id} unknown or not a number`)
      for (const k of ["add", "remove", "pulse"]) for (const id of arr(o[k])) if (!bById[id] && !(k === "pulse" && (pById[id] || lById[id]))) bad(`${where}: ${k} names unknown ${id}`)
      for (const [id, xy] of Object.entries(obj(o.move) ? o.move : {})) if (!bById[id] || !Array.isArray(xy) || !cellOk(xy[0], xy[1])) bad(`${where}: move ${id} must name a block and a cell inside the grid`)
    }
    scen.forEach(s => {
      let last = 0
      const steps = arr(s.steps)
      if (!steps.length) bad(`scenario ${s.id}: no steps`)
      for (const x of steps) {
        if (!num(x.at) || x.at < last) bad(`scenario ${s.id}: step times must be numbers in increasing order`); last = x.at
        const send = typeof x.send === "string" ? { link: x.send } : x.send
        if (send && (!lById[send.link] || (send.label !== undefined && !str(send.label, 24)))) bad(`scenario ${s.id}: send names unknown link ${send.link}`)
        chk(`scenario ${s.id} step at ${x.at}`, x)
        if (x.say !== undefined && typeof x.say !== "string") bad(`scenario ${s.id}: say must be text`)
        if (typeof x.say === "string" && x.say.length > 160) x.say = x.say.slice(0, 157) + "…"
      }
      if (last > 9000) bad(`scenario ${s.id}: last step after 9000 ms`)
      const a = obj(s.assert) ? s.assert : {}
      if (!(["states", "counters"].some(k => obj(a[k]) && Object.keys(a[k]).length) || arr(a.present).length || arr(a.absent).length)) bad(`scenario ${s.id}: no assert, so its outcome cannot be checked`)
      chk(`scenario ${s.id} assert`, { set: a.states, count: a.counters, add: a.present, remove: a.absent })
    })

    // ---------- geometry: 2:1 isometric; the grid is centred in the stage, and its cell size fits width and height
    const S = Math.max(16, Math.min(64, (W - 80) / Math.max(1, (GW || 1) + (GD || 1)), (H - 110) / (((GW || 1) + (GD || 1)) / 2)))
    const TH = { thin: 0.12 * S, low: 0.3 * S }, HT = { s: 0.45 * S, m: 0.8 * S, l: 1.25 * S }
    const OX = W / 2 - ((GW || 1) - (GD || 1)) * S / 2, OY = (H - ((GW || 1) + (GD || 1)) * S / 2) / 2 + 50
    const P = (gx, gy, z = 0) => [OX + (gx - gy) * S, OY + (gx + gy) * S / 2 - z]
    const pts = a => a.map(p => p.map(v => v.toFixed(1)).join(",")).join(" ")
    // a block stands on whatever platform covers its current cell (a move onto or off a platform lifts or lowers it)
    const baseOf = b => { const [x, y] = cur ? cur.at[b.id] : [b.x, b.y], p = plats.find(q => x >= q.x && x < q.x + q.w && y >= q.y && y < q.y + q.d); return p ? TH[p.thickness || "thin"] : 0 }
    // a prism over the rectangle [x0,x1]×[y0,y1] from height z0 to z1: its top and the two faces a viewer sees
    function prism(g, x0, y0, x1, y1, z0, z1, color, top = 0.9) {
      const face = (a, o) => svgEl("polygon", { points: pts(a), fill: color, "fill-opacity": o, stroke: C.line, "stroke-width": 1, "stroke-linejoin": "round" }, g)
      face([P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)], LIGHT ? 0.55 : 0.45)       // left front face
      face([P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1)], LIGHT ? 0.4 : 0.3)          // right front face
      return face([P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)], top)                // top
    }
    let cur, els, timers = [], pinned = null, view = { x: 0, y: 0, z: 1 }
    const L = { box: {}, labels: {} }
    const tip = root.querySelector(".tip"), mainEl = root.querySelector(".main")
    let frameH = 440, grownBy = 0
    const fitTip = () => { const need = Math.min(440, Math.ceil(tip.getBoundingClientRect().bottom + 10)); if (need > frameH && need !== frameH + grownBy) { grownBy = need - frameH; tell({ type: "size", height: need }) } }
    const shrinkTip = () => { if (grownBy) { grownBy = 0; tell({ type: "size", height: frameH }) } }
    if ([...plats, ...blocks, ...links].some(o => o.note || o.entries)) root.querySelector(".hint").hidden = false
    function showTip(o, r, pin) {
      tip.innerHTML = `<b>${esc(o.title)}</b>${o.note ? `<p>${esc(o.note)}</p>` : ""}${o.entries && o.entries.length ? `<div class="ent">${o.entries.map(x => `<span>${esc(x)}</span>`).join("")}</div>` : ""}`
      tip.hidden = false
      const sb = stage.getBoundingClientRect(), mb = mainEl.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight
      const scr = q => ({ x: sb.left - mb.left + 1 + (q.x - view.x) * view.z, y: sb.top - mb.top + 1 + (q.y - view.y) * view.z, w: q.w * view.z, h: q.h * view.z })
      const me = scr(r), lo = { x: sb.left - mb.left, y: sb.top - mb.top }, hi = { x: lo.x + sb.width - w, y: Math.max(lo.y + sb.height, 420 - mb.top) - h }
      const others = [...Object.values(L.box), ...Object.values(L.labels)].filter(q => q !== r).map(scr)
      const clamp = (v, a, b) => Math.max(a, Math.min(Math.max(a, b), v)), area = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y))
      let best = null
      for (const [x0, y0] of [[me.x + me.w + 8, me.y], [me.x - w - 8, me.y], [me.x, me.y + me.h + 8], [me.x, me.y - h - 8]]) {
        const c = { x: clamp(x0, lo.x, hi.x), y: clamp(y0, lo.y, hi.y), w, h }
        const cost = (area(c, me) ? 1e9 : 0) + others.reduce((a, o) => a + area(c, o), 0)
        if (!best || cost < best.cost) best = { ...c, cost }
      }
      tip.style.left = best.x + "px"; tip.style.top = best.y + "px"
      if (STATIC) fitTip()
      if (pin !== undefined) pinned = pin ? o : null
    }
    const hideTip = force => { if (force || !pinned) { tip.hidden = true; pinned = null; shrinkTip() } }
    function explainable(el, o, r) {
      if (!o.note && !(o.entries && o.entries.length)) return
      el.classList.add("part"); el.setAttribute("tabindex", "0"); el.setAttribute("role", "button")
      el.setAttribute("aria-label", o.title + (o.note ? ": " + o.note : ""))
      const toggle = () => { if (pinned !== o) tell({ type: "part", id: o.id, label: o.label, note: o.note, entries: o.entries, href: o.href }); pinned === o ? hideTip(true) : showTip(o, r(), true) }
      el.addEventListener("mouseenter", () => pinned || showTip(o, r()))
      el.addEventListener("focus", () => pinned || showTip(o, r()))
      el.addEventListener("mouseleave", () => hideTip()); el.addEventListener("blur", () => hideTip())
      el.addEventListener("click", toggle)
      el.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle() } else if (ev.key === "Escape") hideTip(true) })
    }
    const TONE = k => PAL[st(k).tone || "muted"]
    // one block, drawn at its cell: its prism(s), then its label chip and its state badge above it
    function drawBlock(b, x, y) {
      const g = svgEl("g", {}, stage), z0 = baseOf(b), sh = b.shape || "box", h = sh === "slab" ? 0.28 * S : HT[b.size || "m"]
      const x0 = x + 0.18, y0 = y + 0.18, x1 = x + 0.82, y1 = y + 0.82
      let top
      if (sh === "stack") for (let i = 0; i < 3; i++) top = prism(g, x0, y0, x1, y1, z0 + i * h / 3, z0 + (i + 1) * h / 3 - 2, b.color)
      else top = prism(g, x0, y0, x1, y1, z0, z0 + h, b.color)
      const [cx, ty] = P(x + 0.5, y + 0.5, z0 + h), lab = fit(b.label, 11.5, 2.2 * S + 30, 600), lw = tw(lab.s, lab.px, 600) + 12
      const chip = { x: cx - lw / 2, y: ty - S * 0.25 - 22, w: lw, h: 17 }
      svgEl("rect", { x: chip.x, y: chip.y, width: chip.w, height: chip.h, rx: 4, fill: C.card, "fill-opacity": 0.92, stroke: C.rule }, g)
      svgEl("text", { x: cx, y: chip.y + 12.5, "text-anchor": "middle", fill: C.fg, "font-size": lab.px, "font-weight": 600 }, g).textContent = lab.s
      let dot = null, stx = null
      if (b.state !== undefined) {
        dot = svgEl("circle", { cx: chip.x + 6, cy: chip.y - 8, r: 3.5 }, g)
        stx = svgEl("text", { x: chip.x + 13, y: chip.y - 4.5, fill: C.soft, "font-size": 10.5 }, g)
      }
      const [lx] = P(x0, y1), [rx] = P(x1, y0), [, by] = P(x1, y1, z0)
      L.box[b.id] = { x: Math.min(lx, chip.x), y: chip.y - (dot ? 14 : 0), w: Math.max(rx, chip.x + chip.w) - Math.min(lx, chip.x), h: by - chip.y + (dot ? 14 : 0) }
      explainable(g, { id: b.id, label: b.label, href: b.href, title: b.label, note: b.note, entries: b.entries }, () => L.box[b.id])
      return { g, top, dot, stx }
    }
    function fitView() {
      if (!STATIC) { setSize(stage, W, H); view = { x: 0, y: 0, z: 1 }; return tell({ type: "size", height: 440 }) }
      const b = stage.getBBox(), pad = 10, bw = b.width + 2 * pad, bh = b.height + 2 * pad, SW = 980
      if (!b.width || !b.height) return
      const z = Math.min(1, SW / bw, H / bh), vw = SW / z, h = Math.max(110, Math.min(H, Math.ceil(bh * z))), vh = h / z
      view = { x: b.x - pad - (vw - bw) / 2, y: b.y - pad - (vh - bh) / 2, z }
      stage.setAttribute("width", SW); stage.setAttribute("height", h); stage.setAttribute("viewBox", `${view.x} ${view.y} ${vw} ${vh}`)
      root.style.height = h + 50 + "px"; frameH = h + 50; grownBy || tell({ type: "size", height: frameH })
    }
    const linkPath = l => { const a = bById[l.from], b = bById[l.to], pa = cur.at[a.id], pb = cur.at[b.id]
      const [x1, y1] = P(pa[0] + 0.5, pa[1] + 0.5, baseOf(a) + HT[a.size || "m"] * 0.6), [x2, y2] = P(pb[0] + 0.5, pb[1] + 0.5, baseOf(b) + HT[b.size || "m"] * 0.6)
      const lift = 30 + Math.hypot(x2 - x1, y2 - y1) * 0.18
      return { d: `M${x1.toFixed(1)},${y1.toFixed(1)} Q${((x1 + x2) / 2).toFixed(1)},${(Math.min(y1, y2) - lift).toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)}`, mx: (x1 + x2) / 2, my: (y1 + y2) / 2 - lift / 2 } }
    function draw() {
      stage.replaceChildren(); hideTip(true); root.querySelector(".axes").textContent = "scene: blocks on a grid"
      L.box = {}; L.labels = {}
      const defs = svgEl("defs", {}, stage)
      for (const [id, col] of [["a", C.line], ["n", PAL.teal]]) svgEl("path", { d: "M0,0 L8,4 L0,8 z", fill: col }, svgEl("marker", { id: "s" + id, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse", markerUnits: "userSpaceOnUse" }, defs))
      // the floor: a faint grid, so depth reads
      for (let i = 0; i <= GW; i++) svgEl("line", { x1: P(i, 0)[0], y1: P(i, 0)[1], x2: P(i, GD)[0], y2: P(i, GD)[1], stroke: C.rule }, stage)
      for (let j = 0; j <= GD; j++) svgEl("line", { x1: P(0, j)[0], y1: P(0, j)[1], x2: P(GW, j)[0], y2: P(GW, j)[1], stroke: C.rule }, stage)
      els = { b: {}, p: {}, l: {} }
      for (const p of [...plats].sort((a, b) => (a.x + a.y) - (b.x + b.y))) {
        const g = svgEl("g", {}, stage), t = TH[p.thickness || "thin"]
        const top = prism(g, p.x, p.y, p.x + p.w, p.y + p.d, 0, t, p.color, LIGHT ? 0.22 : 0.3)
        const [lx, ly] = P(p.x, p.y + p.d, 0), f = fit(p.label.toUpperCase(), 10.5, p.w * S, 600)
        svgEl("text", { x: lx + 4, y: ly + 14, fill: C.soft, "font-size": f.px, "font-weight": 600, "letter-spacing": ".06em" }, g).textContent = f.s
        const [ax] = P(p.x, p.y + p.d), [bx] = P(p.x + p.w, p.y), [, ay] = P(p.x, p.y, t), [, by] = P(p.x + p.w, p.y + p.d)
        L.box[p.id] = { x: ax, y: ay, w: bx - ax, h: by - ay + 16 }
        explainable(g, { id: p.id, label: p.label, title: p.label, note: p.note, entries: p.entries }, () => L.box[p.id])
        els.p[p.id] = { top }
      }
      // blocks back to front, so nearer ones cover farther ones
      for (const b of [...blocks].sort((a, c) => (cur.at[a.id][0] + cur.at[a.id][1]) - (cur.at[c.id][0] + cur.at[c.id][1]))) {
        els.b[b.id] = drawBlock(b, ...cur.at[b.id])
        if (cur.hid[b.id]) { els.b[b.id].g.setAttribute("opacity", 0); els.b[b.id].g.style.pointerEvents = "none" }
      }
      for (const l of links) {
        const g = svgEl("g", {}, stage), q = linkPath(l)
        const path = svgEl("path", { d: q.d, fill: "none", stroke: C.line, "stroke-width": 1.5, "marker-end": "url(#sa)" }, g)
        const hitP = svgEl("path", { d: q.d, fill: "none", stroke: "transparent", "stroke-width": 12 }, g)
        if (l.label) { const lw = tw(l.label, 10.5, 500) + 10, r = { x: q.mx - lw / 2, y: q.my - 8, w: lw, h: 16 }
          // a label with no room is left off (the link's tip still carries it)
          if (![...Object.values(L.labels)].some(o => hit(r, o, 2))) { L.labels[l.id] = r
            svgEl("rect", { x: r.x, y: r.y, width: r.w, height: r.h, rx: 8, fill: C.bg, "fill-opacity": 0.9 }, g)
            svgEl("text", { x: q.mx, y: r.y + 11.5, "text-anchor": "middle", fill: C.soft, "font-size": 10.5, "font-weight": 500 }, g).textContent = l.label } }
        explainable(g, { id: l.id, label: l.label || "", title: `${bById[l.from].label} → ${bById[l.to].label}${l.label ? ": " + l.label : ""}`, note: l.note, entries: l.entries }, () => L.labels[l.id] || hitP.getBBox())
        els.l[l.id] = { g, path }
        if (cur.hid[l.from] || cur.hid[l.to]) { g.setAttribute("opacity", 0); g.style.pointerEvents = "none" }
      }
      for (const [id, v] of Object.entries(cur.st)) setState(id, v)
    }
    function setState(id, v) { cur.st[id] = v; const e = els.b[id]; if (!e || !e.dot) return; e.dot.setAttribute("fill", TONE(v)); e.stx.textContent = st(v).text }
    function drawStrip() {
      if (!counters.length) return
      strip.hidden = false; strip.innerHTML = counters.map(c => { const [v, of] = cur.c[c.id]; return `<div>${esc(c.label)} <b>${fmt(v)}${of !== undefined ? ` of ${fmt(of)}` : ""}</b>${of ? `<span class="bar"><i style="width:${Math.max(0, Math.min(100, 100 * v / of))}%"></i></span>` : ""}</div>` }).join("")
    }
    const nowOff = () => { for (const e of Object.values(els.b)) e.top.setAttribute("stroke", C.line), e.top.setAttribute("stroke-width", 1); for (const e of Object.values(els.p)) e.top.setAttribute("stroke", C.line); for (const e of Object.values(els.l)) e.path.setAttribute("stroke", C.line), e.path.setAttribute("marker-end", "url(#sa)") }
    const nowOn = id => { const e = els.b[id] || els.p[id], l = els.l[id]; if (e) { e.top.setAttribute("stroke", PAL.teal); e.top.setAttribute("stroke-width", 2.5) } if (l) { l.path.setAttribute("stroke", PAL.teal); l.path.setAttribute("marker-end", "url(#sn)") } }
    function reset() {
      run++; dead = false; timers.forEach(clearTimeout); timers = []
      cur = { st: {}, c: {}, at: {}, hid: {} }
      for (const b of blocks) { cur.at[b.id] = [b.x, b.y]; cur.hid[b.id] = !!b.hidden; if (b.state !== undefined) cur.st[b.id] = b.state }
      for (const c of counters) cur.c[c.id] = [c.value, c.of]
      draw(); fitView()
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitView)
      addEventListener("resize", fitView); setTimeout(fitView, 250); setTimeout(fitView, 1500)
      drawStrip(); logEl.innerHTML = ""; delete html.dataset.result
      if (!STATIC) say("Pick a scenario; the scene plays it step by step.")
    }
    function send(l, label, my) {
      const pe = els.l[l.id].path, total = pe.getTotalLength(), dot = svgEl("circle", { r: 5, fill: PAL.teal, stroke: C.bg, "stroke-width": 2 }, stage)
      const tag = label ? svgEl("text", { fill: C.fg, "font-size": 11, "font-weight": 600, stroke: C.bg, "stroke-width": 3, "paint-order": "stroke" }, stage) : null
      if (tag) tag.textContent = label
      const t0 = performance.now(), dur = 750 / speed
      const tick = now => {
        if (my !== run) return
        const k = Math.min(1, (now - t0) / dur), { x, y } = pe.getPointAtLength(total * k)
        dot.setAttribute("cx", x); dot.setAttribute("cy", y)
        if (tag) { tag.setAttribute("x", x + 8); tag.setAttribute("y", y - 9) }
        if (k < 1) requestAnimationFrame(tick); else setTimeout(() => { dot.remove(); tag && tag.remove() }, 250 / speed)
      }
      requestAnimationFrame(tick)
    }
    // a step that changes where blocks stand or which are shown redraws the scene (painter's order stays right); a move
    // slides the block from its old cell to the new one first
    function slide(id, to, my, done) {
      const from = P(cur.at[id][0], cur.at[id][1]), dest = P(to[0], to[1]), g = els.b[id].g, t0 = performance.now(), dur = 600 / speed
      const tick = now => { if (my !== run) return; const k = Math.min(1, (now - t0) / dur); g.setAttribute("transform", `translate(${(dest[0] - from[0]) * k},${(dest[1] - from[1]) * k})`); if (k < 1) requestAnimationFrame(tick); else done() }
      requestAnimationFrame(tick)
    }
    function play(s) {
      reset(); const my = run; logEl.innerHTML = ""
      say(`${s.label} (${s.entry})`)
      const steps = arr(s.steps)
      for (const x of steps) timers.push(setTimeout(() => {
        if (my !== run) return
        const moves = Object.entries(obj(x.move) ? x.move : {})
        const finish = () => {
          if (my !== run) return
          for (const [id, xy] of moves) cur.at[id] = [xy[0], xy[1]]
          for (const id of arr(x.add)) cur.hid[id] = false
          for (const id of arr(x.remove)) cur.hid[id] = true
          for (const [id, v] of Object.entries(obj(x.set) ? x.set : {})) cur.st[id] = v
          for (const [id, v] of Object.entries(obj(x.count) ? x.count : {})) { const [a, of] = Array.isArray(v) ? v : [v, cur.c[id][1]]; cur.c[id] = [a, of] }
          draw(); drawStrip(); nowOff()
          const sd = typeof x.send === "string" ? { link: x.send } : x.send
          if (sd && !els.l[sd.link].g.getAttribute("opacity")) { nowOn(sd.link); send(lById[sd.link], sd.label, my) }
          for (const id of [...Object.keys(x.set || {}), ...arr(x.add), ...arr(x.pulse), ...moves.map(m => m[0])]) nowOn(id)
          if (x.say) say(x.say)
        }
        let left = moves.length
        if (!left) finish(); else for (const [id, xy] of moves) slide(id, xy, my, () => --left || finish())
      }, x.at / speed))
      timers.push(setTimeout(() => {
        if (my !== run) return
        const a = s.assert, wrong = []
        for (const [id, v] of Object.entries(a.states || {})) if (cur.st[id] !== v) wrong.push(`${bById[id].label} is "${st(cur.st[id])?.text ?? "—"}", not "${st(v).text}"`)
        for (const id of arr(a.present)) if (cur.hid[id]) wrong.push(`${bById[id].label} is not there`)
        for (const id of arr(a.absent)) if (!cur.hid[id]) wrong.push(`${bById[id].label} is still there`)
        for (const [id, v] of Object.entries(a.counters || {})) { const [x, of] = Array.isArray(v) ? v : [v]; if (cur.c[id][0] !== x || (of !== undefined && cur.c[id][1] !== of)) wrong.push(`counter ${id} is ${cur.c[id][0]}, not ${x}`) }
        if (wrong.length) return unavailable(`the scenario ended with ${wrong.join("; ")}, which is not what ${s.entry} says`)
        nowOff(); say("Outcome: " + s.expect, "out"); html.dataset.result = "pass"
      }, ((steps.length ? steps[steps.length - 1].at : 0) + 1300) / speed))
    }
    return { play, reset }
  }

  // =====================================================================================================================
  // Mode 2: simulation. Entities with numeric vars, per-tick rules, message channels with delay/loss/checks, metrics on a
  // live chart, log lines, invariants every tick, scenarios that set params, run N seconds and check asserts.
  function simulation() {
    const P = arr(spec.params), E = arr(spec.entities), CH = arr(spec.channels), MET = arr(spec.metrics), LOGR = arr(spec.log), INV = arr(spec.invariants)
    const F = obj(spec.field) ? spec.field : {}, dt = spec.dt ?? 0.02
    if (!num(F.w) || !num(F.h) || F.w <= 0 || F.h <= 0 || (F.unit !== undefined && !str(F.unit, 8))) bad("field: {w, h} positive numbers, unit ≤ 8")
    if (!num(dt) || dt < 0.005 || dt > 0.1) bad("dt: 0.005–0.1 seconds")
    const names = new Set(["t", "dt", "msg", "true", "false", "and", "or", "not", "random", "if", "label", ...Object.keys(FN), ...Object.keys(AGG)])
    const claim = (id, what) => { if (!isId(id)) bad(`${what} id "${id}" must be a short name (letters, digits, _)`); else if (names.has(id)) bad(`${what} id "${id}" is used twice or reserved`); else names.add(id) }
    if (P.length > 4) bad("params: at most 4")
    P.forEach(p => { claim(p.id, "param"); if (!str(p.label, 24) || ![p.min, p.max, p.step, p.value].every(num) || p.min >= p.max || p.step <= 0 || p.value < p.min || p.value > p.max || (p.unit !== undefined && !str(p.unit, 6))) bad(`param ${p.id}: label ≤ 24, min < max, step > 0, min ≤ value ≤ max, unit ≤ 6`) })
    if (E.length < 1 || E.length > 40) bad("entities: 1–40")
    const kinds = new Map(), byId = {}
    E.forEach(e => {
      claim(e.id, "entity"); byId[e.id] = e
      if (!str(e.label, 12)) bad(`entity ${e.id}: label ≤ 12 characters`)
      if (!isId(e.kind)) bad(`entity ${e.id}: kind must be a short name`)
      if (!obj(e.vars) || !num(e.vars.x) || !num(e.vars.y) || Object.entries(e.vars).some(([k, v]) => !isId(k) || !num(v))) bad(`entity ${e.id}: vars = {x, y, ...} numbers`)
      if (!kinds.has(e.kind)) kinds.set(e.kind, [])
      kinds.get(e.kind).push(e)
    })
    const kindHue = {}, seq = ["teal", "slice-2", "slice-3", "slice-4", "slice-6", "slice-7"]
    ;[...kinds.keys()].forEach((k, i) => { claim(k, "kind"); kindHue[k] = PAL[seq[i % seq.length]] })
    for (const [k, es] of kinds) { const keys = Object.keys(es[0].vars || {}).sort().join(); if (es.some(e => Object.keys(e.vars || {}).sort().join() !== keys)) bad(`all entities of kind ${k} need the same vars`) }
    CH.forEach(c => claim(c.id, "channel")); MET.forEach(m => claim(m.id, "metric"))
    if (problems.length) return { play() {}, reset() {} }
    const vars = k => new Set(Object.keys(kinds.get(k)[0].vars))
    // runtime state
    const S = { t: 0, n: 0, p: {}, ents: [], kinds: new Map(), byId: {}, cnt: {}, msgs: [], met: {}, fx: [], running: false, acc: 0, scen: null, edge: new Map(), last: new Map() }
    const chanCounters = c => ["sent", "accepted", "lost", ...Object.keys(obj(c.checks) ? c.checks : {})]
    function scope(kind, msgKeys, withMetrics) {
      return {
        kinds: new Set(kinds.keys()), forKind: k => scope(k, msgKeys, withMetrics), list: k => S.kinds.get(k),
        resolve(n) {
          if (n === "t") return () => S.t
          if (n === "dt") return () => dt
          if (P.some(p => p.id === n)) return () => S.p[n]
          if (withMetrics && MET.some(m => m.id === n)) return () => S.met[n].now
          const [a, b] = n.split(".")
          if (b === undefined) return kind && vars(kind).has(n) ? c => c.self.v[n] : null
          if (a === "msg") return msgKeys && msgKeys.has(b) ? c => c.msg[b] : null
          if (byId[a]) return b in byId[a].vars ? () => S.byId[a].v[b] : null
          const ch = CH.find(c => c.id === a)
          if (ch) return chanCounters(ch).includes(b) ? () => S.cnt[a][b] : null
          if (withMetrics && MET.some(m => m.id === a) && (b === "max" || b === "min")) return () => S.met[a][b]
          return null
        }
      }
    }
    const comp = (src, sc, where) => { try { return compile(src, sc) } catch (e) { bad(`${where}: ${e.message}`); return () => 0 } }
    const G = scope(null, null, true)
    const rules = {}
    for (const k of kinds.keys()) rules[k] = []
    for (const [k, set] of Object.entries(obj(spec.rules) ? spec.rules : {})) {
      if (!kinds.has(k) || !obj(set)) { bad(`rules: "${k}" is not a kind`); continue }
      for (const [v, ex] of Object.entries(set)) { if (!vars(k).has(v)) bad(`rules.${k}: "${v}" is not a declared var of ${k}`); rules[k].push([v, comp(ex, scope(k), `rules.${k}.${v}`)]) }
    }
    const ends = (x, where) => byId[x] ? [x] : kinds.has(x) ? kinds.get(x).map(e => e.id) : (bad(`${where}: "${x}" is neither an entity nor a kind`), [])
    const chans = CH.map(c => {
      const from = ends(c.from, `channel ${c.id} from`), to = ends(c.to, `channel ${c.id} to`)
      const fk = byId[from[0]]?.kind, tk = byId[to[0]]?.kind
      if (new Set(to.map(id => byId[id].kind)).size > 1 || new Set(from.map(id => byId[id].kind)).size > 1) bad(`channel ${c.id}: from and to must each be one kind`)
      if (!str(c.label, 24)) bad(`channel ${c.id}: label ≤ 24`)
      const carry = obj(c.carry) ? c.carry : {}, checks = obj(c.checks) ? c.checks : {}, accept = obj(c.accept) ? c.accept : {}
      for (const k of Object.keys(checks)) if (!isId(k) || ["sent", "accepted", "lost"].includes(k)) bad(`channel ${c.id}: check name "${k}" not allowed`)
      const keys = new Set([...Object.keys(carry), "age", "sent"]), rs = fk && tk ? scope(tk, keys) : G, ss = fk ? scope(fk) : G
      for (const v of Object.keys(accept)) if (tk && !vars(tk).has(v)) bad(`channel ${c.id} accept: "${v}" is not a var of ${tk}`)
      return { id: c.id, label: c.label, color: hueOf(c.hue, PAL.teal), from, to, every: comp(c.every ?? 0.2, ss, `channel ${c.id} every`), delay: comp(c.delay ?? 0, ss, `channel ${c.id} delay`), loss: comp(c.loss ?? 0, ss, `channel ${c.id} loss`),
        carry: Object.entries(carry).map(([k, ex]) => [k, comp(ex, ss, `channel ${c.id} carry.${k}`)]), checks: Object.entries(checks).map(([k, ex]) => [k, comp(ex, rs, `channel ${c.id} checks.${k}`)]),
        accept: Object.entries(accept).map(([k, ex]) => [k, comp(ex, rs, `channel ${c.id} accept.${k}`)]) }
    })
    if (MET.length < 1 || MET.length > 3) bad("metrics: 1–3")
    const mets = MET.map(m => { if (!str(m.label, 24) || (m.unit !== undefined && !str(m.unit, 6)) || (m.limit !== undefined && !num(m.limit)) || (m.max !== undefined && !(num(m.max) && m.max > 0)) || (m.chart !== undefined && typeof m.chart !== "boolean")) bad(`metric ${m.id}: label ≤ 24, unit ≤ 6, numeric limit/max, chart true/false`)
      return { ...m, color: hueOf(m.hue, PAL.teal), f: comp(m.expr, scope(null), `metric ${m.id}`) } })
    const sayParts = (text, sc, where) => str(text, 140) ? text.split(/(\{[^}]*\})/).map(s => s[0] === "{" ? (s === "{label}" ? c => c.self ? c.self.label : "" : (f => c => fmt(f(c)))(comp(s.slice(1, -1), sc, where))) : () => s) : (bad(`${where}: say must be 1–140 characters`), [])
    const logs = LOGR.map((l, i) => { const sc = l.each === undefined ? G : kinds.has(l.each) ? scope(l.each, null, true) : (bad(`log ${i + 1}: each must be a kind`), G)
      return { each: l.each, when: comp(l.when, sc, `log ${i + 1} when`), say: sayParts(l.say, sc, `log ${i + 1}`) } })
    const invs = INV.map((v, i) => ({ f: comp(v.expr, G, `invariant ${i + 1}`), expr: v.expr, say: str(v.say, 140) ? v.say : (bad(`invariant ${i + 1}: say ≤ 140`), "") }))
    const scenAsserts = {}
    scen.forEach(s => {
      if (!num(s.run) || s.run < 0.5 || s.run > 9) bad(`scenario ${s.id}: run must be 0.5–9 seconds`)
      for (const [k, v] of Object.entries(obj(s.set) ? s.set : {})) { const p = P.find(q => q.id === k); if (!p || !num(v) || v < p.min || v > p.max) bad(`scenario ${s.id}: set ${k}=${v} is not a param value in range`) }
      const as = arr(s.assert).map(a => typeof a === "string" ? { expr: a } : a)
      if (!as.length) bad(`scenario ${s.id}: no assert, so its outcome cannot be checked`)
      scenAsserts[s.id] = as.map((a, i) => ({ ...a, f: comp(a.expr, G, `scenario ${s.id} assert ${i + 1}`) }))
    })
    // sliders
    const paramsEl = root.querySelector(".params")
    paramsEl.innerHTML = P.map(p => `<div class="param"><label for="p-${p.id}">${esc(p.label)}<output id="o-${p.id}"></output></label><input id="p-${p.id}" type="range" min="${p.min}" max="${p.max}" step="${p.step}" value="${p.value}"></div>`).join("")
    const showP = id => { const p = P.find(q => q.id === id); root.querySelector("#o-" + id).textContent = `${fmt(S.p[id])}${p.unit ? " " + p.unit : ""}`; root.querySelector("#p-" + id).value = S.p[id] }
    for (const p of P) root.querySelector("#p-" + p.id).oninput = e => {
      if (fatal) return
      S.p[p.id] = +e.target.value; showP(p.id)
      if (dead) { const keep = { ...S.p }; reset(); Object.assign(S.p, keep); P.forEach(q => showP(q.id)) }
      if (S.scen || current) { S.scen = null; current = null; press(""); delete html.dataset.result; say(`You changed ${p.label.toLowerCase()}: exploring freely, nothing is checked now.`) }
      S.running = true; pauseBtn.textContent = "pause"
    }
    const pauseBtn = root.querySelector("[data-pause]")
    pauseBtn.onclick = () => { if (dead || fatal) return; S.running = !S.running; pauseBtn.textContent = S.running ? "pause" : "run" }
    // field geometry
    const fw = 420, fh = Math.round(Math.min(300, fw * F.h / F.w)), k = Math.min(fw / F.w, fh / F.h), FW = Math.round(F.w * k), FH = Math.round(F.h * k)
    const fail = m => { throw new Error(m) }
    function reset() {
      run++; dead = false; S.t = 0; S.n = 0; S.acc = 0; S.msgs = []; S.fx = []; S.scen = null; S.edge = new Map(); S.last = new Map()
      let seed = (num(spec.seed) ? spec.seed : 1) >>> 0
      rng = () => { seed = (seed + 0x6D2B79F5) >>> 0; let t = seed; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
      if (!current) for (const p of P) S.p[p.id] = p.value
      S.ents = E.map(e => ({ id: e.id, label: e.label, kind: e.kind, v: { ...e.vars }, color: e.hue ? PAL[e.hue] : kindHue[e.kind], trail: [], ang: -Math.PI / 2 }))
      S.byId = Object.fromEntries(S.ents.map(e => [e.id, e])); S.kinds = new Map([...kinds.keys()].map(k => [k, S.ents.filter(e => e.kind === k)]))
      for (const c of chans) { S.cnt[c.id] = Object.fromEntries(chanCounters(CH.find(x => x.id === c.id)).map(n => [n, 0])); c.next = new Map(c.from.map(id => [id, 0])) }
      for (const m of mets) S.met[m.id] = { now: 0, max: -Infinity, min: Infinity, hist: [] }
      P.forEach(p => showP(p.id)); staticField(); logEl.innerHTML = ""; delete html.dataset.result
      S.running = true; pauseBtn.textContent = "pause"
      if (!current) say("Running live with the settings on the left. Pick a scenario to check one claim, or move a slider to explore.")
      draw()
    }
    function staticField() {
      setSize(stage, FW, FH); stage.replaceChildren()
      const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(s => F.w / s <= 12) || 1000
      for (let x = step; x < F.w; x += step) svgEl("line", { x1: x * k, x2: x * k, y1: 0, y2: FH, stroke: C.track }, stage)
      for (let y = step; y < F.h; y += step) svgEl("line", { y1: y * k, y2: y * k, x1: 0, x2: FW, stroke: C.track }, stage)
      svgEl("text", { x: FW - 6, y: FH - 6, "text-anchor": "end", fill: C.dim, "font-size": 10 }, stage).textContent = `grid ${step}${F.unit ? " " + F.unit : ""}`
      S.layer = svgEl("g", {}, stage)
    }
    const evalTo = (f, c, what) => { const v = f(c); if (!num(v)) fail(`${what} gave ${v} at t=${fmt(S.t)} s`); return v }
    function tick() {
      S.n++; S.t = S.n * dt
      for (const m of S.msgs) if (!m.done && S.t >= m.arrive) deliver(m)
      S.msgs = S.msgs.filter(m => !m.done)
      S.fx = S.fx.filter(f => S.t - f.t < 0.4)
      for (const c of chans) for (const fid of c.from) {
        if (S.t < c.next.get(fid)) continue
        const self = S.byId[fid], ctx = { self }
        const ev = evalTo(c.every, ctx, `channel ${c.id} every`)
        if (ev <= 0) fail(`channel ${c.id}: every must be > 0`)
        c.next.set(fid, S.t + ev)
        const vals = Object.fromEntries(c.carry.map(([n, f]) => [n, evalTo(f, ctx, `channel ${c.id} carry.${n}`)]))
        for (const tid of c.to) {
          if (tid === fid) continue
          const d = evalTo(c.delay, ctx, `channel ${c.id} delay`), loss = evalTo(c.loss, ctx, `channel ${c.id} loss`)
          if (d < 0 || loss < 0 || loss > 1) fail(`channel ${c.id}: delay must be ≥ 0 s and loss 0–1 (got ${fmt(d)}, ${fmt(loss)})`)
          const lost = rng() < loss
          S.cnt[c.id].sent++
          S.msgs.push({ c, from: [self.v.x, self.v.y], to: S.byId[tid], sent: S.t, arrive: S.t + (lost ? d / 2 : d), lost, vals })
        }
      }
      if (S.msgs.length > 600) fail("more than 600 messages in flight; send less often")
      for (const e of S.ents) {
        e.px = e.v.x; e.py = e.v.y
        for (const [v, f] of rules[e.kind]) e.v[v] = evalTo(f, { self: e }, `rule ${e.kind}.${v} for ${e.id}`)
        if (e.v.x < 0 || e.v.y < 0 || e.v.x > F.w || e.v.y > F.h) fail(`${e.label} left the field at t=${fmt(S.t)} s (x=${fmt(e.v.x)}, y=${fmt(e.v.y)}); keep positions inside with clamp()`)
        if (Math.hypot(e.v.x - e.px, e.v.y - e.py) > 1e-9) e.ang = Math.atan2(e.v.y - e.py, e.v.x - e.px)
        e.trail.push([e.v.x, e.v.y]); if (e.trail.length > 1.5 / dt) e.trail.shift()
      }
      for (const m of mets) {
        const s = S.met[m.id], v = evalTo(m.f, {}, `metric ${m.id}`)
        s.now = v; s.max = Math.max(s.max, v); s.min = Math.min(s.min, v); s.hist.push([S.t, v])
        if (s.hist.length && s.hist[0][0] < S.t - 10) s.hist.shift()
      }
      for (const [i, l] of logs.entries()) for (const self of l.each ? S.kinds.get(l.each) : [null]) {
        const key = i + ":" + (self ? self.id : ""), on = !!evalTo(l.when, { self }, `log ${i + 1}`), was = S.edge.get(key)
        S.edge.set(key, on)
        if (on && !was && !(S.t - (S.last.get(key) ?? -9) < 1)) { S.last.set(key, S.t); say(`${fmt(S.t)} s · ` + l.say.map(f => f({ self })).join("")) }
      }
      for (const v of invs) if (!v.f({})) fail(`an invariant broke at t=${fmt(S.t)} s: ${v.say} (${v.expr})`)
    }
    function deliver(m) {
      m.done = true
      const cn = S.cnt[m.c.id], at = [m.to.v.x, m.to.v.y]
      if (m.lost) { cn.lost++; const k2 = 0.5; S.fx.push({ t: S.t, kind: "lost", x: m.from[0] + (at[0] - m.from[0]) * k2, y: m.from[1] + (at[1] - m.from[1]) * k2 }); return }
      const ctx = { self: m.to, msg: { ...m.vals, age: S.t - m.sent, sent: m.sent } }
      for (const [name, f] of m.c.checks) if (!f(ctx)) { cn[name]++; S.fx.push({ t: S.t, kind: "rejected", x: at[0], y: at[1] }); return }
      cn.accepted++
      for (const [v, f] of m.c.accept) m.to.v[v] = evalTo(f, ctx, `channel ${m.c.id} accept.${v}`)
      S.fx.push({ t: S.t, kind: "ok", x: at[0], y: at[1], color: m.c.color })
    }
    function draw() {
      let s = ""
      for (const e of S.ents) if (e.trail.length > 1) s += `<polyline points="${e.trail.map(([x, y]) => `${(x * k).toFixed(1)},${(y * k).toFixed(1)}`).join(" ")}" fill="none" stroke="${e.color}" stroke-opacity=".28" stroke-width="1.5"/>`
      for (const g of ghosts) for (const e of S.kinds.get(g.kind)) {
        const x = g.x({ self: e }) * k, y = g.y({ self: e }) * k
        if (num(x) && num(y)) s += `<line x1="${e.v.x * k}" y1="${e.v.y * k}" x2="${x}" y2="${y}" stroke="${e.color}" stroke-opacity=".45" stroke-dasharray="2 3"/><circle cx="${x}" cy="${y}" r="5" fill="none" stroke="${e.color}" stroke-opacity=".8" stroke-dasharray="2 2"/>`
      }
      for (const m of S.msgs) {
        const q = Math.min(1, (S.t - m.sent) / Math.max(1e-6, m.lost ? (m.arrive - m.sent) * 2 : m.arrive - m.sent))
        s += `<circle cx="${(m.from[0] + (m.to.v.x - m.from[0]) * q) * k}" cy="${(m.from[1] + (m.to.v.y - m.from[1]) * q) * k}" r="3" fill="${m.c.color}" fill-opacity="${m.lost ? 0.45 : 0.95}"/>`
      }
      for (const f of S.fx) {
        const a = 1 - (S.t - f.t) / 0.4, x = f.x * k, y = f.y * k
        s += f.kind === "lost" ? `<path d="M${x - 4},${y - 4}L${x + 4},${y + 4}M${x + 4},${y - 4}L${x - 4},${y + 4}" stroke="${C.dim}" stroke-width="1.5" opacity="${a}"/>`
          : `<circle cx="${x}" cy="${y}" r="${f.kind === "ok" ? 9 : 12}" fill="none" stroke="${f.kind === "ok" ? f.color : PAL.down}" stroke-width="${f.kind === "ok" ? 1.2 : 2}" opacity="${a}"/>`
      }
      for (const e of S.ents) {
        const x = e.v.x * k, y = e.v.y * k, lw = tw(e.label, 10.5, 600), lx = Math.min(FW - lw - 3, x + 9), ly = y - 9 < 12 ? y + 19 : y - 9
        s += `<g transform="translate(${x.toFixed(1)},${y.toFixed(1)}) rotate(${(e.ang * 180 / Math.PI).toFixed(1)})"><path d="M8,0 L-6,-5.5 L-3,0 L-6,5.5 z" fill="${e.color}" stroke="${C.bg}" stroke-width="1"/></g>`
        s += `<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" fill="${C.fg}" font-size="10.5" font-weight="600" stroke="${C.card}" stroke-width="3" paint-order="stroke">${esc(e.label)}</text>`
      }
      S.layer.innerHTML = s
      const kindsLine = [...kinds.keys()].map(kd => `<span><span class="k" style="background:${kindHue[kd]}"></span>${esc(spec.kinds?.[kd] ?? kd)}</span>`).join(" &nbsp;")
      stats.innerHTML = `<div>t = <b>${S.t.toFixed(1)} s</b> &nbsp;${kindsLine}${ghosts.map(g => ` &nbsp;<span style="color:${C.dim}">◌ ${esc(g.label)}</span>`).join("")}</div>`
        + chans.map(c => `<div><span class="k" style="background:${c.color}"></span>${esc(c.label)}: ${Object.entries(S.cnt[c.id]).map(([n, v]) => `${esc(n)} <b>${v}</b>`).join(" · ")}</div>`).join("")
        + mets.map(m => `<div><span class="k" style="background:${m.color}"></span>${esc(m.label)} <b>${fmt(S.met[m.id].now)}${m.unit ? " " + esc(m.unit) : ""}</b> (peak ${fmt(Math.max(0, S.met[m.id].max))})</div>`).join("")
      chart()
    }
    const chartEl = root.querySelector(".chart")
    function chart() {
      const w = 352, h = 176, x0 = 36, x1 = w - 10, y0 = h - 22, y1 = 26, t1 = Math.max(S.t, 10), tA = t1 - 10
      const shown = mets.filter(m => m.chart !== false), top = Math.max(0, ...shown.map(m => m.max ?? Math.max(m.limit ?? 0, ...S.met[m.id].hist.map(p => p[1])))) * (shown.some(m => m.max) ? 1 : 1.1) || 1
      const mag = 10 ** Math.floor(Math.log10(Math.max(top, 1e-6))), ymax = shown.find(m => m.max)?.max ?? [1, 2, 5, 10].map(q => q * mag).find(q => q >= top)
      const X = t => x0 + (t - tA) / 10 * (x1 - x0), Y = v => y0 - Math.max(0, Math.min(1, v / ymax)) * (y0 - y1)
      let s = shown.map((m, i) => `<text x="${x0 + i * 150}" y="14" fill="${m.color}" font-size="11" font-weight="600">${esc(m.label)}${m.unit ? ` (${esc(m.unit)})` : ""}</text>`).join("")
      for (const q of [0, 0.5, 1]) s += `<line x1="${x0}" x2="${x1}" y1="${Y(q * ymax)}" y2="${Y(q * ymax)}" stroke="${C.track}"/><text x="${x0 - 5}" y="${Y(q * ymax) + 4}" text-anchor="end" fill="${C.dim}" font-size="10">${fmt(q * ymax)}</text>`
      s += `<text x="${x0}" y="${h - 6}" fill="${C.dim}" font-size="10">${fmt(tA)} s</text><text x="${x1}" y="${h - 6}" text-anchor="end" fill="${C.dim}" font-size="10">${fmt(t1)} s</text>`
      for (const m of shown) {
        if (m.limit !== undefined) s += `<line x1="${x0}" x2="${x1}" y1="${Y(m.limit)}" y2="${Y(m.limit)}" stroke="${PAL.warn}" stroke-dasharray="4 3"/><text x="${x1 - 2}" y="${Y(m.limit) - 4}" text-anchor="end" fill="${PAL.warn}" font-size="10">limit ${fmt(m.limit)}</text>`
        const pts = S.met[m.id].hist.filter((_, i, a) => i % 2 === 0 || i === a.length - 1)
        if (pts.length > 1) s += `<polyline points="${pts.map(([t, v]) => `${X(t).toFixed(1)},${Y(v).toFixed(1)}`).join(" ")}" fill="none" stroke="${m.color}" stroke-width="1.8"/>`
      }
      chartEl.innerHTML = s
    }
    const ghosts = arr(spec.ghosts).map((g, i) => kinds.has(g.kind) && str(g.label, 40) ? { kind: g.kind, label: g.label, x: comp(g.x, scope(g.kind), `ghost ${i + 1} x`), y: comp(g.y, scope(g.kind), `ghost ${i + 1} y`) } : (bad(`ghost ${i + 1}: needs a kind and a label ≤ 40`), null)).filter(Boolean)
    if (spec.kinds !== undefined && (!obj(spec.kinds) || Object.entries(spec.kinds).some(([kd, l]) => !kinds.has(kd) || !str(l, 20)))) bad("kinds: {kind: legend label ≤ 20}")
    function finish() {
      const s = S.scen; S.running = false; S.scen = null; pauseBtn.textContent = "run"
      for (const a of scenAsserts[s.id]) { const v = a.f({}); if (!v) return unavailable(`after ${s.run} s, ${a.say ? `"${a.say}" is not true` : "a check failed"} (${a.expr} is false), so the run does not show what ${s.entry} says`) }
      say("Outcome: " + s.expect, "out"); html.dataset.result = "pass"
    }
    let lastNow = performance.now()
    function frame(now) {
      const real = Math.min(0.1, (now - lastNow) / 1000); lastNow = now
      if (S.running && !dead && !fatal) {
        S.acc += real * speed
        try {
          for (let n = 0; S.acc >= dt && n < 400; n++) { tick(); S.acc -= dt; if (S.scen && S.t >= S.scen.run - 1e-9) { draw(); finish(); break } }
          if (!dead) draw()
        } catch (e) { unavailable(e.message) }
      }
      requestAnimationFrame(frame)
    }
    requestAnimationFrame(frame)
    function play(s) {
      for (const p of P) S.p[p.id] = s.set && k_in(s.set, p.id) ? s.set[p.id] : p.value
      reset(); S.scen = s
      say(`${s.label} (${s.entry}): ${P.map(p => `${p.label.toLowerCase()} ${fmt(S.p[p.id])}${p.unit ? " " + p.unit : ""}`).join(", ")}; running ${s.run} s.`)
    }
    const k_in = (o, key) => Object.prototype.hasOwnProperty.call(o, key)
    return { play, reset: () => { current = null; reset() } }
  }
})()
