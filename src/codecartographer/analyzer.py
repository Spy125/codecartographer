"""Cross-file analysis.

Combines the per-file ModuleInfo records into:

- the module dependency graph (imports between files in the project)
- circular imports, via strongly connected components
- entry points: __main__ guards and modules nothing imports
- the most depended-on modules
- a static call graph across the project
- functions with no static callers
- the call chain from an entry point to a given function

Function nodes are identified as "pkg.mod::Class.method", using ::
to separate module from qualified name. The node "pkg.mod::<module>"
represents a module's top-level code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .extractor import ModuleInfo, extract
from .graph import DiGraph
from .walker import discover

TOP_LEVEL = "<module>"

# Conventional entry-point names, excluded from the unused report.
_NEVER_UNUSED = {"main", "run", "cli"}


@dataclass
class AnalysisResult:
    root: Path
    modules: dict[str, ModuleInfo]
    module_graph: DiGraph
    call_graph: DiGraph
    external_imports: dict[str, set[str]]      # module -> external targets
    cycles: list[list[str]]
    entry_points: list[str]
    hotspots: list[tuple[str, int, int]]       # (module, in_degree, out_degree)
    unused_functions: list[str]                # function node ids
    unresolved_calls: int = 0
    resolved_calls: int = 0
    function_index: dict[str, tuple[str, str, int]] = field(default_factory=dict)
    # node id -> (module, qualname, lineno)

    @property
    def summary(self) -> dict:
        return {
            "modules": len(self.modules),
            "loc": sum(m.loc for m in self.modules.values()),
            "functions": len(self.function_index),
            "import_edges": sum(1 for _ in self.module_graph.edges()),
            "call_edges": sum(1 for _ in self.call_graph.edges()),
            "cycles": len(self.cycles),
            "entry_points": len(self.entry_points),
            "possibly_unused": len(self.unused_functions),
            "call_resolution": (
                round(self.resolved_calls / (self.resolved_calls + self.unresolved_calls) * 100, 1)
                if (self.resolved_calls + self.unresolved_calls)
                else 0.0
            ),
        }


def fn_id(module: str, qualname: str) -> str:
    return f"{module}::{qualname}"


def analyze(root: Path) -> AnalysisResult:
    root = Path(root).resolve()
    sources = discover(root)
    modules: dict[str, ModuleInfo] = {}
    for src in sources:
        modules[src.module] = extract(src.module, src.path, src.is_package)

    module_graph, external = _build_module_graph(modules)
    call_graph, function_index, resolved, unresolved = _build_call_graph(modules)

    cycles = module_graph.cycles()
    entry_points = _find_entry_points(modules, module_graph)
    hotspots = sorted(
        ((m, module_graph.in_degree(m), module_graph.out_degree(m)) for m in modules),
        key=lambda t: (-t[1], t[0]),
    )
    unused = _find_unused(modules, call_graph, function_index)

    return AnalysisResult(
        root=root,
        modules=modules,
        module_graph=module_graph,
        call_graph=call_graph,
        external_imports=external,
        cycles=cycles,
        entry_points=entry_points,
        hotspots=hotspots,
        unused_functions=unused,
        resolved_calls=resolved,
        unresolved_calls=unresolved,
        function_index=function_index,
    )


# Module dependency graph

def _resolve_internal(target: str, known: set[str]) -> str | None:
    """Match a dotted import target to a project module by longest prefix.

    "pkg.mod.thing" matches the module "pkg.mod" when "pkg.mod.thing" is not
    itself a module in the project.
    """
    parts = target.split(".")
    for cut in range(len(parts), 0, -1):
        candidate = ".".join(parts[:cut])
        if candidate in known:
            return candidate
    return None


def _build_module_graph(
    modules: dict[str, ModuleInfo],
) -> tuple[DiGraph, dict[str, set[str]]]:
    graph = DiGraph()
    external: dict[str, set[str]] = {m: set() for m in modules}
    known = set(modules)
    for name, info in modules.items():
        graph.add_node(name)
        for imp in info.imports:
            # `from X import y` may refer to the submodule X.y, so try that first.
            candidates = []
            if imp.imported_name:
                candidates.append(f"{imp.target}.{imp.imported_name}")
            candidates.append(imp.target)
            resolved = None
            for cand in candidates:
                resolved = _resolve_internal(cand, known)
                if resolved:
                    break
            if resolved and resolved != name:
                graph.add_edge(name, resolved)
            elif not resolved and imp.target:
                external[name].add(imp.target.split(".")[0])
    return graph, external


# Entry points

def _find_entry_points(modules: dict[str, ModuleInfo], graph: DiGraph) -> list[str]:
    entries = []
    for name, info in modules.items():
        if info.has_main_guard:
            entries.append(name)
        elif (
            graph.in_degree(name) == 0
            and not info.is_package
            and not name.rsplit(".", 1)[-1].startswith("test")
            and name.rsplit(".", 1)[-1] != "conftest"
            and name.rsplit(".", 1)[-1] != "setup"
        ):
            entries.append(name)
    return sorted(set(entries))


# Call graph

def _build_call_graph(
    modules: dict[str, ModuleInfo],
) -> tuple[DiGraph, dict[str, tuple[str, str, int]], int, int]:
    graph = DiGraph()
    function_index: dict[str, tuple[str, str, int]] = {}

    # Pass 1: index every function and build each module's symbol table.
    # symbols[module][local_name] -> function node id  (module-level defs only)
    # class_methods[module][Class] -> {method -> node id}
    symbols: dict[str, dict[str, str]] = {}
    class_methods: dict[str, dict[str, dict[str, str]]] = {}
    module_of_alias: dict[str, dict[str, str]] = {}   # local alias -> internal module
    method_owners: dict[str, list[str]] = {}          # bare method name -> node ids, project-wide

    known = set(modules)
    for name, info in modules.items():
        table: dict[str, str] = {}
        classes: dict[str, dict[str, str]] = {c.name: {} for c in info.classes}
        for fn in info.functions:
            node = fn_id(name, fn.qualname)
            function_index[node] = (name, fn.qualname, fn.lineno)
            graph.add_node(node)
            if "." not in fn.qualname:                     # module-level function
                table[fn.name] = node
            elif fn.class_name and fn.qualname == f"{fn.class_name}.{fn.name}":
                classes.setdefault(fn.class_name, {})[fn.name] = node
                method_owners.setdefault(fn.name, []).append(node)
        # Calling a class invokes its __init__.
        for cls in info.classes:
            init = classes.get(cls.name, {}).get("__init__")
            if init:
                table[cls.name] = init
        symbols[name] = table
        class_methods[name] = classes
        # module top-level pseudo-node
        top = fn_id(name, TOP_LEVEL)
        function_index[top] = (name, TOP_LEVEL, 1)
        graph.add_node(top)

    # Pass 2: bind imported names and module aliases to their definitions.
    imported: dict[str, dict[str, str]] = {m: {} for m in modules}   # alias -> node id
    for name, info in modules.items():
        aliases: dict[str, str] = {}
        for imp in info.imports:
            if imp.imported_name:
                # from X import y  ->  y may be a function in internal module X
                target_mod = _resolve_internal(imp.target, known)
                if target_mod:
                    node = symbols.get(target_mod, {}).get(imp.imported_name)
                    if node:
                        imported[name][imp.alias or imp.imported_name] = node
                    else:
                        # y might itself be a module: from pkg import mod
                        sub = _resolve_internal(f"{imp.target}.{imp.imported_name}", known)
                        if sub:
                            aliases[imp.alias or imp.imported_name] = sub
            else:
                # import X [as a]
                target_mod = _resolve_internal(imp.target, known)
                if target_mod:
                    # ImportRecord.alias is the local binding name, which the
                    # extractor derives as the top package when there is no
                    # `as` clause. Keying the table on that binding is wrong for
                    # a dotted import: `import pkg.mod` binds pkg, not pkg.mod,
                    # and the call is written out in full as pkg.mod.func(). The
                    # table used to map pkg -> pkg.mod, so no call through the
                    # commonest import form resolved and everything it reached
                    # was reported as dead code.
                    if imp.alias and imp.alias != imp.target.split(".")[0]:
                        aliases[imp.alias] = target_mod   # import X.Y as a
                    else:
                        aliases[imp.target] = target_mod  # import X.Y
        module_of_alias[name] = aliases

    # Pass 3: resolve call sites against the tables built above.
    resolved_count = 0
    unresolved_count = 0

    def resolve_call(mod: str, caller_class: str | None, callee: str) -> str | None:
        parts = callee.split(".")
        head, rest = parts[0], parts[1:]
        # self.method() / cls.method()
        if head in ("self", "cls") and caller_class and rest:
            node = class_methods.get(mod, {}).get(caller_class, {}).get(rest[0])
            if node:
                return node
            return None
        if not rest:
            # bare name: local def, imported function, or a class constructor
            return symbols.get(mod, {}).get(head) or imported.get(mod, {}).get(head)
        # dotted: alias.func(), or the full pkg.mod.func() left by a plain
        # import. Try the longest prefix first so that pkg.mod beats pkg when
        # both were imported and both name a module in the project.
        alias_table = module_of_alias.get(mod, {})
        for cut in range(len(parts) - 1, 0, -1):
            target_mod = alias_table.get(".".join(parts[:cut]))
            if not target_mod:
                continue
            tail = parts[cut:]
            if len(tail) == 1:
                node = symbols.get(target_mod, {}).get(tail[0])
            else:
                # alias.Class.method or alias.sub.func; try a class method.
                node = class_methods.get(target_mod, {}).get(tail[0], {}).get(tail[1])
            if node:
                return node
            break
        # ClassName.method() called directly in the same module
        node = class_methods.get(mod, {}).get(head, {}).get(rest[0])
        if node:
            return node
        # Fallback: a call like x.foo() on an untyped local can only be
        # resolved if exactly one class in the project defines foo.
        owners = method_owners.get(parts[-1])
        if owners and len(owners) == 1:
            return owners[0]
        return None

    for name, info in modules.items():
        for fn in info.functions:
            caller = fn_id(name, fn.qualname)
            for call in fn.calls:
                target = resolve_call(name, fn.class_name, call.callee)
                if target:
                    graph.add_edge(caller, target)
                    resolved_count += 1
                else:
                    unresolved_count += 1
        top = fn_id(name, TOP_LEVEL)
        for call in info.module_level_calls:
            target = resolve_call(name, None, call.callee)
            if target:
                graph.add_edge(top, target)
                resolved_count += 1
            else:
                unresolved_count += 1

    return graph, function_index, resolved_count, unresolved_count


# Unused functions

def _find_unused(
    modules: dict[str, ModuleInfo],
    call_graph: DiGraph,
    function_index: dict[str, tuple[str, str, int]],
) -> list[str]:
    unused = []
    for node, (mod, qualname, _lineno) in function_index.items():
        if qualname == TOP_LEVEL:
            continue
        bare = qualname.rsplit(".", 1)[-1]
        if bare.startswith("__") and bare.endswith("__"):
            continue                                # invoked implicitly
        if bare.startswith("test_") or bare in _NEVER_UNUSED:
            continue
        info = modules.get(mod)
        if info:
            fn = next((f for f in info.functions if f.qualname == qualname), None)
            if fn and fn.decorators:
                continue                            # likely invoked by a framework
            if fn and fn.is_method and fn.class_name:
                # skip methods on classes with internal bases (may override)
                cls = next((c for c in info.classes if c.name == fn.class_name), None)
                if cls and cls.bases:
                    continue
        if call_graph.in_degree(node) == 0:
            unused.append(node)
    return sorted(unused)


# Call chain lookup

def explain_path(result: AnalysisResult, target: str) -> tuple[str | None, list[str]]:
    """Return the shortest call chain from an entry point to a function.

    The target may be a full node id ("mod::func") or a bare name, which is
    resolved when it matches exactly one function.

    Returns (error_message, path); error_message is None on success.
    """
    candidates = _match_function(result, target)
    if not candidates:
        return f"no function matching {target!r} found", []
    if len(candidates) > 1:
        listing = ", ".join(sorted(candidates)[:8])
        return f"ambiguous target; matches: {listing}", []
    dest = candidates[0]

    entry_nodes = [fn_id(m, TOP_LEVEL) for m in result.entry_points]
    best: list[str] | None = None
    for src in entry_nodes:
        path = result.call_graph.shortest_path(src, dest)
        if path and (best is None or len(path) < len(best)):
            best = path
    if best is None:
        return f"{dest} is not reachable from any entry point in the call graph", []
    return None, best


def _match_function(result: AnalysisResult, target: str) -> list[str]:
    if target in result.function_index:
        return [target]
    matches = [
        node
        for node, (_mod, qualname, _ln) in result.function_index.items()
        if qualname == target or qualname.rsplit(".", 1)[-1] == target or node.endswith(f"::{target}")
    ]
    return matches
