"""Unit tests for the hand-rolled graph algorithms."""

from codecartographer.graph import DiGraph


def make(edges):
    g = DiGraph()
    for a, b in edges:
        g.add_edge(a, b)
    return g


class TestSCC:
    def test_simple_cycle_is_one_scc(self):
        g = make([("a", "b"), ("b", "c"), ("c", "a")])
        sccs = [sorted(s) for s in g.strongly_connected_components()]
        assert ["a", "b", "c"] in sccs

    def test_dag_has_only_singletons(self):
        g = make([("a", "b"), ("b", "c"), ("a", "c")])
        assert all(len(s) == 1 for s in g.strongly_connected_components())

    def test_two_separate_cycles(self):
        g = make([("a", "b"), ("b", "a"), ("x", "y"), ("y", "x"), ("a", "x")])
        big = [sorted(s) for s in g.strongly_connected_components() if len(s) > 1]
        assert sorted(big) == [["a", "b"], ["x", "y"]]

    def test_deep_chain_does_not_recurse(self):
        # 10k-node chain - would blow the recursion limit if Tarjan were recursive
        g = make([(str(i), str(i + 1)) for i in range(10_000)])
        assert len(g.strongly_connected_components()) == 10_001


class TestCycles:
    def test_reports_ordered_cycle_path(self):
        g = make([("a", "b"), ("b", "c"), ("c", "a"), ("c", "d")])
        cycles = g.cycles()
        assert len(cycles) == 1
        path = cycles[0]
        assert sorted(path) == ["a", "b", "c"]
        # verify the path is a real cycle: consecutive edges + wraparound exist
        for i, node in enumerate(path):
            assert path[(i + 1) % len(path)] in g.successors(node)

    def test_self_loop(self):
        g = make([("a", "a"), ("a", "b")])
        assert g.cycles() == [["a"]]

    def test_no_cycles(self):
        g = make([("a", "b"), ("b", "c")])
        assert g.cycles() == []


class TestReachability:
    def test_reachable(self):
        g = make([("a", "b"), ("b", "c"), ("x", "y")])
        assert g.reachable_from(["a"]) == {"a", "b", "c"}

    def test_unknown_source_ignored(self):
        g = make([("a", "b")])
        assert g.reachable_from(["nope"]) == set()


class TestShortestPath:
    def test_finds_shortest(self):
        g = make([("a", "b"), ("b", "d"), ("a", "c"), ("c", "e"), ("e", "d")])
        assert g.shortest_path("a", "d") == ["a", "b", "d"]

    def test_unreachable_returns_none(self):
        g = make([("a", "b"), ("c", "d")])
        assert g.shortest_path("a", "d") is None

    def test_src_equals_dst(self):
        g = make([("a", "b")])
        assert g.shortest_path("a", "a") == ["a"]


class TestTopo:
    def test_valid_order(self):
        g = make([("a", "b"), ("b", "c"), ("a", "c")])
        order = g.topological_order()
        assert order is not None
        assert order.index("a") < order.index("b") < order.index("c")

    def test_cycle_returns_none(self):
        g = make([("a", "b"), ("b", "a")])
        assert g.topological_order() is None
