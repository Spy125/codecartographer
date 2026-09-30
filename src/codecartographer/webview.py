"""Self-contained interactive HTML report.

The force-directed layout, pan and zoom, and detail panel are implemented
in plain JavaScript embedded alongside the analysis JSON, with no external
requests. The resulting file can be opened directly, committed, or hosted
as a static page.

The palette lives once, in the CSS custom properties on ``:root``. The
canvas reads the resolved values back out of the document rather than
restating them, so light and dark modes need only the one declaration.
"""

from __future__ import annotations

import json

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
    /* ground */
    --ground:    #EDEFEA;
    --lift:      #F7F8F5;
    --sink:      #E3E6DF;

    /* ink */
    --ink:       #191D1C;
    --ink-mid:   #4E5754;
    --ink-soft:  #7C8683;

    /* structure */
    --rule:      #CFD4CC;
    --rule-firm: #A8B0AC;

    /* the one structural accent: oxidised blue */
    --mark:      #1D4E63;
    --mark-soft: #7FA3B2;

    /* semantic data inks, desaturated like printing ink */
    --confirm:   #2F6B4F;
    --challenge: #A33B2A;
    --extend:    #8A6A1F;
    --quiet:     #8C9491;

    --sans: ui-sans-serif, "Segoe UI Variable Display", "Segoe UI", Inter,
            system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
    --mono: ui-monospace, "Cascadia Code", "SF Mono", "Consolas",
            "Liberation Mono", monospace;

    --measure: 68ch;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --ground:    #14171A;
      --lift:      #1C2024;
      --sink:      #0F1215;
      --ink:       #E4E8E6;
      --ink-mid:   #A6AEAB;
      --ink-soft:  #7B8582;
      --rule:      #2E343A;
      --rule-firm: #454D53;
      --mark:      #6FB3CE;
      --mark-soft: #3C6478;
      --confirm:   #6FBE93;
      --challenge: #E08472;
      --extend:    #D9B45C;
      --quiet:     #6E7773;
    }
  }
  :root[data-theme="dark"] {
    --ground:    #14171A;
    --lift:      #1C2024;
    --sink:      #0F1215;
    --ink:       #E4E8E6;
    --ink-mid:   #A6AEAB;
    --ink-soft:  #7B8582;
    --rule:      #2E343A;
    --rule-firm: #454D53;
    --mark:      #6FB3CE;
    --mark-soft: #3C6478;
    --confirm:   #6FBE93;
    --challenge: #E08472;
    --extend:    #D9B45C;
    --quiet:     #6E7773;
  }

  * { box-sizing: border-box; margin: 0; }
  body {
    background: var(--ground); color: var(--ink);
    font: 400 15px/1.6 var(--sans);
    display: flex; flex-direction: column; min-height: 100vh;
  }
  code { font-family: var(--mono); font-size: 0.92em; }
  :focus-visible { outline: 2px solid var(--mark); outline-offset: 2px; }

  /* ---------- header ---------- */
  header {
    padding: 16px; border-bottom: 2px solid var(--rule-firm);
    display: flex; flex-wrap: wrap; gap: 16px 24px; align-items: flex-end;
  }
  h1 { font: 600 30px/1.15 var(--sans); letter-spacing: -0.02em; }
  .provenance { font-size: 13.5px; line-height: 1.45; color: var(--ink-mid); max-width: var(--measure); margin-top: 4px; }
  .stats { display: flex; flex-wrap: wrap; gap: 8px 16px; }
  .stat { border-left: 1px solid var(--rule); padding-left: 12px; }
  .stat dt { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); }
  .stat dd { font: 550 22px/1.0 var(--sans); font-variant-numeric: tabular-nums; margin-top: 4px; }
  /* A non-zero cycle count is the finding the reader came for: it takes the
     category rule as well as the ink, so it survives greyscale. */
  .stat.alert { border-left: 3px solid var(--challenge); }
  .stat.alert dd { color: var(--challenge); }
  .find { margin-left: auto; }
  .find label { display: block; font: 500 12px/1.3 var(--sans); color: var(--ink-soft); margin-bottom: 4px; }
  #search {
    width: 240px; max-width: 100%; padding: 6px 8px; border-radius: 3px;
    border: 1px solid var(--rule-firm); background: var(--lift); color: var(--ink);
    font: 400 13.5px/1.45 var(--sans);
    transition: border-color 120ms;
  }
  #search:hover { border-color: var(--ink-soft); }
  .find .hint { margin-top: 4px; }

  /* ---------- map ---------- */
  main { display: flex; flex-direction: column; flex: 1; min-height: 0; }
  #map { display: flex; flex-direction: column; min-width: 0; }
  #canvas-wrap { position: relative; height: 58vh; min-height: 300px; }
  /* A canvas is a replaced element, so inset alone will not size it: without
     an explicit CSS size it takes the backing store as its intrinsic size and
     renders at the device pixel ratio. */
  canvas { position: absolute; inset: 0; width: 100%; height: 100%; cursor: grab; display: block; }
  canvas:focus-visible { outline-offset: -2px; }
  .legend { border-top: 1px solid var(--rule); padding: 12px 16px; }
  .legend p { font-size: 13.5px; line-height: 1.45; max-width: var(--measure); }
  .keys { list-style: none; margin: 8px 0; display: flex; flex-direction: column; gap: 4px; }
  .keys li { font-size: 13.5px; line-height: 1.45; display: flex; align-items: baseline; gap: 8px; }
  .hint { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); }
  /* Legend marks repeat the canvas shapes, so shape carries the category as
     well as ink. Sized in em to track the text. */
  .key { flex: none; width: 0.75em; height: 0.75em; background: var(--mark); border-radius: 50%; }
  .key.entry { background: var(--extend); border-radius: 0; }
  .key.cycle { background: var(--challenge); outline: 1.5px solid var(--challenge); outline-offset: 1.5px; }
  .key.edge { width: 1.5em; height: 1px; background: var(--quiet); border-radius: 0; align-self: center; }
  .key.edge.cyc { height: 2px; background: var(--challenge); }

  /* ---------- detail panel ---------- */
  #panel { border-top: 1px solid var(--rule); padding: 16px; }
  #panel h2 {
    font: 600 17px/1.3 var(--mono); word-break: break-all;
    padding-bottom: 8px; border-bottom: 2px solid var(--rule-firm);
  }
  #panel h3 {
    font: 500 12px/1.3 var(--sans); color: var(--ink-mid);
    margin: 16px 0 4px; padding-bottom: 4px; border-bottom: 1px solid var(--rule);
  }
  #panel .file { font-size: 13.5px; line-height: 1.45; color: var(--ink-mid); word-break: break-all; margin-top: 8px; }
  #panel ul { list-style: none; }
  #panel .deps { font-family: var(--mono); font-size: 13.5px; line-height: 1.45; color: var(--ink-mid); }
  /* Every row reserves the same leading gutter, so the flagged modules line
     up down the panel instead of being spotted one at a time. */
  .row {
    font-size: 13.5px; line-height: 1.45; padding: 4px 0 4px 8px;
    border-left: 3px solid var(--rule); word-break: break-all;
  }
  .row.entry { border-left-color: var(--extend); }
  .row.cyc { border-left-color: var(--challenge); }
  .note { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); font-variant-numeric: tabular-nums; }
  .row.entry .note { color: var(--extend); }
  .row.cyc .note { color: var(--challenge); }
  .row button {
    font: 400 13.5px/1.45 var(--mono); color: var(--mark);
    background: none; border: 0; padding: 0; text-align: left;
    cursor: pointer; word-break: break-all; transition: color 120ms;
  }
  .row button:hover { color: var(--ink); text-decoration: underline; }

  @media (min-width: 860px) {
    /* Wide enough for the panel to sit beside the map, each scrolling itself. */
    body { height: 100vh; min-height: 0; overflow: hidden; }
    main { flex-direction: row; }
    #map { flex: 1; }
    #canvas-wrap { flex: 1; height: auto; }
    #panel { width: 320px; flex: none; overflow-y: auto; border-top: 0; border-left: 1px solid var(--rule); }
  }
  @media (prefers-reduced-motion: reduce) {
    * { transition: none !important; }
  }
