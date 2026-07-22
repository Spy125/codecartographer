"""Command-line interface.

    codecarto analyze PATH [options]   analyze a repository and write reports
    codecarto explain PATH FUNCTION    show the call chain reaching FUNCTION
"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from .analyzer import TOP_LEVEL, analyze, explain_path
from .report import to_json, to_markdown
from .webview import to_html


def _print_summary(result) -> None:
    s = result.summary
    print(f"\nCodeCartographer: {result.root}")
    print(f"   {s['modules']} modules, {s['loc']:,} lines, {s['functions']} functions")
    print(f"   {s['import_edges']} import edges, {s['call_edges']} call edges "
          f"({s['call_resolution']}% of calls resolved)")

    print(f"\n   Entry points ({len(result.entry_points)}):")
    for entry in result.entry_points[:8]:
        guard = "__main__ guard" if result.modules[entry].has_main_guard else "never imported"
        print(f"     - {entry}  ({guard})")
    if len(result.entry_points) > 8:
        print(f"     ... and {len(result.entry_points) - 8} more")

    if result.cycles:
        print(f"\n   Circular imports ({len(result.cycles)}):")
        for cycle in result.cycles:
            print("     - " + " -> ".join(cycle) + f" -> {cycle[0]}")
    else:
        print("\n   No circular imports.")

    print("\n   Hotspots (most imported):")
    for mod, ind, _outd in result.hotspots[:5]:
        if ind == 0:
            break
        print(f"     - {mod}  (imported by {ind})")

    if result.unused_functions:
        print(f"\n   Functions with no static callers ({len(result.unused_functions)}):")
        for node in result.unused_functions[:10]:
            mod, qualname, lineno = result.function_index[node]
            rel = result.modules[mod].path.relative_to(result.root)
            print(f"     - {qualname}  ({rel}:{lineno})")
        if len(result.unused_functions) > 10:
            print(f"     ... and {len(result.unused_functions) - 10} more (see report)")
    print()


def cmd_analyze(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    result = analyze(root)
    if not result.modules:
        print(f"error: no Python files found under {root}", file=sys.stderr)
        return 1
    _print_summary(result)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    if args.json or args.all:
        p = out_dir / "report.json"
        p.write_text(to_json(result), encoding="utf-8")
        written.append(p)
    if args.markdown or args.all:
        p = out_dir / "report.md"
        p.write_text(to_markdown(result), encoding="utf-8")
        written.append(p)
    if args.html or args.all:
        p = out_dir / "map.html"
        p.write_text(to_html(result), encoding="utf-8")
        written.append(p)
        if args.open:
            webbrowser.open(p.resolve().as_uri())
    for p in written:
        print(f"   wrote {p}")
    if written:
        print()
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    result = analyze(root)
    error, path = explain_path(result, args.function)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"\nCall chain to {path[-1]} ({len(path) - 1} hop{'s' if len(path) != 2 else ''}):\n")
    for depth, node in enumerate(path):
        mod, qualname, lineno = result.function_index[node]
        rel = result.modules[mod].path.relative_to(result.root)
        label = f"{mod} (top-level)" if qualname == TOP_LEVEL else f"{mod}::{qualname}"
        arrow = "   " * depth + ("-> " if depth else "")
        print(f"  {arrow}{label}   {rel}:{lineno}")
    print()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codecarto",
        description="Static analysis for Python repositories.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_analyze = sub.add_parser("analyze", help="analyze a repository and write reports")
    p_analyze.add_argument("path", help="repository root to analyze")
    p_analyze.add_argument("-o", "--out", default="codecarto-report", help="output directory (default: codecarto-report)")
    p_analyze.add_argument("--json", action="store_true", help="write report.json")
    p_analyze.add_argument("--markdown", action="store_true", help="write report.md")
    p_analyze.add_argument("--html", action="store_true", help="write interactive map.html")
    p_analyze.add_argument("--open", action="store_true", help="open map.html in your browser")
    p_analyze.set_defaults(func=cmd_analyze)

    p_explain = sub.add_parser("explain", help="show the call chain from an entry point to a function")
    p_explain.add_argument("path", help="repository root to analyze")
    p_explain.add_argument("function", help='target function: "name", "Class.method", or "module::name"')
    p_explain.set_defaults(func=cmd_explain)

    return parser


def main(argv: list[str] | None = None) -> int:
    # Windows consoles often default to cp1252; force UTF-8 so non-ASCII
    # output does not raise, and replace anything unencodable.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    # With no format flags, write every format.
    if args.command == "analyze":
        args.all = not (args.json or args.markdown or args.html)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
