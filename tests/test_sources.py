"""A repository reaches the analyser as a folder or as a zip.

The zip path exists so that "someone sent me this project" is one step. That
means unpacking an archive whose contents were not necessarily written by a
friend, so the guards against escaping the extraction directory are tested
here alongside the happy path.
"""

import zipfile

import pytest

from codecartographer.analyzer import analyze
from codecartographer.cli import main
from codecartographer.sources import MAX_UNCOMPRESSED, SourceError, open_source

FILES = {"app.py": "import utils\n\n\ndef main():\n    return utils.clean(' a ')\n",
         "utils.py": "def clean(t):\n    return t.strip()\n"}


def _zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, body in entries.items():
            z.writestr(name, body)
    return path


class TestDirectories:
    def test_a_directory_is_yielded_unchanged(self, tmp_path):
        with open_source(tmp_path) as root:
            assert root == tmp_path

    def test_a_missing_path_is_reported(self, tmp_path):
        with pytest.raises(SourceError, match="does not exist"):
            with open_source(tmp_path / "nope"):
                pass

    def test_a_non_zip_file_is_reported(self, tmp_path):
        f = tmp_path / "notes.txt"
        f.write_text("hello")
        with pytest.raises(SourceError, match="neither a directory nor a .zip"):
            with open_source(f):
                pass


class TestArchives:
    def test_a_flat_zip_is_unpacked(self, tmp_path):
        z = _zip(tmp_path / "flat.zip", FILES)
        with open_source(z) as root:
            assert sorted(p.name for p in root.glob("*.py")) == ["app.py", "utils.py"]

    def test_a_single_wrapping_directory_is_stepped_through(self, tmp_path):
        # What GitHub's "Download ZIP" and a right-click "Compress" both produce.
        z = _zip(tmp_path / "wrapped.zip", {f"proj-main/{k}": v for k, v in FILES.items()})
        with open_source(z) as root:
            assert root.name == "proj-main"
            assert sorted(p.name for p in root.glob("*.py")) == ["app.py", "utils.py"]

    def test_two_top_level_entries_are_not_stepped_through(self, tmp_path):
        z = _zip(tmp_path / "two.zip", {"a/app.py": FILES["app.py"], "b/utils.py": FILES["utils.py"]})
        with open_source(z) as root:
            assert sorted(p.name for p in root.iterdir()) == ["a", "b"]

    def test_the_temporary_tree_is_removed_afterwards(self, tmp_path):
        z = _zip(tmp_path / "flat.zip", FILES)
        with open_source(z) as root:
            assert root.exists()
        assert not root.exists()

    def test_a_corrupt_archive_is_reported(self, tmp_path):
        bad = tmp_path / "corrupt.zip"
        bad.write_bytes(b"this is not a zip")
        with pytest.raises(SourceError, match="not a readable zip"):
            with open_source(bad):
                pass


class TestArchivesThatMisbehave:
    """An archive is untrusted input; these are the ways it can lie."""

    @pytest.mark.parametrize("name", ["../escaped.py", "../../escaped.py",
                                      "ok/../../escaped.py"])
    def test_an_entry_escaping_the_extraction_directory_is_refused(self, tmp_path, name):
        z = _zip(tmp_path / "evil.zip", {name: "x = 1\n"})
        with pytest.raises(SourceError, match="outside the extraction directory"):
            with open_source(z):
                pass
        assert not (tmp_path.parent / "escaped.py").exists()

    def test_an_archive_that_expands_too_far_is_refused(self, tmp_path):
        z = tmp_path / "bomb.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            # Compresses to almost nothing; the guard reads the declared size.
            f.writestr("big.py", "\0" * (MAX_UNCOMPRESSED + 1))
        with pytest.raises(SourceError, match="refusing to unpack"):
            with open_source(z):
                pass


class TestEndToEnd:
    def test_analysing_a_zip_matches_analysing_the_folder(self, tmp_path):
        src = tmp_path / "proj"
        src.mkdir()
        for name, body in FILES.items():
            (src / name).write_text(body)
        z = _zip(tmp_path / "proj.zip", {f"proj/{k}": v for k, v in FILES.items()})

        from_dir = analyze(src)
        with open_source(z) as root:
            from_zip = analyze(root)
        assert from_zip.summary == from_dir.summary
        assert sorted(from_zip.modules) == sorted(from_dir.modules)

    def test_the_cli_accepts_a_zip(self, tmp_path, capsys):
        z = _zip(tmp_path / "proj.zip", {f"proj/{k}": v for k, v in FILES.items()})
        code = main(["analyze", str(z), "--json", "-o", str(tmp_path / "out")])
        assert code == 0
        assert (tmp_path / "out" / "report.json").exists()

    def test_the_summary_names_the_input_not_the_temporary_directory(self, tmp_path, capsys):
        z = _zip(tmp_path / "proj.zip", {f"proj/{k}": v for k, v in FILES.items()})
        main(["analyze", str(z), "--json", "-o", str(tmp_path / "out")])
        out = capsys.readouterr().out
        assert str(z) in out
        assert "codecarto-" not in out.split("wrote")[0]