</style>
</head>
<body>
<header>
  <div>
    <h1>CodeCartographer</h1>
    <p class="provenance">Import map of <code>__TITLE__</code>, generated <span id="generated"></span>.</p>
  </div>
  <dl class="stats">
    <div class="stat"><dt>Modules</dt><dd id="s-mod"></dd></div>
    <div class="stat"><dt>Lines of code</dt><dd id="s-loc"></dd></div>
    <div class="stat"><dt>Functions</dt><dd id="s-fn"></dd></div>
    <div class="stat" id="s-cyc-wrap"><dt>Circular imports</dt><dd id="s-cyc"></dd></div>
    <div class="stat"><dt>Entry points</dt><dd id="s-ep"></dd></div>
  </dl>
  <div class="find">
    <label for="search">Find a module</label>
    <input id="search" type="search" autocomplete="off" spellcheck="false">
    <p class="hint">Press Enter to open the first match.</p>
  </div>
</header>
<main>
  <figure id="map">
    <div id="canvas-wrap">
      <canvas id="c" tabindex="0" role="img" aria-describedby="legend"></canvas>
    </div>
    <figcaption class="legend" id="legend">
      <p>Each mark is a module. Each line is an import, drawn from the module that imports towards the module imported.</p>
      <ul class="keys">
        <li><span class="key"></span><span>Module: a round mark. Mark size is how many project modules import it.</span></li>
        <li><span class="key entry"></span><span>Entry point: a square mark. Nothing in the project imports it, or it carries a <code>__main__</code> guard.</span></li>
        <li><span class="key cycle"></span><span>In an import cycle: a ringed mark.</span></li>
        <li><span class="key edge"></span><span>Import.</span></li>
        <li><span class="key edge cyc"></span><span>Import that closes a cycle: drawn heavier.</span></li>
      </ul>
      <p class="hint">Drag to pan, scroll to zoom, click a mark for detail. With the map focused, arrow keys pan and plus or minus zooms.</p>
    </figcaption>
  </figure>
  <aside id="panel" tabindex="-1"></aside>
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

