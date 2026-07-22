"""CLI smoke tests: run the real commands against fixtures."""

from pathlib import Path

from codecartographer.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


def test_analyze_writes_all_reports(tmp_path, capsys):
    rc = main(["analyze", str(FIXTURES / "simple_repo"), "-o", str(tmp_path)])
    assert rc == 0
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "report.md").exists()
    assert (tmp_path / "map.html").exists()
    out = capsys.readouterr().out
    assert "3 modules" in out
    assert "No circular imports" in out


def test_analyze_flags_cycle(tmp_path, capsys):
    rc = main(["analyze", str(FIXTURES / "cyclic_repo"), "-o", str(tmp_path), "--json"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Circular imports" in out
    assert "pkg.alpha" in out and "pkg.beta" in out


def test_html_is_self_contained(tmp_path):
    main(["analyze", str(FIXTURES / "simple_repo"), "-o", str(tmp_path), "--html"])
    html = (tmp_path / "map.html").read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html  # zero external resources
    assert "CodeCartographer" in html


def test_explain_command(capsys):
    rc = main(["explain", str(FIXTURES / "dead_repo"), "used"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "helpers::used" in out


def test_explain_unknown_function(capsys):
    rc = main(["explain", str(FIXTURES / "dead_repo"), "nope_nope"])
    assert rc == 1


def test_analyze_missing_dir():
    rc = main(["analyze", "Z:/definitely/not/a/dir"])
    assert rc == 2
