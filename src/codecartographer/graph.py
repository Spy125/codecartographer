"""Directed graph and the algorithms used to analyze it.

Implemented without third-party dependencies. The traversals are iterative
rather than recursive so that large repositories do not exceed Python's
recursion limit.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Iterator


@dataclass
class DiGraph:
    """Directed graph backed by successor and predecessor adjacency sets."""

    _succ: dict[str, set[str]] = field(default_factory=dict)
    _pred: dict[str, set[str]] = field(default_factory=dict)

    # -- construction -------------------------------------------------------

    def add_node(self, node: str) -> None:
        self._succ.setdefault(node, set())
        self._pred.setdefault(node, set())

    def add_edge(self, src: str, dst: str) -> None:
        self.add_node(src)
        self.add_node(dst)
        self._succ[src].add(dst)
        self._pred[dst].add(src)

    # -- basic queries ------------------------------------------------------

    @property
    def nodes(self) -> list[str]:
        return list(self._succ)

    def edges(self) -> Iterator[tuple[str, str]]:
        for src, dsts in self._succ.items():
            for dst in sorted(dsts):
                yield src, dst

    def successors(self, node: str) -> set[str]:
        return self._succ.get(node, set())

    def predecessors(self, node: str) -> set[str]:
        return self._pred.get(node, set())

    def out_degree(self, node: str) -> int:
        return len(self._succ.get(node, ()))

    def in_degree(self, node: str) -> int:
        return len(self._pred.get(node, ()))

    def __contains__(self, node: str) -> bool:
        return node in self._succ

    def __len__(self) -> int:
        return len(self._succ)

    # -- algorithms ---------------------------------------------------------

    def strongly_connected_components(self) -> list[list[str]]:
        """Return all strongly connected components using Tarjan's algorithm.

        Components of size 1 without a self-loop are not cycles; callers
        filter accordingly.
        """
        index: dict[str, int] = {}
        lowlink: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        sccs: list[list[str]] = []
        counter = 0

        for start in self._succ:
            if start in index:
                continue
            index[start] = lowlink[start] = counter
            counter += 1
            stack.append(start)
            on_stack.add(start)
            work: list[tuple[str, Iterator[str]]] = [(start, iter(sorted(self._succ[start])))]

            while work:
                node, it = work[-1]
                pushed_child = False
                for succ in it:
                    if succ not in index:
                        index[succ] = lowlink[succ] = counter
                        counter += 1
                        stack.append(succ)
                        on_stack.add(succ)
                        work.append((succ, iter(sorted(self._succ.get(succ, ())))))
                        pushed_child = True
                        break
                    if succ in on_stack:
                        lowlink[node] = min(lowlink[node], index[succ])
                if pushed_child:
                    continue
                work.pop()
                if lowlink[node] == index[node]:
                    component: list[str] = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    sccs.append(component)
                if work:
                    parent = work[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[node])
        return sccs

    def cycles(self) -> list[list[str]]:
        """Return one representative cycle per component, plus self-loops.

        Each cycle is an ordered path [a, b, c] meaning a -> b -> c -> a.
        """
        found: list[list[str]] = []
        for scc in self.strongly_connected_components():
            if len(scc) > 1:
                path = self._cycle_path_within(set(scc))
                if path:
                    found.append(path)
            elif scc[0] in self._succ.get(scc[0], ()):
                found.append([scc[0]])
        return found

    def _cycle_path_within(self, members: set[str]) -> list[str] | None:
        """Find a cycle path within a component by BFS back to the start node."""
        start = sorted(members)[0]
        parents: dict[str, str] = {}
        queue = deque([start])
        seen = {start}
        while queue:
            node = queue.popleft()
            for succ in sorted(self._succ.get(node, ())):
                if succ not in members:
                    continue
                if succ == start:
                    path = [node]
                    while path[-1] != start:
                        path.append(parents[path[-1]])
                    path.reverse()
                    return path
                if succ not in seen:
                    seen.add(succ)
                    parents[succ] = node
                    queue.append(succ)
        return None

    def reachable_from(self, sources: Iterable[str]) -> set[str]:
        """BFS reachability from a set of source nodes."""
        seen: set[str] = set()
        queue: deque[str] = deque()
        for src in sources:
            if src in self._succ and src not in seen:
                seen.add(src)
                queue.append(src)
        while queue:
            node = queue.popleft()
            for succ in self._succ.get(node, ()):
                if succ not in seen:
                    seen.add(succ)
                    queue.append(succ)
        return seen

    def shortest_path(self, src: str, dst: str) -> list[str] | None:
        """BFS shortest path from src to dst, or None if unreachable."""
        if src not in self._succ or dst not in self._succ:
            return None
        if src == dst:
            return [src]
        parents: dict[str, str] = {}
        queue = deque([src])
        seen = {src}
        while queue:
            node = queue.popleft()
            for succ in sorted(self._succ.get(node, ())):
                if succ in seen:
                    continue
                parents[succ] = node
                if succ == dst:
                    path = [dst]
                    while path[-1] != src:
                        path.append(parents[path[-1]])
                    path.reverse()
                    return path
                seen.add(succ)
                queue.append(succ)
        return None

    def topological_order(self) -> list[str] | None:
        """Return a topological ordering, or None if the graph has a cycle."""
        in_deg = {node: self.in_degree(node) for node in self._succ}
        queue = deque(sorted(n for n, d in in_deg.items() if d == 0))
        order: list[str] = []
        while queue:
            node = queue.popleft()
            order.append(node)
            for succ in sorted(self._succ.get(node, ())):
                in_deg[succ] -= 1
                if in_deg[succ] == 0:
                    queue.append(succ)
        if len(order) != len(self._succ):
            return None
        return order
