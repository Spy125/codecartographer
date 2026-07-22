"""Unit tests for single-file AST extraction."""

import textwrap
from pathlib import Path

from codecartographer.extractor import extract


def ex(source, module="mod", is_package=False):
    return extract(module, Path("mod.py"), is_package, source=textwrap.dedent(source))


class TestImports:
    def test_plain_import(self):
        info = ex("import os\nimport pkg.sub")
        assert [i.target for i in info.imports] == ["os", "pkg.sub"]

    def test_import_as(self):
        info = ex("import numpy as np")
        assert info.imports[0].alias == "np"

    def test_from_import(self):
        info = ex("from pkg.utils import clean, shout")
        targets = [(i.target, i.imported_name) for i in info.imports]
        assert targets == [("pkg.utils", "clean"), ("pkg.utils", "shout")]

    def test_relative_import_sibling(self):
        info = ex("from . import beta", module="pkg.alpha")
        assert info.imports[0].target == "pkg"
        assert info.imports[0].imported_name == "beta"

    def test_relative_import_two_levels(self):
        info = ex("from ..core import engine", module="pkg.sub.mod")
        assert info.imports[0].target == "pkg.core"

    def test_relative_import_from_package_init(self):
        info = ex("from .alpha import ping", module="pkg", is_package=True)
        assert info.imports[0].target == "pkg.alpha"


class TestDefsAndCalls:
    def test_functions_and_methods(self):
        info = ex("""
            def top():
                pass

            class C:
                def method(self):
                    self.other()
                def other(self):
                    pass
        """)
        quals = {f.qualname for f in info.functions}
        assert quals == {"top", "C.method", "C.other"}
        method = next(f for f in info.functions if f.qualname == "C.method")
        assert method.is_method and method.class_name == "C"
        assert [c.callee for c in method.calls] == ["self.other"]

    def test_module_level_calls(self):
        info = ex("import setup\nsetup.run()")
        assert [c.callee for c in info.module_level_calls] == ["setup.run"]

    def test_decorators_recorded(self):
        info = ex("""
            @app.route("/")
            def index():
                pass
        """)
        assert info.functions[0].decorators == ["app.route"]

    def test_main_guard_detected(self):
        info = ex("if __name__ == '__main__':\n    pass")
        assert info.has_main_guard

    def test_no_main_guard(self):
        info = ex("x = 1")
        assert not info.has_main_guard


class TestRobustness:
    def test_syntax_error_recorded_not_raised(self):
        info = ex("def broken(:\n")
        assert info.parse_error is not None
        assert "syntax error" in info.parse_error
