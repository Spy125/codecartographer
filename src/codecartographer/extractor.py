"""Per-file AST extraction.

Parses a source file once and collects the imports, function and class
definitions, call sites, and ``if __name__ == "__main__"`` guard.

Cross-file name resolution is handled by the analyzer, not here.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ImportRecord:
    """An import statement, resolved to an absolute dotted target."""

    target: str                        # dotted path, e.g. "pkg.utils"
    lineno: int
    imported_name: str | None = None   # the y in `from X import y`; may be a module
    alias: str | None = None           # local binding name, e.g. np for numpy


@dataclass
class CallRecord:
    """A call site, storing the callee text as written (e.g. "utils.load")."""

    callee: str
    lineno: int


@dataclass
class FunctionInfo:
    """A function or method definition."""

    name: str              # bare name
    qualname: str          # "Class.method" for methods, otherwise "func"
    lineno: int
    is_method: bool
    class_name: str | None
    decorators: list[str] = field(default_factory=list)
    calls: list[CallRecord] = field(default_factory=list)


@dataclass
class ClassInfo:
    name: str
    lineno: int
    bases: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)


@dataclass
class ModuleInfo:
    """Everything extracted from one source file."""

    module: str
    path: Path
    is_package: bool
    loc: int = 0
    imports: list[ImportRecord] = field(default_factory=list)
    functions: list[FunctionInfo] = field(default_factory=list)
    classes: list[ClassInfo] = field(default_factory=list)
    module_level_calls: list[CallRecord] = field(default_factory=list)
    has_main_guard: bool = False
    parse_error: str | None = None


def _dotted_name(node: ast.AST) -> str | None:
    """Convert a Name or Attribute chain into dotted text (a.b.c)."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _resolve_relative(module: str, is_package: bool, level: int, target: str | None) -> str | None:
    """Resolve a relative import such as `from ..x import y` to a dotted path."""
    parts = module.split(".")
    pkg_parts = parts if is_package else parts[:-1]
    # Each level beyond the first moves one package further up.
    climb = level - 1
    if climb > len(pkg_parts):
        return None  # resolves above the repository root
    base = pkg_parts[: len(pkg_parts) - climb]
    if target:
        base = base + target.split(".")
    return ".".join(base) if base else None


class _ModuleVisitor(ast.NodeVisitor):
    """Visitor that populates a ModuleInfo in a single pass."""

    def __init__(self, info: ModuleInfo) -> None:
        self.info = info
        # Enclosing scopes as (kind, name) where kind is "class" or "func".
        self._stack: list[tuple[str, str]] = []
        self._func_stack: list[FunctionInfo] = []

    # -- imports ------------------------------------------------------------

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            self.info.imports.append(
                ImportRecord(target=a.name, lineno=node.lineno, alias=a.asname or a.name.split(".")[0])
            )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0:
            base = node.module
        else:
            base = _resolve_relative(self.info.module, self.info.is_package, node.level, node.module)
            if base is None:
                self.generic_visit(node)
                return
        for a in node.names:
            if a.name == "*":
                self.info.imports.append(ImportRecord(target=base or "", lineno=node.lineno))
                continue
            self.info.imports.append(
                ImportRecord(
                    target=base or a.name,
                    lineno=node.lineno,
                    imported_name=a.name if base else None,
                    alias=a.asname or a.name,
                )
            )
        self.generic_visit(node)

    # -- definitions --------------------------------------------------------

    def _current_class(self) -> str | None:
        """Return the class name if the innermost scope is a class, else None."""
        if self._stack and self._stack[-1][0] == "class":
            return self._stack[-1][1]
        return None

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        class_name = self._current_class()
        qual_parts = [name for _, name in self._stack] + [node.name]
        decorators = []
        for dec in node.decorator_list:
            # A decorator with arguments is a Call; its name lives on .func.
            target = dec.func if isinstance(dec, ast.Call) else dec
            name = _dotted_name(target)
            if name:
                decorators.append(name)
        fn = FunctionInfo(
            name=node.name,
            qualname=".".join(qual_parts),
            lineno=node.lineno,
            is_method=class_name is not None,
            class_name=class_name,
            decorators=decorators,
        )
        self.info.functions.append(fn)
        self._stack.append(("func", node.name))
        self._func_stack.append(fn)
        self.generic_visit(node)
        self._func_stack.pop()
        self._stack.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        cls = ClassInfo(
            name=node.name,
            lineno=node.lineno,
            bases=[b for b in (_dotted_name(base) for base in node.bases) if b],
            methods=[
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ],
        )
        self.info.classes.append(cls)
        self._stack.append(("class", node.name))
        self.generic_visit(node)
        self._stack.pop()

    # -- calls --------------------------------------------------------------

    def visit_Call(self, node: ast.Call) -> None:
        callee = _dotted_name(node.func)
        if callee:
            record = CallRecord(callee=callee, lineno=node.lineno)
            if self._func_stack:
                self._func_stack[-1].calls.append(record)
            else:
                self.info.module_level_calls.append(record)
        self.generic_visit(node)

    # -- entry-point guard ---------------------------------------------------

    def visit_If(self, node: ast.If) -> None:
        test = node.test
        if (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__"
        ):
            self.info.has_main_guard = True
        self.generic_visit(node)


def extract(module: str, path: Path, is_package: bool, source: str | None = None) -> ModuleInfo:
    """Parse a file and return its ModuleInfo.

    Unreadable files and syntax errors are recorded on the result rather
    than raised, so one bad file cannot abort a whole run.
    """
    info = ModuleInfo(module=module, path=path, is_package=is_package)
    if source is None:
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            info.parse_error = f"unreadable: {exc}"
            return info
    info.loc = len(source.splitlines())
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        info.parse_error = f"syntax error: line {exc.lineno}: {exc.msg}"
        return info
    _ModuleVisitor(info).visit(tree)
    return info
