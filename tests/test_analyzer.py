"""End-to-end tests over the fixture repos with known ground truth."""

from pathlib import Path

import pytest

from codecartographer.analyzer import analyze, explain_path, fn_id, TOP_LEVEL

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def simple():
    return analyze(FIXTURES / "simple_repo")


@pytest.fixture(scope="module")
def cyclic():
    return analyze(FIXTURES / "cyclic_repo")


@pytest.fixture(scope="module")
def dead():
    return analyze(FIXTURES / "dead_repo")


class TestSimpleRepo:
    def test_modules_discovered(self, simple):
        assert set(simple.modules) == {"app", "utils", "models"}

    def test_import_edges(self, simple):
        assert set(simple.module_graph.edges()) == {("app", "utils"), ("app", "models")}

    def test_entry_point_is_app(self, simple):
        assert simple.entry_points == ["app"]
        assert simple.modules["app"].has_main_guard

    def test_no_cycles(self, simple):
        assert simple.cycles == []

    def test_call_graph_resolves_cross_module_call(self, simple):
        # app.build_user calls utils.clean via the module alias
        assert fn_id("utils", "clean") in simple.call_graph.successors(fn_id("app", "build_user"))

    def test_constructor_call_resolves_to_init(self, simple):
        # User(cleaned) should resolve to models::User.__init__
        assert fn_id("models", "User.__init__") in simple.call_graph.successors(fn_id("app", "build_user"))

    def test_intra_module_call(self, simple):
        # utils.shout calls utils.clean
        assert fn_id("utils", "clean") in simple.call_graph.successors(fn_id("utils", "shout"))

    def test_explain_path_reaches_greet(self, simple):
        error, path = explain_path(simple, "greet")
        assert error is None
        assert path[0] == fn_id("app", TOP_LEVEL)
        assert path[-1] == fn_id("models", "User.greet")


class TestCyclicRepo:
    def test_cycle_detected(self, cyclic):
        assert len(cyclic.cycles) == 1
        assert sorted(cyclic.cycles[0]) == ["pkg.alpha", "pkg.beta"]

    def test_cycle_path_is_real(self, cyclic):
        path = cyclic.cycles[0]
        g = cyclic.module_graph
        for i, node in enumerate(path):
            assert path[(i + 1) % len(path)] in g.successors(node)

    def test_main_is_entry(self, cyclic):
        assert "main" in cyclic.entry_points

    def test_relative_import_resolved(self, cyclic):
        # beta uses `from . import alpha`
        assert "pkg.alpha" in cyclic.module_graph.successors("pkg.beta")


class TestDeadRepo:
    def test_orphan_flagged(self, dead):
        assert fn_id("helpers", "orphan") in dead.unused_functions

    def test_called_functions_not_flagged(self, dead):
        assert fn_id("helpers", "used") not in dead.unused_functions
        assert fn_id("helpers", "internal") not in dead.unused_functions

    def test_main_never_flagged(self, dead):
        assert fn_id("main", "main") not in dead.unused_functions


class TestDeterminism:
    def test_same_repo_same_answer(self):
        """The whole thesis: two runs produce identical output."""
        from codecartographer.report import to_dict

        a = to_dict(analyze(FIXTURES / "cyclic_repo"))
        b = to_dict(analyze(FIXTURES / "cyclic_repo"))
        a.pop("generated"), b.pop("generated")  # timestamps differ, everything else must not
        assert a == b


class TestExplainErrors:
    def test_unknown_function(self, simple):
        error, path = explain_path(simple, "does_not_exist")
        assert error is not None and path == []
