"""Report output in JSON and Markdown.

The JSON form is also the data source for the generated HTML map.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .analyzer import TOP_LEVEL, AnalysisResult


def to_dict(result: AnalysisResult) -> dict:
    """Return the analysis as a JSON-serializable dictionary."""
    cycle_members = {m for cycle in result.cycles for m in cycle}
    modules = {}
    for name, info in sorted(result.modules.items()):
        modules[name] = {
            "file": str(info.path.relative_to(result.root)).replace("\\", "/"),
            "loc": info.loc,
            "is_package": info.is_package,
            "has_main_guard": info.has_main_guard,
            "imports": sorted(result.module_graph.successors(name)),
            "imported_by": sorted(result.module_graph.predecessors(name)),
            "external_imports": sorted(result.external_imports.get(name, ())),
            "functions": [
                {"qualname": f.qualname, "line": f.lineno, "is_method": f.is_method}
                for f in info.functions
            ],
            "classes": [{"name": c.name, "line": c.lineno, "methods": c.methods} for c in info.classes],
            "in_cycle": name in cycle_members,
            "parse_error": info.parse_error,
        }
    return {
        "tool": "codecartographer",
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # Only the directory name, never the full path: reports get shared,
        # and an absolute path leaks the author's local directory layout.
        "root": result.root.name,
        "summary": result.summary,
        "modules": modules,
        "module_edges": [[a, b] for a, b in result.module_graph.edges()],
        "call_edges": [[a, b] for a, b in result.call_graph.edges()],
        # Every call-graph node, so a reader of the report can place the ends of
        # a call edge without re-parsing the sources. explain_path's job is a
        # shortest path over call_edges, and this is the other half of what
        # that needs.
        #
        # Only the line number is stored. A node id is exactly
        # "<module>::<qualname>" (see analyzer.fn_id), and neither half can
        # contain "::", so carrying the module and qualname again would add
        # half as much JSON as the entire rest of the report for nothing.
        "functions": {
            node: {"line": lineno}
            for node, (mod, _qualname, lineno) in sorted(result.function_index.items())
            if mod in result.modules
        },
        "cycles": result.cycles,
        "entry_points": result.entry_points,
        "hotspots": [
            {"module": m, "imported_by": ind, "imports": outd}
            for m, ind, outd in result.hotspots[:15]
        ],
        "possibly_unused": [
            {
                "function": node,
                "file": str(result.modules[result.function_index[node][0]].path.relative_to(result.root)).replace("\\", "/"),
                "line": result.function_index[node][2],
            }
            for node in result.unused_functions
            if result.function_index[node][0] in result.modules
        ],
    }


def to_json(result: AnalysisResult, indent: int = 2) -> str:
    return json.dumps(to_dict(result), indent=indent)


def to_markdown(result: AnalysisResult) -> str:
    s = result.summary
    lines = [
        f"# CodeCartographer report: {result.root.name}",
        "",
        "Static analysis output. Repeated runs over unchanged sources",
        "produce identical results.",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Modules | {s['modules']} |",
        f"| Lines of code | {s['loc']:,} |",
        f"| Functions | {s['functions']} |",
        f"| Import edges | {s['import_edges']} |",
        f"| Call edges (resolved) | {s['call_edges']} |",
        f"| Static call resolution | {s['call_resolution']}% |",
        f"| Circular imports | {s['cycles']} |",
        f"| Entry points | {s['entry_points']} |",
        f"| Possibly unused functions | {s['possibly_unused']} |",
        "",
        "## Entry points",
        "",
    ]
    if result.entry_points:
        for entry in result.entry_points:
            info = result.modules[entry]
            guard = " (has `__main__` guard)" if info.has_main_guard else " (not imported anywhere)"
            lines.append(f"- `{entry}`{guard}")
    else:
        lines.append("None detected.")

    lines += ["", "## Circular imports", ""]
    if result.cycles:
        for cycle in result.cycles:
            pretty = " -> ".join(f"`{m}`" for m in cycle) + f" -> `{cycle[0]}`"
            lines.append(f"- {pretty}")
    else:
        lines.append("None.")

    lines += ["", "## Most depended-on modules", "", "| Module | Imported by | Imports |", "|---|---|---|"]
    for mod, ind, outd in result.hotspots[:10]:
        lines.append(f"| `{mod}` | {ind} | {outd} |")

    lines += ["", "## Possibly unused functions", ""]
    if result.unused_functions:
        lines.append("No static callers were found for these functions. Dynamic")
        lines.append("dispatch, reflection, or callers outside the project can still")
        lines.append("reach them, so treat these as candidates to review.")
        lines.append("")
        for node in result.unused_functions:
            mod, qualname, lineno = result.function_index[node]
            path = result.modules[mod].path.relative_to(result.root)
            lines.append(f"- `{qualname}` at {str(path).replace(chr(92), '/')}:{lineno}")
    else:
        lines.append("None; every function has at least one static caller.")

    errors = [(m, i.parse_error) for m, i in sorted(result.modules.items()) if i.parse_error]
    if errors:
        lines += ["", "## Files that failed to parse", ""]
        for mod, err in errors:
            lines.append(f"- `{mod}`: {err}")

    lines.append("")
    return "\n".join(lines)
