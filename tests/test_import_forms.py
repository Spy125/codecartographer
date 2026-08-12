"""Call resolution across the three ways of importing a module.

`import pkg.mod` binds only `pkg`, so the extractor records the local binding
name as "pkg" while calls through it are written out in full as
`pkg.mod.func()`. Keying the alias table on that binding mapped pkg -> pkg.mod,
which matched nothing: every call through the commonest import form went
unresolved, and the functions on the far side were reported as dead code.
"""

from pathlib import Path

import pytest

from codecartographer.analyzer import analyze, fn_id

FIXTURE = Path(__file__).parent / "fixtures" / "import_forms"


@pytest.fixture(scope="module")
def result():
    return analyze(FIXTURE)


def _edges(result):
    return set(result.call_graph.edges())


class TestCallResolution:
    def test_plain_dotted_import_resolves(self, result):
        assert (fn_id("plain", "uses_dotted_path"),
                fn_id("pkg.utils", "helper")) in _edges(result)

    def test_plain_dotted_import_resolves_a_class_method(self, result):
        assert (fn_id("plain", "uses_dotted_class"),
                fn_id("pkg.utils", "Thing.act")) in _edges(result)

    def test_aliased_import_resolves(self, result):
        assert (fn_id("aliased", "uses_alias"),
                fn_id("pkg.utils", "only_via_alias")) in _edges(result)

    def test_from_import_with_alias_resolves(self, result):
        assert (fn_id("from_form", "uses_from_alias"),
                fn_id("pkg.utils", "helper")) in _edges(result)

    def test_every_call_in_the_fixture_resolves(self, result):
        assert result.unresolved_calls == 0
        assert result.resolved_calls == 4


class TestUnusedReporting:
    def test_functions_reached_through_a_plain_import_are_not_dead(self, result):
        assert fn_id("pkg.utils", "helper") not in result.unused_functions
        assert fn_id("pkg.utils", "Thing.act") not in result.unused_functions

    def test_functions_reached_through_an_alias_are_not_dead(self, result):
        assert fn_id("pkg.utils", "only_via_alias") not in result.unused_functions

    def test_the_callers_themselves_are_still_reported(self, result):
        # Nothing calls these, so they remain the honest positives.
        assert fn_id("plain", "uses_dotted_path") in result.unused_functions
        assert fn_id("aliased", "uses_alias") in result.unused_functions


class TestExistingFixturesUnaffected:
    def test_dead_repo_still_finds_its_dead_function(self):
        # The fix must not stop genuinely uncalled functions being reported.
        dead = analyze(Path(__file__).parent / "fixtures" / "dead_repo")
        assert dead.unused_functions == [fn_id("helpers", "orphan")]
