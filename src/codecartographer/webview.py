"""Self-contained interactive HTML report.

The force-directed layout, pan and zoom, and detail panel are implemented
in plain JavaScript embedded alongside the analysis JSON, with no external
requests. The resulting file can be opened directly, committed, or hosted
as a static page.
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
    --bg: #0d1117; --panel: #161b22; --border: #30363d; --text: #e6edf3;
    --dim: #8b949e; --accent: #58a6ff; --entry: #e3b341; --cycle: #f85149;
    --ok: #3fb950;
  }
  * { box-sizing: border-box; margin: 0; }
  body { background: var(--bg); color: var(--text); font: 14px/1.5 -apple-system, "Segoe UI", Roboto, sans-serif; height: 100vh; display: flex; flex-direction: column; overflow: hidden; }
  header { padding: 10px 16px; border-bottom: 1px solid var(--border); display: flex; gap: 16px; align-items: center; flex-wrap: wrap; }
  header h1 { font-size: 16px; }
  header h1 span { color: var(--accent); }
  .stat { color: var(--dim); font-size: 12px; }
  .stat b { color: var(--text); }
  .stat.warn b { color: var(--cycle); }
  #search { margin-left: auto; background: var(--panel); border: 1px solid var(--border); color: var(--text); padding: 5px 10px; border-radius: 6px; width: 220px; }
  main { flex: 1; display: flex; min-height: 0; }
  #canvas-wrap { flex: 1; position: relative; }
  canvas { position: absolute; inset: 0; cursor: grab; }
  #panel { width: 320px; border-left: 1px solid var(--border); background: var(--panel); overflow-y: auto; padding: 14px; }
  #panel h2 { font-size: 14px; color: var(--accent); word-break: break-all; }
  #panel h3 { font-size: 11px; text-transform: uppercase; color: var(--dim); margin: 14px 0 4px; }
  #panel .file { color: var(--dim); font-size: 12px; word-break: break-all; }
  #panel ul { list-style: none; }
  #panel li { padding: 1px 0; font-size: 12.5px; word-break: break-all; }
  #panel li a { color: var(--text); text-decoration: none; cursor: pointer; }
  #panel li a:hover { color: var(--accent); }
  .badge { display: inline-block; font-size: 10px; padding: 1px 7px; border-radius: 10px; margin: 2px 3px 2px 0; }
  .badge.entry { background: #3a2e10; color: var(--entry); }
  .badge.cycle { background: #3d1516; color: var(--cycle); }
  .badge.pkg { background: #1a2a3a; color: var(--accent); }
  .hint { color: var(--dim); font-size: 12px; }
  .legend { position: absolute; left: 12px; bottom: 12px; background: rgba(22,27,34,.9); border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; font-size: 12px; color: var(--dim); }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; }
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
  <input id="search" placeholder="Search modules" autocomplete="off">
</header>
<main>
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
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const DATA = JSON.parse(document.getElementById("data").textContent);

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
if (S.cycles > 0) document.getElementById("s-cyc-wrap").classList.add("warn");
document.getElementById("s-ep").textContent = S.entry_points;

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
window.addEventListener("mouseup", (ev) => {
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
function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;"); }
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
    const j = idx.get(a.dataset.mod);
    if (j !== undefined) { select(j); centerOn(nodes[j]); }
  }));
}
function centerOn(n) { cam.x = n.x; cam.y = n.y; if (!running) draw(); }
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
