"""Self-contained interactive HTML report.

Three views over one analysis, switched in the header:

* **Map** - the module graph, force-directed, with a detail panel.
* **Findings** - what the printed report says, made navigable: circular
  imports, the most depended-on modules, functions with no static caller,
  and entry points.
* **Explain** - the shortest call chain from an entry point to a function,
  the same answer ``codecarto explain`` gives, resolved in the page.

The layout, pan and zoom, and the call-chain search are implemented in plain
JavaScript embedded alongside the analysis JSON, with no external requests.
The resulting file can be opened directly, committed, or hosted as a static
page.

Explain works here because :func:`report.to_dict` carries ``call_edges`` and
``functions``; the breadth-first search below is the same one
:func:`analyzer.explain_path` runs, over the same graph.
"""

from __future__ import annotations

import json
from html import escape

from .analyzer import AnalysisResult
from .report import to_dict

_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CodeCartographer: __TITLE__</title>
<style>
  :root {
    --bg: #0d1117; --panel: #161b22; --border: #30363d; --soft: #21262d;
    --text: #e6edf3; --dim: #8b949e; --faint: #6e7681;
    --accent: #58a6ff; --entry: #e3b341; --cycle: #f85149; --ok: #3fb950;
    --mono: ui-monospace, "JetBrains Mono", "Cascadia Mono", Consolas, monospace;
  }
  * { box-sizing: border-box; margin: 0; }
  body { background: var(--bg); color: var(--text); font: 14px/1.5 -apple-system, "Segoe UI", Roboto, sans-serif; height: 100vh; display: flex; flex-direction: column; overflow: hidden; }

  header { padding: 10px 16px; border-bottom: 1px solid var(--border); display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
  header h1 { font-size: 15px; font-weight: 600; white-space: nowrap; }
  header h1 span { color: var(--accent); }
  .stat { color: var(--dim); font-size: 12px; white-space: nowrap; }
  .stat b { color: var(--text); }
  .stat.warn b { color: var(--cycle); }
  .stat.good b { color: var(--ok); }

  #tabs { display: flex; gap: 6px; margin-left: auto; }
  #tabs button { font: inherit; font-size: 12px; color: var(--dim); background: transparent;
    border: 1px solid var(--border); border-radius: 6px; padding: 4px 12px; cursor: pointer; }
  #tabs button:hover { color: var(--text); }
  #tabs button[aria-selected="true"] { background: var(--panel); color: var(--text); border-color: var(--accent); }
  #search { background: var(--panel); border: 1px solid var(--border); color: var(--text);
    padding: 5px 10px; border-radius: 6px; width: 190px; font: inherit; font-size: 12.5px; }
  #search::placeholder { color: var(--faint); }

  main { flex: 1; min-height: 0; display: flex; }
  .view { display: none; flex: 1; min-height: 0; min-width: 0; }
  .view.active { display: flex; }

  /* ---- map ---- */
  #canvas-wrap { flex: 1; position: relative; min-width: 0; }
  canvas { position: absolute; inset: 0; cursor: grab; }
  #panel { width: 320px; flex: none; border-left: 1px solid var(--border); background: var(--panel); overflow-y: auto; padding: 14px; }
  #panel h2 { font-size: 14px; color: var(--accent); word-break: break-all; }
  #panel h3 { font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--dim); margin: 15px 0 4px; }
  #panel .file { color: var(--dim); font-size: 12px; word-break: break-all; font-family: var(--mono); }
  #panel ul { list-style: none; }
  #panel li { padding: 1px 0; font-size: 12.5px; word-break: break-all; }
  #panel li a { color: var(--text); text-decoration: none; cursor: pointer; }
  #panel li a:hover { color: var(--accent); }
  .badge { display: inline-block; font-size: 10px; padding: 1px 8px; border-radius: 10px; margin: 2px 3px 2px 0; }
  .badge.entry { background: #3a2e10; color: var(--entry); }
  .badge.cycle { background: #3d1516; color: var(--cycle); }
  .badge.pkg { background: #1a2a3a; color: var(--accent); }
  .hint { color: var(--dim); font-size: 12px; }
  .legend { position: absolute; left: 12px; bottom: 12px; background: rgba(22,27,34,.92);
    border: 1px solid var(--border); border-radius: 8px; padding: 9px 13px; font-size: 12px; color: var(--dim); }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }

  /* ---- findings ---- */
  #view-findings { overflow-y: auto; }
  .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
    gap: 34px; padding: 26px 30px 44px; width: 100%; align-content: start; }
  .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
  .kicker { font-family: var(--mono); font-size: 10.5px; letter-spacing: .12em;
    text-transform: uppercase; color: var(--dim); }
  .kicker.bad { color: var(--cycle); }
  .kicker.warn { color: var(--entry); }
  .kicker.good { color: var(--ok); }
  .note { font-size: 12.5px; line-height: 1.6; color: var(--dim); }
  .cyc { background: var(--panel); border-left: 2px solid var(--cycle); border-radius: 0 8px 8px 0;
    padding: 13px 16px; display: flex; flex-direction: column; gap: 6px; }
  .cyc code { font-family: var(--mono); font-size: 12.5px; color: var(--text); word-break: break-all; cursor: pointer; }
  .cyc code:hover { color: var(--accent); }
  .cyc small { font-family: var(--mono); font-size: 11px; color: var(--dim); }
  .bar { display: flex; align-items: center; gap: 12px; }
  .bar .nm { font-family: var(--mono); font-size: 12px; width: 42%; min-width: 0; overflow: hidden;
    text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
  .bar .nm:hover { color: var(--accent); }
  .bar .track { flex: 1; height: 8px; background: var(--panel); border-radius: 2px; overflow: hidden; }
  .bar .fill { height: 100%; background: var(--accent); border-radius: 2px; }
  .bar .n { font-family: var(--mono); font-size: 11.5px; color: var(--dim); width: 28px; text-align: right; }
  .rows { display: flex; flex-direction: column; gap: 1px; background: var(--soft);
    border: 1px solid var(--soft); border-radius: 8px; overflow: hidden; }
  .rows div { background: var(--bg); padding: 10px 14px; display: flex; align-items: baseline; gap: 12px; }
  .rows .fn { font-family: var(--mono); font-size: 12.5px; flex: 1; word-break: break-all; }
  .rows .loc { font-family: var(--mono); font-size: 11px; color: var(--faint); white-space: nowrap; }
  .chips { display: flex; flex-wrap: wrap; gap: 7px; }
  .chip { font-family: var(--mono); font-size: 11.5px; padding: 4px 10px; border-radius: 10px;
    background: #3a2e10; color: var(--entry); cursor: pointer; }
  .chip:hover { background: #4a3a14; }
  .empty { color: var(--ok); font-size: 13.5px; }

  /* ---- explain ---- */
  #view-explain { overflow-y: auto; justify-content: center; }
  .explain-wrap { width: 100%; max-width: 860px; padding: 34px 30px 60px; display: flex; flex-direction: column; gap: 18px; }
  .ask { display: flex; gap: 10px; }
  .ask input { flex: 1; background: var(--panel); border: 1px solid var(--border); color: var(--text);
    padding: 10px 14px; border-radius: 6px; font: inherit; font-family: var(--mono); font-size: 13px; }
  .ask button { font: inherit; font-size: 13.5px; font-weight: 600; background: var(--accent);
    color: #08121f; border: 0; border-radius: 6px; padding: 10px 20px; cursor: pointer; }
  .chain { display: flex; flex-direction: column; background: var(--panel);
    border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
  .chain .head { padding: 12px 18px; border-bottom: 1px solid var(--border);
    display: flex; gap: 12px; align-items: baseline; font-family: var(--mono); font-size: 12px; color: var(--dim); }
  .chain .head b { color: var(--text); font-weight: 500; font-size: 13px; }
  .chain .head .far { margin-left: auto; font-size: 11.5px; color: var(--faint); }
  .chain .body { padding: 22px 26px; }
  .hop { display: flex; align-items: baseline; gap: 14px; padding: 11px 0; }
  .hop .arrow { color: var(--faint); font-family: var(--mono); }
  .hop .nm { font-family: var(--mono); font-size: 13.5px; flex: 1; word-break: break-all; }
  .hop .loc { font-family: var(--mono); font-size: 11.5px; color: var(--faint); white-space: nowrap; }
  .hop.indent { border-left: 1px solid var(--border); padding-left: 30px; }
  .hop.dest { background: linear-gradient(90deg, rgba(88,166,255,.10), transparent); border-radius: 0 6px 6px 0; }
  .hop.dest .nm, .hop.dest .arrow { color: var(--accent); }
  .tag { font-family: var(--mono); font-size: 11.5px; padding: 3px 9px; border-radius: 10px;
    background: #3a2e10; color: var(--entry); }
  .err { background: var(--panel); border: 1px solid var(--border); border-left: 2px solid var(--entry);
    border-radius: 0 10px 10px 0; padding: 18px 22px; display: flex; flex-direction: column; gap: 8px; }
  .err b { font-size: 13.5px; }
  .cands { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
  .cands span { font-family: var(--mono); font-size: 11.5px; padding: 3px 9px; border-radius: 5px;
    background: var(--soft); color: var(--text); cursor: pointer; }
  .cands span:hover { color: var(--accent); }
</style>
</head>
<body>
<header>
  <h1><span>CodeCartographer</span> &middot; __TITLE__</h1>
  <span class="stat"><b id="s-mod"></b> modules</span>
  <span class="stat"><b id="s-loc"></b> LOC</span>
  <span class="stat"><b id="s-fn"></b> functions</span>
  <span class="stat" id="s-cyc-wrap"><b id="s-cyc"></b> circular imports</span>
  <span class="stat"><b id="s-ep"></b> entry points</span>
  <span class="stat"><b id="s-res"></b> calls resolved</span>
  <div id="tabs" role="tablist">
    <button data-view="map" aria-selected="true">Map</button>
    <button data-view="findings" aria-selected="false">Findings</button>
    <button data-view="explain" aria-selected="false">Explain</button>
    <input id="search" placeholder="Search modules" autocomplete="off">
  </div>
</header>
<main>
  <section class="view active" id="view-map">
    <div id="canvas-wrap">
      <canvas id="c"></canvas>
      <div class="legend">
        <div><span class="dot" style="background:#e3b341"></span>entry point</div>
        <div><span class="dot" style="background:#f85149"></span>in an import cycle</div>
        <div><span class="dot" style="background:#58a6ff"></span>module &nbsp;<span class="hint">(size = imported-by count)</span></div>
        <div class="hint" style="margin-top:4px">drag to pan, scroll to zoom, click a node for detail</div>
      </div>
    </div>
    <aside id="panel"><p class="hint">Click a module to inspect it.</p></aside>
  </section>

  <section class="view" id="view-findings">
    <div class="cols">
      <div class="col">
        <span class="kicker bad" id="f-cyc-kicker"></span>
        <div id="f-cycles"></div>
        <span class="kicker" style="margin-top:14px">Most depended-on</span>
        <div id="f-hot" style="display:flex;flex-direction:column;gap:9px"></div>
      </div>
      <div class="col">
        <span class="kicker warn" id="f-unused-kicker"></span>
        <p class="note" id="f-unused-note"></p>
        <div id="f-unused"></div>
        <span class="kicker" style="margin-top:14px" id="f-entry-kicker"></span>
        <div class="chips" id="f-entries"></div>
      </div>
    </div>
  </section>

  <section class="view" id="view-explain">
    <div class="explain-wrap">
      <div>
        <h2 style="font-size:15px;font-weight:600;margin-bottom:6px">How does execution reach a function?</h2>
        <p class="note">The shortest call chain from an entry point, over the statically resolved
        call graph. A bare name works when exactly one function matches it; otherwise give
        <code style="font-family:var(--mono)">module::name</code>.</p>
      </div>
      <div class="ask">
        <input id="ex-input" placeholder="function name, or module::name" autocomplete="off" spellcheck="false">
        <button id="ex-go">Explain</button>
      </div>
      <div id="ex-out"></div>
    </div>
  </section>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const DATA = JSON.parse(document.getElementById("data").textContent);
const TOP_LEVEL = "<module>";

function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// ---------- prepare graph ----------
const names = Object.keys(DATA.modules);
const idx = new Map(names.map((n, i) => [n, i]));
const cycleEdges = new Set();
for (const cyc of DATA.cycles) {
  for (let i = 0; i < cyc.length; i++) cycleEdges.add(cyc[i] + " " + cyc[(i + 1) % cyc.length]);
}
const edges = DATA.module_edges
  .filter(([a, b]) => idx.has(a) && idx.has(b))
  .map(([a, b]) => ({ s: idx.get(a), t: idx.get(b), cyc: cycleEdges.has(a + " " + b) }));
const entrySet = new Set(DATA.entry_points);
const nodes = names.map((n, i) => {
  const m = DATA.modules[n];
  const deg = m.imported_by.length;
  // Seed positions from a hash of the name so layouts are reproducible.
  let h = 2166136261;
  for (const ch of n) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); }
  const a = ((h >>> 8) % 6283) / 1000, r0 = 120 + ((h >>> 16) % 240);
  return {
    id: n, i, x: Math.cos(a) * r0, y: Math.sin(a) * r0, vx: 0, vy: 0,
    r: 6 + Math.sqrt(deg) * 3.5,
    entry: entrySet.has(n), cyc: m.in_cycle, deg,
  };
});
const adj = nodes.map(() => []);
for (const e of edges) { adj[e.s].push(e.t); adj[e.t].push(e.s); }

// ---------- stats header ----------
const S = DATA.summary;
document.getElementById("s-mod").textContent = S.modules;
document.getElementById("s-loc").textContent = S.loc.toLocaleString();
document.getElementById("s-fn").textContent = S.functions;
document.getElementById("s-cyc").textContent = S.cycles;
document.getElementById("s-cyc-wrap").classList.add(S.cycles > 0 ? "warn" : "good");
document.getElementById("s-ep").textContent = S.entry_points;
document.getElementById("s-res").textContent = S.call_resolution + "%";

// ---------- views ----------
const views = { map: document.getElementById("view-map"),
                findings: document.getElementById("view-findings"),
                explain: document.getElementById("view-explain") };
let currentView = "map";
function show(name) {
  currentView = name;
  for (const [k, el] of Object.entries(views)) el.classList.toggle("active", k === name);
  for (const b of document.querySelectorAll("#tabs button"))
    b.setAttribute("aria-selected", String(b.dataset.view === name));
  document.getElementById("search").style.display = name === "map" ? "" : "none";
  // The canvas has no size while hidden, so it is measured on the way back in.
  if (name === "map") { resize(); draw(); }
  if (name === "explain") document.getElementById("ex-input").focus();
}
for (const b of document.querySelectorAll("#tabs button"))
  b.addEventListener("click", () => show(b.dataset.view));

// ---------- canvas / camera ----------
const canvas = document.getElementById("c"), ctx = canvas.getContext("2d");
let W = 0, H = 0, dpr = window.devicePixelRatio || 1;
function resize() {
  const rect = canvas.parentElement.getBoundingClientRect();
  W = rect.width; H = rect.height;
  canvas.width = W * dpr; canvas.height = H * dpr;
}
window.addEventListener("resize", () => { resize(); if (!running) draw(); }); resize();
const cam = { x: 0, y: 0, k: Math.min(1, 520 / Math.max(300, Math.sqrt(nodes.length) * 90)) };
const toScreen = (x, y) => [(x - cam.x) * cam.k + W / 2, (y - cam.y) * cam.k + H / 2];
const toWorld = (px, py) => [(px - W / 2) / cam.k + cam.x, (py - H / 2) / cam.k + cam.y];

// ---------- force simulation ----------
let alpha = 1, selected = null, hovered = null, query = "";
let dragNode = null, panning = false, lastX = 0, lastY = 0, moved = false;
function tick() {
  const repulse = 2600, springLen = 95, springK = 0.035, gravity = 0.012;
  // Pairwise repulsion; acceptable up to several hundred nodes.
  for (let i = 0; i < nodes.length; i++) {
    const a = nodes[i];
    for (let j = i + 1; j < nodes.length; j++) {
      const b = nodes[j];
      let dx = a.x - b.x, dy = a.y - b.y;
      let d2 = dx * dx + dy * dy;
      if (d2 < 1) { d2 = 1; dx = (i % 2 ? 1 : -1); dy = 1; }
      if (d2 > 160000) continue;
      const f = repulse / d2;
      const d = Math.sqrt(d2);
      dx /= d; dy /= d;
      a.vx += dx * f; a.vy += dy * f;
      b.vx -= dx * f; b.vy -= dy * f;
    }
  }
  for (const e of edges) {
    const a = nodes[e.s], b = nodes[e.t];
    const dx = b.x - a.x, dy = b.y - a.y;
    const d = Math.sqrt(dx * dx + dy * dy) || 1;
    const f = (d - springLen) * springK;
    a.vx += (dx / d) * f; a.vy += (dy / d) * f;
    b.vx -= (dx / d) * f; b.vy -= (dy / d) * f;
  }
  for (const n of nodes) {
    n.vx -= n.x * gravity; n.vy -= n.y * gravity;
    if (n !== dragNode) {
      n.x += n.vx * alpha; n.y += n.vy * alpha;
    }
    n.vx *= 0.82; n.vy *= 0.82;
  }
  alpha *= 0.99;
}

// ---------- render ----------
function draw() {
  if (currentView !== "map" || !W || !H) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const neighbors = selected !== null ? new Set([selected, ...adj[selected]]) : null;

  for (const e of edges) {
    const a = nodes[e.s], b = nodes[e.t];
    const [ax, ay] = toScreen(a.x, a.y), [bx, by] = toScreen(b.x, b.y);
    const dim = neighbors && !(neighbors.has(e.s) && neighbors.has(e.t));
    ctx.strokeStyle = e.cyc ? (dim ? "rgba(248,81,73,.18)" : "rgba(248,81,73,.85)")
                            : (dim ? "rgba(139,148,158,.07)" : "rgba(139,148,158,.30)");
    ctx.lineWidth = e.cyc ? 1.8 : 1;
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    // arrowhead
    const dx = bx - ax, dy = by - ay, d = Math.sqrt(dx * dx + dy * dy) || 1;
    const ex = bx - (dx / d) * (b.r * cam.k + 4), ey = by - (dy / d) * (b.r * cam.k + 4);
    ctx.beginPath();
    ctx.moveTo(ex, ey);
    ctx.lineTo(ex - (dx / d) * 6 - (dy / d) * 3, ey - (dy / d) * 6 + (dx / d) * 3);
    ctx.lineTo(ex - (dx / d) * 6 + (dy / d) * 3, ey - (dy / d) * 6 - (dx / d) * 3);
    ctx.closePath();
    ctx.fillStyle = ctx.strokeStyle; ctx.fill();
  }

  const q = query.toLowerCase();
  for (const n of nodes) {
    const [x, y] = toScreen(n.x, n.y);
    const r = Math.max(3, n.r * cam.k);
    const dimmed = (neighbors && !neighbors.has(n.i)) || (q && !n.id.toLowerCase().includes(q));
    ctx.globalAlpha = dimmed ? 0.18 : 1;
    ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
    ctx.fillStyle = n.entry ? "#e3b341" : n.cyc ? "#f85149" : "#58a6ff";
    ctx.fill();
    if (n.i === selected || n.i === hovered) {
      ctx.strokeStyle = "#e6edf3"; ctx.lineWidth = 2; ctx.stroke();
    }
    const showLabel = !dimmed && (cam.k > 0.55 || n.i === selected || n.i === hovered || n.entry || n.cyc || (q && n.id.toLowerCase().includes(q)));
    if (showLabel) {
      ctx.fillStyle = dimmed ? "rgba(230,237,243,.3)" : "#e6edf3";
      ctx.font = `${n.i === selected ? "600 " : ""}11px -apple-system, "Segoe UI", sans-serif`;
      ctx.textAlign = "center";
      ctx.fillText(n.id, x, y - r - 5);
    }
    ctx.globalAlpha = 1;
  }
}
// The simulation halts once it cools rather than running indefinitely.
// Interaction restarts it through kick().
let running = false;
function loop() {
  tick(); draw();
  if (alpha > 0.02 || dragNode) requestAnimationFrame(loop);
  else { running = false; draw(); }
}
function kick(a) {
  alpha = Math.max(alpha, a);
  if (!running) { running = true; requestAnimationFrame(loop); }
}
kick(1);

// ---------- interaction ----------
function nodeAt(px, py) {
  const [wx, wy] = toWorld(px, py);
  for (let i = nodes.length - 1; i >= 0; i--) {
    const n = nodes[i], dx = wx - n.x, dy = wy - n.y;
    const hit = Math.max(6, n.r) / Math.min(cam.k, 1) * 1.2;
    if (dx * dx + dy * dy < hit * hit) return n;
  }
  return null;
}
canvas.addEventListener("mousedown", (ev) => {
  const n = nodeAt(ev.offsetX, ev.offsetY);
  moved = false; lastX = ev.offsetX; lastY = ev.offsetY;
  if (n) { dragNode = n; kick(0.3); } else { panning = true; canvas.style.cursor = "grabbing"; }
});
window.addEventListener("mousemove", (ev) => {
  if (currentView !== "map") return;
  const rect = canvas.getBoundingClientRect();
  const px = ev.clientX - rect.left, py = ev.clientY - rect.top;
  if (dragNode) {
    const [wx, wy] = toWorld(px, py);
    dragNode.x = wx; dragNode.y = wy; dragNode.vx = dragNode.vy = 0;
    kick(0.3); moved = true;
  } else if (panning) {
    cam.x -= (px - lastX) / cam.k; cam.y -= (py - lastY) / cam.k;
    lastX = px; lastY = py; moved = true;
    if (!running) draw();
  } else {
    const n = nodeAt(px, py);
    const was = hovered;
    hovered = n ? n.i : null;
    canvas.style.cursor = n ? "pointer" : "grab";
    if (hovered !== was && !running) draw();
  }
});
window.addEventListener("mouseup", () => {
  if (dragNode && !moved) select(dragNode.i);
  else if (panning && !moved) select(null);
  dragNode = null; panning = false; canvas.style.cursor = "grab";
});
canvas.addEventListener("wheel", (ev) => {
  ev.preventDefault();
  const factor = ev.deltaY < 0 ? 1.12 : 1 / 1.12;
  const [wx, wy] = toWorld(ev.offsetX, ev.offsetY);
  cam.k = Math.min(4, Math.max(0.08, cam.k * factor));
  const [nx, ny] = toWorld(ev.offsetX, ev.offsetY);
  cam.x += wx - nx; cam.y += wy - ny;
  if (!running) draw();
}, { passive: false });

document.getElementById("search").addEventListener("input", (ev) => {
  query = ev.target.value.trim();
  if (!running) draw();
});

// ---------- detail panel ----------
const panel = document.getElementById("panel");
function select(i) {
  selected = i;
  if (!running) requestAnimationFrame(draw);
  if (i === null) { panel.innerHTML = '<p class="hint">Click a module to inspect it.</p>'; return; }
  const n = nodes[i], m = DATA.modules[n.id];
  const link = (name) => `<li><a data-mod="${esc(name)}">${esc(name)}</a></li>`;
  const list = (arr, empty) => arr.length ? `<ul>${arr.map(link).join("")}</ul>` : `<p class="hint">${empty}</p>`;
  const badges = [
    n.entry ? '<span class="badge entry">entry point</span>' : "",
    m.in_cycle ? '<span class="badge cycle">in import cycle</span>' : "",
    m.is_package ? '<span class="badge pkg">package</span>' : "",
  ].join("");
  panel.innerHTML = `
    <h2>${esc(n.id)}</h2>
    <div class="file">${esc(m.file)} &middot; ${m.loc} LOC</div>
    <div style="margin-top:6px">${badges}</div>
    <h3>Imports (${m.imports.length})</h3>${list(m.imports, "none in this project")}
    <h3>Imported by (${m.imported_by.length})</h3>${list(m.imported_by, "none; leaf or entry point")}
    <h3>External deps (${m.external_imports.length})</h3>
    ${m.external_imports.length ? `<p class="hint">${m.external_imports.map(esc).join(", ")}</p>` : '<p class="hint">none detected</p>'}
    <h3>Functions (${m.functions.length})</h3>
    ${m.functions.length ? `<ul>${m.functions.map(f => `<li>${esc(f.qualname)} <span class="hint">:${f.line}</span></li>`).join("")}</ul>` : '<p class="hint">none</p>'}
    <h3>Classes (${m.classes.length})</h3>
    ${m.classes.length ? `<ul>${m.classes.map(c => `<li>${esc(c.name)} <span class="hint">:${c.line}</span></li>`).join("")}</ul>` : '<p class="hint">none</p>'}
  `;
  panel.querySelectorAll("a[data-mod]").forEach(a => a.addEventListener("click", () => {
    focusModule(a.dataset.mod);
  }));
}
function centerOn(n) { cam.x = n.x; cam.y = n.y; if (!running) draw(); }
function focusModule(name) {
  const j = idx.get(name);
  if (j === undefined) return;
  show("map");
  select(j); centerOn(nodes[j]);
}

// ---------- findings ----------
(function findings() {
  const cyc = document.getElementById("f-cycles");
  document.getElementById("f-cyc-kicker").textContent = `Circular imports · ${DATA.cycles.length}`;
  document.getElementById("f-cyc-kicker").className = DATA.cycles.length ? "kicker bad" : "kicker good";
  if (!DATA.cycles.length) {
    cyc.innerHTML = '<p class="empty">None. Every import runs in one direction.</p>';
  } else {
    cyc.style.display = "flex"; cyc.style.flexDirection = "column"; cyc.style.gap = "12px";
    cyc.innerHTML = DATA.cycles.map(c => {
      const chain = c.concat([c[0]]).map(m => `<span data-mod="${esc(m)}">${esc(m)}</span>`).join(" &rarr; ");
      return `<div class="cyc"><code>${chain}</code><small>${c.length} modules &middot; strongly connected component</small></div>`;
    }).join("");
    cyc.querySelectorAll("[data-mod]").forEach(s =>
      s.addEventListener("click", () => focusModule(s.dataset.mod)));
  }

  const hot = DATA.hotspots.filter(h => h.imported_by > 0).slice(0, 8);
  const top = hot.length ? hot[0].imported_by : 1;
  document.getElementById("f-hot").innerHTML = hot.length ? hot.map(h => `
    <div class="bar">
      <span class="nm" data-mod="${esc(h.module)}" title="${esc(h.module)}">${esc(h.module)}</span>
      <span class="track"><span class="fill" style="width:${Math.round(h.imported_by / top * 100)}%"></span></span>
      <span class="n">${h.imported_by}</span>
    </div>`).join("") : '<p class="hint">No module is imported by another.</p>';
  document.getElementById("f-hot").querySelectorAll("[data-mod]").forEach(s =>
    s.addEventListener("click", () => focusModule(s.dataset.mod)));

  const un = DATA.possibly_unused;
  // The "candidates, not dead code" caveat lives in the note below rather than
  // being tacked onto the heading, which read as two separators in a row.
  document.getElementById("f-unused-kicker").textContent = `No static callers · ${un.length}`;
  document.getElementById("f-unused-kicker").className = un.length ? "kicker warn" : "kicker good";
  document.getElementById("f-unused-note").textContent = un.length
    ? `Candidates to review, not dead code. Dynamic dispatch, getattr, and callers `
      + `outside the project are invisible to static analysis, and `
      + `${S.call_resolution}% of call sites resolved here.`
    : "Every function has at least one static caller.";
  document.getElementById("f-unused").innerHTML = un.length
    ? `<div class="rows">${un.map(u => {
        const name = u.function.includes("::") ? u.function.split("::")[1] : u.function;
        return `<div><span class="fn">${esc(name)}</span><span class="loc">${esc(u.file)}:${u.line}</span></div>`;
      }).join("")}</div>`
    : "";

  document.getElementById("f-entry-kicker").textContent = `Entry points · ${DATA.entry_points.length}`;
  const ents = document.getElementById("f-entries");
  ents.innerHTML = DATA.entry_points.length ? DATA.entry_points.map(m => {
    const why = DATA.modules[m] && DATA.modules[m].has_main_guard ? "__main__ guard" : "never imported";
    return `<span class="chip" data-mod="${esc(m)}">${esc(m)} &middot; ${why}</span>`;
  }).join("") : '<p class="hint">None detected.</p>';
  ents.querySelectorAll("[data-mod]").forEach(s =>
    s.addEventListener("click", () => focusModule(s.dataset.mod)));
})();

// ---------- explain ----------
// The report stores only a line number per node; the module and the qualname
// are the two halves of the id itself, split on the "::" that fn_id joins
// them with. Neither half can contain that separator.
const FN = {};
for (const [node, info] of Object.entries(DATA.functions || {})) {
  const cut = node.indexOf("::");
  FN[node] = { module: node.slice(0, cut), qualname: node.slice(cut + 2),
               line: info.line };
}
const callAdj = new Map();
for (const [a, b] of DATA.call_edges) {
  if (!callAdj.has(a)) callAdj.set(a, []);
  callAdj.get(a).push(b);
}
// Same resolution rule as analyzer._match_function: an exact node id wins,
// otherwise every function whose qualname or trailing name matches.
function matchFunction(target) {
  if (Object.prototype.hasOwnProperty.call(FN, target)) return [target];
  const out = [];
  for (const node of Object.keys(FN)) {
    const q = FN[node].qualname;
    if (q === target || q.split(".").pop() === target || node.endsWith("::" + target)) out.push(node);
  }
  return out;
}
function shortestPath(src, dest) {
  if (src === dest) return [src];
  const prev = new Map([[src, null]]);
  const queue = [src];
  for (let qi = 0; qi < queue.length; qi++) {
    for (const nxt of callAdj.get(queue[qi]) || []) {
      if (prev.has(nxt)) continue;
      prev.set(nxt, queue[qi]);
      if (nxt === dest) {
        const path = [];
        for (let at = dest; at !== null; at = prev.get(at)) path.push(at);
        return path.reverse();
      }
      queue.push(nxt);
    }
  }
  return null;
}
function where(node) {
  const f = FN[node];
  if (!f) return "";
  const m = DATA.modules[f.module];
  return m ? `${m.file}:${f.line}` : `${f.module}:${f.line}`;
}
function explain(target) {
  const out = document.getElementById("ex-out");
  target = target.trim();
  if (!target) { out.innerHTML = ""; return; }
  const cands = matchFunction(target);
  if (!cands.length) {
    out.innerHTML = `<div class="err"><b>No function matching ${esc(target)}</b>
      <span class="note">Nothing in the call graph has that name.</span></div>`;
    return;
  }
  if (cands.length > 1) {
    out.innerHTML = `<div class="err"><b>Ambiguous &mdash; ${cands.length} functions match</b>
      <span class="note">Pick one to see its chain.</span>
      <div class="cands">${cands.sort().slice(0, 24).map(c => `<span data-node="${esc(c)}">${esc(c)}</span>`).join("")}</div></div>`;
    out.querySelectorAll("[data-node]").forEach(s => s.addEventListener("click", () => {
      document.getElementById("ex-input").value = s.dataset.node;
      explain(s.dataset.node);
    }));
    return;
  }
  const dest = cands[0];
  let best = null;
  for (const m of DATA.entry_points) {
    const p = shortestPath(m + "::" + TOP_LEVEL, dest);
    if (p && (best === null || p.length < best.length)) best = p;
  }
  if (!best) {
    out.innerHTML = `<div class="err"><b>${esc(dest)} is not reachable from any entry point</b>
      <span class="note">It may be called dynamically, called only from tests, or genuinely
      unreached. ${S.call_resolution}% of call sites resolved.</span></div>`;
    return;
  }
  const hops = best.map((node, i) => {
    const f = FN[node] || { module: node, qualname: "" };
    const isTop = f.qualname === TOP_LEVEL;
    const label = isTop ? `${f.module} <span class="hint">(top-level)</span>`
                        : `${esc(f.module)}::${esc(f.qualname)}`;
    const cls = "hop" + (i === best.length - 1 && best.length > 1 ? " dest" : "") + (i > 0 ? " indent" : "");
    const lead = i === 0 ? '<span class="tag">entry</span>' : '<span class="arrow">&rarr;</span>';
    return `<div class="${cls}" style="margin-left:${Math.min(i, 6) * 22}px">
      ${lead}<span class="nm">${isTop ? label : label}</span><span class="loc">${esc(where(node))}</span></div>`;
  }).join("");
  // A one-node path means the target is the entry point, so there is no chain
  // to walk; "0 hops" states that as though something were missing.
  const far = best.length === 1
    ? "this is itself an entry point"
    : `${best.length - 1} hop${best.length - 1 === 1 ? "" : "s"} &middot; resolved uniquely`;
  out.innerHTML = `<div class="chain">
      <div class="head"><span>explain</span><b>${esc(FN[dest] ? FN[dest].qualname : dest)}</b>
        <span class="far">${far}</span></div>
      <div class="body">${hops}</div>
    </div>`;
}
document.getElementById("ex-go").addEventListener("click",
  () => explain(document.getElementById("ex-input").value));
document.getElementById("ex-input").addEventListener("keydown",
  (ev) => { if (ev.key === "Enter") explain(ev.target.value); });
</script>
</body>
</html>
"""


def to_html(result: AnalysisResult) -> str:
    data = json.dumps(to_dict(result), separators=(",", ":"))
    # A literal </script> inside the JSON would end the data block early.
    data = data.replace("</", "<\\/")
    # The title is the analysed directory's name, which on most filesystems may
    # contain angle brackets, so it is escaped rather than interpolated raw.
    title = escape(result.root.name)
    return _TEMPLATE.replace("__TITLE__", title).replace("__DATA__", data)
