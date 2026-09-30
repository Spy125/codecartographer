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

The palette lives once, in the CSS custom properties on ``:root``. The canvas
reads the resolved values back out of the document rather than restating them,
so light and dark modes need only the one declaration.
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
  /* Lists here are all ruled rows, never bulleted prose. */
  ul { list-style: none; padding: 0; }
  body {
    background: var(--ground); color: var(--ink);
    font: 400 15px/1.6 var(--sans);
    display: flex; flex-direction: column; min-height: 100vh;
  }
  code { font-family: var(--mono); font-size: 0.92em; }
  :focus-visible { outline: 2px solid var(--mark); outline-offset: 2px; }
  .hint { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); }
  .note { font-size: 13.5px; line-height: 1.45; color: var(--ink-mid); max-width: var(--measure); }
  .figure { font: 550 22px/1.0 var(--sans); font-variant-numeric: tabular-nums; }

  /* ---------- header ---------- */
  header {
    padding: 16px; border-bottom: 2px solid var(--rule-firm);
    display: flex; flex-direction: column; gap: 16px;
  }
  h1 { font: 600 30px/1.15 var(--sans); letter-spacing: -0.02em; }
  .provenance { font-size: 13.5px; line-height: 1.45; color: var(--ink-mid); max-width: var(--measure); margin-top: 4px; }
  .stats { display: flex; flex-wrap: wrap; gap: 12px 16px; }
  .stat { border-left: 1px solid var(--rule); padding-left: 12px; }
  .stat dt { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); }
  .stat dd { font: 550 22px/1.0 var(--sans); font-variant-numeric: tabular-nums; margin-top: 4px; }
  /* A non-zero cycle count is the finding the reader came for: it takes the
     category rule as well as the ink, so it survives greyscale. */
  /* The padding shrinks with the rule so the figures stay on one line. */
  .stat.alert { border-left: 3px solid var(--challenge); padding-left: 10px; }
  .stat.alert dd { color: var(--challenge); }

  .controls { display: flex; flex-wrap: wrap; gap: 16px 24px; align-items: flex-end; }
  .switch { display: flex; gap: 8px; }
  .switch button {
    font: 500 13.5px/1.45 var(--sans); color: var(--ink-mid);
    background: var(--lift); cursor: pointer; padding: 6px 12px; border-radius: 3px;
    border: 1px solid var(--rule); border-left: 3px solid transparent;
    transition: color 120ms, border-color 120ms;
  }
  .switch button:hover { color: var(--ink); border-color: var(--rule-firm); }
  /* The current view is carried by weight and a leading rule as well as ink,
     so the switch reads in greyscale; aria-selected says it out loud. */
  .switch button[aria-selected="true"] {
    color: var(--mark); font-weight: 600;
    border-color: var(--rule-firm); border-left-color: var(--mark);
  }
  .find label { display: block; font: 500 12px/1.3 var(--sans); color: var(--ink-soft); margin-bottom: 4px; }
  #search {
    width: 240px; max-width: 100%; padding: 6px 8px; border-radius: 3px;
    border: 1px solid var(--rule-firm); background: var(--lift); color: var(--ink);
    font: 400 13.5px/1.45 var(--sans);
    transition: border-color 120ms;
  }
  #search:hover { border-color: var(--ink-soft); }
  .find .hint { margin-top: 4px; }

  /* ---------- views ---------- */
  main { flex: 1; display: flex; flex-direction: column; }
  .view { display: none; }
  /* Narrow is the base layout: one column, the document scrolls. The
     side-by-side arrangement is the exception, further down. */
  .view.active { display: flex; flex-direction: column; flex: 1; min-width: 0; }

  /* ---------- map ---------- */
  #map { display: flex; flex-direction: column; min-width: 0; }
  #canvas-wrap { position: relative; height: 58vh; min-height: 300px; }
  /* A canvas is a replaced element, so inset alone will not size it: without
     an explicit CSS size it takes the backing store as its intrinsic size and
     renders at the device pixel ratio. */
  canvas { position: absolute; inset: 0; width: 100%; height: 100%; cursor: grab; display: block; }
  /* Negative offset so the ring lands inside the canvas rather than under the
     panel border beside it. */
  canvas:focus-visible { outline-offset: -2px; }
  .legend { border-top: 1px solid var(--rule); padding: 12px 16px; }
  .legend p { font-size: 13.5px; line-height: 1.45; max-width: var(--measure); }
  .keys { margin: 8px 0; display: flex; flex-direction: column; gap: 4px; }
  .keys li { font-size: 13.5px; line-height: 1.45; display: flex; align-items: baseline; gap: 8px; }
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
  #panel .deps { font-family: var(--mono); font-size: 13.5px; line-height: 1.45; color: var(--ink-mid); }

  /* Every row reserves the same leading gutter, so the flagged modules line
     up down a list instead of being spotted one at a time. */
  .row {
    font-size: 13.5px; line-height: 1.45; padding: 4px 0 4px 8px;
    border-left: 3px solid var(--rule);
  }
  /* Only the identifier breaks mid-word; the plain words beside it wrap whole. */
  .row code, .row .link { word-break: break-all; }
  .row.entry { border-left-color: var(--extend); }
  .row.cyc { border-left-color: var(--challenge); }
  .row .tail { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); font-variant-numeric: tabular-nums; }
  .row.entry .tail { color: var(--extend); }
  .row.cyc .tail { color: var(--challenge); }
  .link {
    font: 400 13.5px/1.45 var(--mono); color: var(--mark);
    background: none; border: 0; padding: 0; text-align: left;
    cursor: pointer; word-break: break-all; transition: color 120ms;
  }
  .link:hover { color: var(--ink); text-decoration: underline; }

  /* ---------- findings ---------- */
  .cols {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(min(380px, 100%), 1fr));
    gap: 32px; padding: 24px 16px 48px; width: 100%; align-content: start;
  }
  .group { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .group h2 {
    font: 600 17px/1.3 var(--sans);
    padding-bottom: 8px; border-bottom: 2px solid var(--rule-firm);
    display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline;
  }
  .group h2 .count { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); font-variant-numeric: tabular-nums; }
  /* A finding is a ruled row with a category ink at its leading edge, not a
     card: separation comes from the rule and the space around it. */
  .finding {
    border-top: 1px solid var(--rule); border-left: 3px solid var(--rule);
    padding: 12px 0 12px 12px; display: flex; flex-direction: column; gap: 4px;
  }
  .finding.cyc { border-left-color: var(--challenge); }
  .finding .chain { font-family: var(--mono); font-size: 13.5px; line-height: 1.6; word-break: break-all; }
  .finding .chain .sep { color: var(--ink-soft); }
  .list { display: flex; flex-direction: column; }
  /* The scored rows share one 56px gutter, so scanning the column shows the
     distribution without a separate chart. */
  .scored { display: flex; align-items: center; gap: 12px; padding: 8px 0; border-top: 1px solid var(--rule); }
  .gutter { flex: none; width: 56px; height: 14px; position: relative; }
  .gutter::before {
    content: ""; position: absolute; left: 0; right: 0; top: 50%;
    border-top: 1px solid var(--rule);
  }
  .tick { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--mark); }
  .tick.end { background: var(--rule-firm); }
  .axis { display: flex; align-items: center; gap: 12px; }
  .scored .nm { flex: 1; min-width: 0; }
  .scored .link { display: block; max-width: 100%; word-break: normal; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .scored .n { font: 400 13.5px/1.45 var(--mono); font-variant-numeric: tabular-nums; color: var(--ink-mid); width: 32px; text-align: right; }
  .datum {
    border-top: 1px solid var(--rule); padding: 12px 0;
    display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px;
  }
  .datum .fn { font-family: var(--mono); font-size: 13.5px; flex: 1; min-width: 0; word-break: break-all; }
  .datum .loc { font: 500 12px/1.3 var(--mono); color: var(--ink-soft); }

  /* ---------- explain ---------- */
  .explain-wrap {
    width: 100%; max-width: 860px; margin: 0 auto; padding: 24px 16px 48px;
    display: flex; flex-direction: column; gap: 24px;
  }
  .explain-wrap h2 { font: 600 17px/1.3 var(--sans); }
  .ask { display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-end; }
  .ask .field { flex: 1; min-width: 200px; }
  .ask label { display: block; font: 500 12px/1.3 var(--sans); color: var(--ink-soft); margin-bottom: 4px; }
  .ask input {
    width: 100%; padding: 8px; border-radius: 3px;
    border: 1px solid var(--rule-firm); background: var(--lift); color: var(--ink);
    font: 400 13.5px/1.45 var(--mono); transition: border-color 120ms;
  }
  .ask input:hover { border-color: var(--ink-soft); }
  .ask button {
    font: 600 13.5px/1.45 var(--sans); background: var(--mark); color: var(--ground);
    border: 1px solid var(--mark); border-radius: 3px; padding: 8px 16px; cursor: pointer;
    transition: opacity 120ms;
  }
  .ask button:hover { opacity: 0.85; }
  .chain-head {
    border-top: 2px solid var(--rule-firm); border-bottom: 1px solid var(--rule);
    padding: 12px 0; display: flex; flex-wrap: wrap; gap: 4px 16px; align-items: baseline;
  }
  .chain-head b { font: 600 17px/1.3 var(--mono); font-weight: 600; word-break: break-all; }
  .hop {
    border-top: 1px solid var(--rule); border-left: 3px solid var(--rule);
    padding: 12px 0 12px 12px; display: flex; flex-wrap: wrap;
    align-items: baseline; gap: 4px 12px;
    margin-left: calc(var(--depth, 0) * 6px);
  }
  .hop.first { border-left-color: var(--extend); }
  .hop.dest { border-left-color: var(--mark); }
  .hop .nm { font-family: var(--mono); font-size: 13.5px; flex: 1; min-width: 0; word-break: break-all; }
  .hop .loc { font: 500 12px/1.3 var(--mono); color: var(--ink-soft); }
  .hop .tail { font: 500 12px/1.3 var(--sans); color: var(--ink-soft); }
  .hop.first .tail { color: var(--extend); }
  .hop.dest .tail { color: var(--mark); }
  .err {
    border-top: 1px solid var(--rule); border-left: 3px solid var(--extend);
    padding: 12px 0 12px 12px; display: flex; flex-direction: column; gap: 8px;
  }
  .err b { font: 600 17px/1.3 var(--sans); }
  .cands { display: flex; flex-wrap: wrap; gap: 8px; }
  .cands button {
    font: 400 13.5px/1.45 var(--mono); color: var(--mark); background: var(--lift);
    border: 1px solid var(--rule-firm); border-radius: 3px; padding: 4px 8px;
    cursor: pointer; word-break: break-all; transition: border-color 120ms;
  }
  .cands button:hover { border-color: var(--ink-soft); }

  @media (min-width: 560px) {
    .find { margin-left: auto; }
  }
  @media (min-width: 640px) {
    .hop { margin-left: calc(var(--depth, 0) * 18px); }
  }
  @media (min-width: 860px) {
    /* Wide enough for the detail panel to sit beside the map, each scrolling
       itself rather than the whole document. */
    body { height: 100vh; min-height: 0; overflow: hidden; }
    main { min-height: 0; }
    .view.active { min-height: 0; }
    #view-map.active { flex-direction: row; }
    /* The map column scrolls too: on a short window the legend would otherwise
       be cut off by the hidden overflow above. */
    #map { flex: 1; overflow-y: auto; }
    #canvas-wrap { flex: 1 0 auto; height: auto; min-height: min(56vh, 420px); }
    #panel { width: 320px; flex: none; overflow-y: auto; border-top: 0; border-left: 1px solid var(--rule); }
    #view-findings.active, #view-explain.active { overflow-y: auto; }
    .cols { padding: 32px 24px 48px; }
    .explain-wrap { padding: 32px 24px 48px; }
  }
  @media (min-width: 1100px) {
    /* The title and the figures share a line, so the header costs the map
       less height on a wide screen. */
    header { flex-direction: row; flex-wrap: wrap; align-items: flex-end; gap: 16px 32px; }
    header > .masthead { flex: 1 1 auto; }
    .controls { flex: 1 1 100%; }
  }
  @media (prefers-reduced-motion: reduce) {
    * { transition: none !important; }
  }
</style>
</head>
<body>
<header>
  <div class="masthead">
    <h1>CodeCartographer</h1>
    <p class="provenance">Import map and static findings for <code>__TITLE__</code>, generated <span id="generated"></span>.</p>
  </div>
  <dl class="stats">
    <div class="stat"><dt>Modules</dt><dd id="s-mod"></dd></div>
    <div class="stat"><dt>Lines of code</dt><dd id="s-loc"></dd></div>
    <div class="stat"><dt>Functions</dt><dd id="s-fn"></dd></div>
    <div class="stat" id="s-cyc-wrap"><dt>Circular imports</dt><dd id="s-cyc"></dd></div>
    <div class="stat"><dt>Entry points</dt><dd id="s-ep"></dd></div>
    <div class="stat"><dt>Calls resolved</dt><dd id="s-res"></dd></div>
  </dl>
  <div class="controls">
    <div class="switch" role="tablist" aria-label="Report view">
      <button type="button" role="tab" id="tab-map" data-view="map"
              aria-controls="view-map" aria-selected="true">Map</button>
      <button type="button" role="tab" id="tab-findings" data-view="findings"
              aria-controls="view-findings" aria-selected="false" tabindex="-1">Findings</button>
      <button type="button" role="tab" id="tab-explain" data-view="explain"
              aria-controls="view-explain" aria-selected="false" tabindex="-1">Explain</button>
    </div>
    <div class="find" id="find">
      <label for="search">Find a module</label>
      <input id="search" type="search" autocomplete="off" spellcheck="false">
      <p class="hint">Press Enter to open the first match.</p>
    </div>
  </div>
</header>
<main>
  <section class="view active" id="view-map" role="tabpanel" aria-labelledby="tab-map">
    <figure id="map">
      <div id="canvas-wrap">
        <canvas id="c" tabindex="0" role="img" aria-describedby="legend"></canvas>
      </div>
      <figcaption class="legend" id="legend">
        <p>Each mark is a module. Each line is an import, drawn from the module that imports towards the module imported.</p>
        <ul class="keys">
          <li><span class="key"></span><span>Module: a round mark. Mark size is how many project modules import it.</span></li>
          <li><span class="key entry"></span><span>Entry point: a square mark. Nothing in the project imports it, or it carries a <code>__main__</code> guard.</span></li>
          <li><span class="key cycle"></span><span>In an import cycle: a ringed mark. An entry point in a cycle is a ringed square.</span></li>
          <li><span class="key edge"></span><span>Import.</span></li>
          <li><span class="key edge cyc"></span><span>Import that closes a cycle: drawn heavier.</span></li>
        </ul>
        <p class="hint">Drag to pan, scroll to zoom, click a mark for detail. With the map focused, arrow keys pan and plus or minus zooms.</p>
      </figcaption>
    </figure>
    <aside id="panel" tabindex="-1"></aside>
  </section>

  <section class="view" id="view-findings" role="tabpanel" aria-labelledby="tab-findings">
    <div class="cols">
      <div class="group">
        <h2>Circular imports <span class="count" id="f-cyc-count"></span></h2>
        <div id="f-cycles" class="list"></div>
        <h2 style="margin-top:12px">Most depended-on <span class="count" id="f-hot-count"></span></h2>
        <div id="f-hot"></div>
      </div>
      <div class="group">
        <h2>No static callers <span class="count" id="f-unused-count"></span></h2>
        <p class="note" id="f-unused-note"></p>
        <div id="f-unused" class="list"></div>
        <h2 style="margin-top:12px">Entry points <span class="count" id="f-entry-count"></span></h2>
        <div id="f-entries" class="list"></div>
      </div>
    </div>
  </section>

  <section class="view" id="view-explain" role="tabpanel" aria-labelledby="tab-explain">
    <div class="explain-wrap">
      <div>
        <h2>How does execution reach a function?</h2>
        <p class="note" style="margin-top:8px">The shortest call chain from an entry point, over the statically
        resolved call graph. A bare name works when exactly one function matches it; otherwise give
        <code>module::name</code>.</p>
      </div>
      <div class="ask">
        <div class="field">
          <label for="ex-input">Function</label>
          <input id="ex-input" type="search" autocomplete="off" spellcheck="false">
        </div>
        <button type="button" id="ex-go">Explain</button>
      </div>
      <div id="ex-out" aria-live="polite"></div>
    </div>
  </section>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const DATA = JSON.parse(document.getElementById("data").textContent);
const TOP_LEVEL = "<module>";

// Names are interpolated into attributes as well as text, so quotes escape too.
function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
                  .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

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
document.getElementById("s-res").textContent = S.call_resolution + "%";
// The stored timestamp is already UTC to the second; print it as stored
// rather than reformatting per viewer locale.
document.getElementById("generated").textContent =
  DATA.generated.replace("T", " ").replace("+00:00", "") + " UTC";

// ---------- views ----------
const views = { map: document.getElementById("view-map"),
                findings: document.getElementById("view-findings"),
                explain: document.getElementById("view-explain") };
const tabs = [...document.querySelectorAll('[role="tab"]')];
let currentView = "map";
function show(name, focusContent) {
  currentView = name;
  for (const [k, el] of Object.entries(views)) el.classList.toggle("active", k === name);
  // Roving tabindex: only the current tab is in the tab order, and
  // aria-selected is what tells a screen reader which view is showing.
  for (const b of tabs) {
    const on = b.dataset.view === name;
    b.setAttribute("aria-selected", String(on));
    b.tabIndex = on ? 0 : -1;
  }
  document.getElementById("find").hidden = name !== "map";
  // The canvas has no size while hidden, so it is measured on the way back in.
  if (name === "map") { resize(); draw(); }
  if (name === "explain" && focusContent) document.getElementById("ex-input").focus();
}
for (const b of tabs) b.addEventListener("click", () => show(b.dataset.view, true));
// Left and right walk the switch, as a tablist is expected to.
const STEP = { ArrowLeft: -1, ArrowRight: 1, Home: 0, End: 0 };
document.querySelector('[role="tablist"]').addEventListener("keydown", (ev) => {
  if (!(ev.key in STEP)) return;
  ev.preventDefault();
  const at = tabs.findIndex(b => b.dataset.view === currentView);
  const to = ev.key === "Home" ? 0
           : ev.key === "End" ? tabs.length - 1
           : (at + STEP[ev.key] + tabs.length) % tabs.length;
  show(tabs[to].dataset.view);
  tabs[to].focus();
});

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

// The opening camera is a guess made before the layout exists, which on a
// phone-width canvas leaves half the graph off both edges. Once the solver
// settles, frame what it actually produced: once only, and never over a
// camera the reader has already moved.
let framed = false, touched = false;
function frame() {
  framed = true;
  if (!W || !H || !nodes.length) return;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const n of nodes) {
    x0 = Math.min(x0, n.x - n.r); y0 = Math.min(y0, n.y - n.r);
    x1 = Math.max(x1, n.x + n.r); y1 = Math.max(y1, n.y + n.r);
  }
  cam.x = (x0 + x1) / 2; cam.y = (y0 + y1) / 2;
  // Room for the labels, which sit above the marks and outside these bounds.
  const pad = 56;
  cam.k = Math.min(1, Math.max(0.08,
    Math.min((W - pad) / Math.max(1, x1 - x0), (H - pad) / Math.max(1, y1 - y0))));
}