// ---------- header ----------
const S = DATA.summary;
document.getElementById("s-mod").textContent = S.modules;
document.getElementById("s-loc").textContent = S.loc.toLocaleString();
document.getElementById("s-fn").textContent = S.functions;
document.getElementById("s-cyc").textContent = S.cycles;
if (S.cycles > 0) document.getElementById("s-cyc-wrap").classList.add("alert");
document.getElementById("s-ep").textContent = S.entry_points;
// The stored timestamp is already UTC to the second; print it as stored
// rather than reformatting per viewer locale.
document.getElementById("generated").textContent =
  DATA.generated.replace("T", " ").replace("+00:00", "") + " UTC";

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

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
canvas.setAttribute("aria-label",
  `Import map of ${DATA.root}: ${plural(S.modules, "module")} drawn as marks and ` +
  `${plural(edges.length, "import")} drawn as lines. ` +
  `${plural(S.entry_points, "entry point")}, ${plural(S.cycles, "circular import")}. ` +
  `Search a module by name to read its imports as text.`);

// ---------- palette ----------
// The canvas cannot use a custom property directly, so it reads the resolved
// values off :root. That read happens once per paint rather than being cached
// on the media-query event: a browser is free to fire that event before it has
// recomputed styles, and the cost here is one style read per frame.
const INKS = ["ink", "mark", "challenge", "extend", "quiet", "sans"];
const theme = {};
function readTheme() {
  const style = getComputedStyle(document.documentElement);
  for (const key of INKS) theme[key] = style.getPropertyValue("--" + key).trim();
}
// A scheme change on a settled map has nothing to trigger a repaint, so ask
// for one. The values themselves come from the read above.
window.matchMedia("(prefers-color-scheme: dark)")
  .addEventListener("change", () => { if (!running) requestAnimationFrame(draw); });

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
// Shape carries the category alongside the ink, so an entry point and a
// module in a cycle stay apart from each other in greyscale.
function markPath(x, y, r, n) {
  ctx.beginPath();
  if (n.entry) { const s = r * 0.92; ctx.rect(x - s, y - s, s * 2, s * 2); }
  else ctx.arc(x, y, r, 0, 7);
}
function draw() {
  readTheme();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const neighbors = selected !== null ? new Set([selected, ...adj[selected]]) : null;

  for (const e of edges) {
    const a = nodes[e.s], b = nodes[e.t];
    const [ax, ay] = toScreen(a.x, a.y), [bx, by] = toScreen(b.x, b.y);
    const dim = neighbors && !(neighbors.has(e.s) && neighbors.has(e.t));
    ctx.globalAlpha = e.cyc ? (dim ? 0.18 : 0.9) : (dim ? 0.1 : 0.45);
    ctx.strokeStyle = e.cyc ? theme.challenge : theme.quiet;
    ctx.lineWidth = e.cyc ? 2 : 1;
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
  ctx.globalAlpha = 1;

  const q = query.toLowerCase();
  for (const n of nodes) {
    const [x, y] = toScreen(n.x, n.y);
    const r = Math.max(3, n.r * cam.k);
    const dimmed = (neighbors && !neighbors.has(n.i)) || (q && !n.id.toLowerCase().includes(q));
    ctx.globalAlpha = dimmed ? 0.18 : 1;
    markPath(x, y, r, n);
    ctx.fillStyle = n.entry ? theme.extend : n.cyc ? theme.challenge : theme.mark;
    ctx.fill();
    if (n.i === selected || n.i === hovered) {
      ctx.strokeStyle = theme.ink; ctx.lineWidth = 2; ctx.stroke();
    }
    if (n.cyc) {
      ctx.beginPath(); ctx.arc(x, y, r + 3.5, 0, 7);
      ctx.strokeStyle = theme.challenge; ctx.lineWidth = 1.5; ctx.stroke();
    }
    const showLabel = !dimmed && (cam.k > 0.55 || n.i === selected || n.i === hovered || n.entry || n.cyc || (q && n.id.toLowerCase().includes(q)));
    if (showLabel) {
      ctx.fillStyle = theme.ink;
      ctx.font = `${n.i === selected ? "600 " : ""}11px ${theme.sans}`;
      ctx.textAlign = "center";
      ctx.fillText(n.id, x, y - r - (n.cyc ? 8 : 5));
    }
    ctx.globalAlpha = 1;
  }
}
// The simulation halts once it cools rather than running indefinitely.
// Interaction restarts it through kick().
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
let running = false;
function loop() {
  tick(); draw();
  if (alpha > 0.02 || dragNode) requestAnimationFrame(loop);
  else { running = false; draw(); }
}
function kick(a) {
  alpha = Math.max(alpha, a);
  if (reduceMotion.matches) {
    // Reduced motion: solve the layout in one pass instead of animating it.
    // A dragged node follows the cursor directly, so it needs no settling.
    if (!dragNode) { while (alpha > 0.02) tick(); }
    draw();
    return;
  }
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
function zoomAt(px, py, factor) {
  const [wx, wy] = toWorld(px, py);
  cam.k = Math.min(4, Math.max(0.08, cam.k * factor));
  const [nx, ny] = toWorld(px, py);
  cam.x += wx - nx; cam.y += wy - ny;
  if (!running) draw();
}
canvas.addEventListener("wheel", (ev) => {
  ev.preventDefault();
  zoomAt(ev.offsetX, ev.offsetY, ev.deltaY < 0 ? 1.12 : 1 / 1.12);
}, { passive: false });
// Keyboard equivalents for pan and zoom, so the map is not mouse-only.
const PANS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
canvas.addEventListener("keydown", (ev) => {
  const pan = PANS[ev.key];
  if (pan) {
    cam.x += pan[0] * 60 / cam.k; cam.y += pan[1] * 60 / cam.k;
    if (!running) draw();
  } else if (ev.key === "+" || ev.key === "=") {
    zoomAt(W / 2, H / 2, 1.12);
  } else if (ev.key === "-" || ev.key === "_") {
    zoomAt(W / 2, H / 2, 1 / 1.12);
  } else {
    return;
  }
  ev.preventDefault();
});

const search = document.getElementById("search");
search.addEventListener("input", (ev) => {
  query = ev.target.value.trim();
  if (!running) draw();
});
search.addEventListener("keydown", (ev) => {
  // Enter opens the first match, which is the only way to reach a module's
  // detail without a mouse.
  if (ev.key !== "Enter" || !query) return;
  ev.preventDefault();
  const q = query.toLowerCase();
  const hit = nodes.find(n => n.id.toLowerCase().includes(q));
  if (hit) { select(hit.i); centerOn(hit); }
});

// ---------- detail panel ----------
const panel = document.getElementById("panel");
const stacked = window.matchMedia("(max-width: 859px)");
const EMPTY = '<p class="hint">Select a module to inspect it: click a mark on the map, or search by name and press Enter.</p>';
function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;"); }
function select(i, focusPanel) {
  selected = i;
  if (!running) requestAnimationFrame(draw);
  if (i === null) { panel.innerHTML = EMPTY; return; }
  const n = nodes[i], m = DATA.modules[n.id];
  // A row's leading gutter and its trailing word say the same thing, so the
  // flag reads without colour.
  const row = (name) => {
    const other = DATA.modules[name];
    const flag = other && other.in_cycle ? ["cyc", "in a cycle"]
               : entrySet.has(name) ? ["entry", "entry point"] : ["", ""];
    return `<li class="row ${flag[0]}"><button type="button" data-mod="${esc(name)}">${esc(name)}</button>`
         + (flag[1] ? ` <span class="note">${flag[1]}</span>` : "") + `</li>`;
  };
  const list = (arr, empty) => arr.length ? `<ul>${arr.map(row).join("")}</ul>` : `<p class="hint">${empty}</p>`;
  const tags = [
    n.entry ? ["entry", "Entry point"] : null,
    m.in_cycle ? ["cyc", "In an import cycle"] : null,
    m.is_package ? ["", "Package"] : null,
  ].filter(Boolean);
  panel.innerHTML = `
    <h2>${esc(n.id)}</h2>
    <p class="file"><code>${esc(m.file)}</code>, ${m.loc} lines</p>
    ${tags.length ? `<ul style="margin-top:8px">${tags.map(t => `<li class="row ${t[0]}">${t[1]}</li>`).join("")}</ul>` : ""}
    <h3>Imports (${m.imports.length})</h3>${list(m.imports, "None in this project.")}
    <h3>Imported by (${m.imported_by.length})</h3>${list(m.imported_by, "None: a leaf or an entry point.")}
    <h3>External dependencies (${m.external_imports.length})</h3>
    ${m.external_imports.length ? `<p class="deps">${m.external_imports.map(esc).join(", ")}</p>` : '<p class="hint">None detected.</p>'}
    <h3>Functions (${m.functions.length})</h3>
    ${m.functions.length ? `<ul>${m.functions.map(f => `<li class="row"><code>${esc(f.qualname)}</code> <span class="note">line ${f.line}</span></li>`).join("")}</ul>` : '<p class="hint">None.</p>'}
    <h3>Classes (${m.classes.length})</h3>
    ${m.classes.length ? `<ul>${m.classes.map(c => `<li class="row"><code>${esc(c.name)}</code> <span class="note">line ${c.line}</span></li>`).join("")}</ul>` : '<p class="hint">None.</p>'}
  `;
  panel.querySelectorAll("button[data-mod]").forEach(b => b.addEventListener("click", () => {
    const j = idx.get(b.dataset.mod);
    // Following a link rebuilds the panel, which destroys the button that had
    // focus; move focus to the panel so keyboard position is not lost.
    if (j !== undefined) { select(j, true); centerOn(nodes[j]); }
  }));
  if (focusPanel) panel.focus();
  // Stacked below the map, the panel is off screen at the moment it fills.
  if (stacked.matches) panel.scrollIntoView({ block: "nearest" });
}
function centerOn(n) { cam.x = n.x; cam.y = n.y; if (!running) draw(); }
select(null);
</script>
</body>
</html>
"""


def to_html(result: AnalysisResult) -> str:
    data = json.dumps(to_dict(result), separators=(",", ":"))
    # A literal </script> inside the JSON would end the data block early.
    data = data.replace("</", "<\\/")
    return _TEMPLATE.replace("__TITLE__", result.root.name).replace("__DATA__", data)