canvas.setAttribute("aria-label",
  `Import map of ${DATA.root}: ${plural(S.modules, "module")} drawn as marks and ` +
  `${plural(edges.length, "import")} drawn as lines. ` +
  `${plural(S.entry_points, "entry point")}, ${plural(S.cycles, "circular import")}. ` +
  `Search a module by name to read its imports as text, or open the findings view.`);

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
  if (currentView !== "map" || !W || !H) return;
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
      // The label font is built from the resolved --sans, so the stack is
      // declared once, in CSS.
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
  else { running = false; if (!framed && !touched) frame(); draw(); }
}
function kick(a) {
  alpha = Math.max(alpha, a);
  if (reduceMotion.matches) {
    // Reduced motion: solve the layout in one pass instead of animating it.
    // A dragged node follows the cursor directly, so it needs no settling.
    if (!dragNode) { while (alpha > 0.02) tick(); }
    if (!framed && !touched) frame();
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
  moved = false; touched = true; lastX = ev.offsetX; lastY = ev.offsetY;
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
function zoomAt(px, py, factor) {
  touched = true;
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
    touched = true;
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
    return `<li class="row ${flag[0]}"><button type="button" class="link" data-mod="${esc(name)}">${esc(name)}</button>`
         + (flag[1] ? ` <span class="tail">${flag[1]}</span>` : "") + `</li>`;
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
    ${m.functions.length ? `<ul>${m.functions.map(f => `<li class="row"><code>${esc(f.qualname)}</code> <span class="tail">line ${f.line}</span></li>`).join("")}</ul>` : '<p class="hint">None.</p>'}
    <h3>Classes (${m.classes.length})</h3>
    ${m.classes.length ? `<ul>${m.classes.map(c => `<li class="row"><code>${esc(c.name)}</code> <span class="tail">line ${c.line}</span></li>`).join("")}</ul>` : '<p class="hint">None.</p>'}
  `;
  panel.querySelectorAll("button[data-mod]").forEach(b => b.addEventListener("click", () => {
    // Following a link rebuilds the panel, which destroys the button that had
    // focus; move focus to the panel so keyboard position is not lost.
    focusModule(b.dataset.mod, true);
  }));
  if (focusPanel) panel.focus();
  // Stacked below the map, the panel is off screen at the moment it fills.
  if (stacked.matches) panel.scrollIntoView({ block: "nearest" });
}
function centerOn(n) { touched = true; cam.x = n.x; cam.y = n.y; if (!running) draw(); }
function focusModule(name, focusPanel) {
  const j = idx.get(name);
  if (j === undefined) return;
  show("map");
  select(j, focusPanel); centerOn(nodes[j]);
}
select(null);

// Every module name rendered outside the map is a button, so the findings
// reach the map by keyboard as well as by mouse.
function wireModuleLinks(root) {
  root.querySelectorAll("button[data-mod]").forEach(b =>
    b.addEventListener("click", () => focusModule(b.dataset.mod, true)));
}

// ---------- findings ----------
(function findings() {
  const modLink = (name) =>
    `<button type="button" class="link" data-mod="${esc(name)}">${esc(name)}</button>`;

  const cyc = document.getElementById("f-cycles");
  document.getElementById("f-cyc-count").textContent = DATA.cycles.length;
  if (!DATA.cycles.length) {
    cyc.innerHTML = '<p class="note">None. Every import in this project runs in one direction.</p>';
  } else {
    cyc.innerHTML = DATA.cycles.map(c => {
      // The arrow between two modules is the direction of the import, which is
      // the content here, not decoration on a link.
      const chain = c.concat([c[0]]).map(modLink).join(' <span class="sep">&rarr;</span> ');
      return `<div class="finding cyc"><span class="chain">${chain}</span>`
           + `<span class="hint">${plural(c.length, "module")}, one strongly connected component</span></div>`;
    }).join("");
    wireModuleLinks(cyc);
  }

  // Each row's tick is its own count on a scale shared by the column, so the
  // shape of the distribution is readable by scanning down the gutter.
  const hot = DATA.hotspots.filter(h => h.imported_by > 0).slice(0, 8);
  const top = hot.reduce((m, h) => Math.max(m, h.imported_by), 1);
  const hotEl = document.getElementById("f-hot");
  document.getElementById("f-hot-count").textContent = hot.length;
  if (!hot.length) {
    hotEl.innerHTML = '<p class="note">No module in this project is imported by another.</p>';
  } else {
    // The axis is drawn once for the column, not once per row.
    const axis = `<p class="axis"><span class="gutter">`
      + `<span class="tick end" style="left:0"></span>`
      + `<span class="tick end" style="left:54px"></span></span>`
      + `<span class="hint">Tick is the count, on a scale from 0 to ${top}.</span></p>`;
    hotEl.innerHTML = axis + `<div class="list">` + hot.map(h => {
      const at = (h.imported_by / top * 54).toFixed(1);
      return `<div class="scored"><span class="gutter" aria-hidden="true">`
           + `<span class="tick" style="left:${at}px"></span></span>`
           + `<span class="nm" title="${esc(h.module)}">${modLink(h.module)}</span>`
           + `<span class="n">${h.imported_by}</span></div>`;
    }).join("") + `</div>`;
    wireModuleLinks(hotEl);
  }

  const un = DATA.possibly_unused;
  // The "candidates, not dead code" caveat lives in the note below rather than
  // being tacked onto the heading, which read as two separators in a row.
  document.getElementById("f-unused-count").textContent = un.length;
  document.getElementById("f-unused-note").textContent = un.length
    ? `Candidates to review, not dead code. Dynamic dispatch, getattr, and callers `
      + `outside the project are invisible to static analysis, and `
      + `${S.call_resolution}% of call sites resolved here.`
    : "Every function in this project has at least one static caller.";
  document.getElementById("f-unused").innerHTML = un.map(u => {
    const name = u.function.includes("::") ? u.function.split("::")[1] : u.function;
    return `<div class="datum"><span class="fn">${esc(name)}</span>`
         + `<span class="loc">${esc(u.file)}:${u.line}</span></div>`;
  }).join("");

  document.getElementById("f-entry-count").textContent = DATA.entry_points.length;
  const ents = document.getElementById("f-entries");
  ents.innerHTML = DATA.entry_points.length
    ? `<ul>` + DATA.entry_points.map(m => {
        const why = DATA.modules[m] && DATA.modules[m].has_main_guard
          ? "has a __main__ guard" : "never imported";
        return `<li class="row entry">${modLink(m)} <span class="tail">${why}</span></li>`;
      }).join("") + `</ul>`
    : '<p class="note">None detected. Every module in this project is imported by another.</p>';
  wireModuleLinks(ents);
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
      <p class="note">Nothing in the call graph has that name.</p></div>`;
    return;
  }
  if (cands.length > 1) {
    out.innerHTML = `<div class="err"><b>Ambiguous: ${cands.length} functions match</b>
      <p class="note">Pick one to see its chain.</p>
      <div class="cands">${cands.sort().slice(0, 24).map(c =>
        `<button type="button" data-node="${esc(c)}">${esc(c)}</button>`).join("")}</div></div>`;
    out.querySelectorAll("[data-node]").forEach(b => b.addEventListener("click", () => {
      document.getElementById("ex-input").value = b.dataset.node;
      explain(b.dataset.node);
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
      <p class="note">It may be called dynamically, called only from tests, or genuinely
      unreached. ${S.call_resolution}% of call sites resolved.</p></div>`;
    return;
  }
  // A chain is genuinely a sequence, so the hops indent; the first and last
  // also take a category rule and a word, so the ends are found without ink.
  const hops = best.map((node, i) => {
    const f = FN[node] || { module: node, qualname: "" };
    const isTop = f.qualname === TOP_LEVEL;
    const label = isTop ? `${esc(f.module)} <span class="tail">top level</span>`
                        : `${esc(f.module)}::${esc(f.qualname)}`;
    const last = i === best.length - 1 && best.length > 1;
    const cls = "hop" + (i === 0 ? " first" : "") + (last ? " dest" : "");
    const tail = i === 0 ? '<span class="tail">entry point</span>'
               : last ? '<span class="tail">target</span>' : "";
    return `<div class="${cls}" style="--depth:${Math.min(i, 6)}">`
         + `<span class="nm">${label}</span>${tail}`
         + `<span class="loc">${esc(where(node))}</span></div>`;
  }).join("");
  // A one-node path means the target is the entry point, so there is no chain
  // to walk; "0 hops" states that as though something were missing.
  const far = best.length === 1
    ? "this is itself an entry point"
    : `${plural(best.length - 1, "hop")}, resolved uniquely`;
  out.innerHTML = `<div class="chain-head">`
    + `<b>${esc(FN[dest] ? FN[dest].qualname : dest)}</b>`
    + `<span class="hint">${far}</span></div>${hops}`;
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
