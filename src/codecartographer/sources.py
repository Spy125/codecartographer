"""Turn whatever the user pointed at into a directory to analyse.

The analyser walks a real directory tree, so every input has to become one
first. A folder already is one. A ``.zip`` is unpacked into a temporary
directory that is removed afterwards, which is what makes "someone sent me
this project" a one-step operation rather than an unpack-then-find-the-root
one.

Nothing here writes outside the temporary directory, and the guards below are
what make that true for an archive from an untrusted source.
"""

from __future__ import annotations

import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

# An archive is allowed to be large, but not unboundedly so: the compressed
# size tells you nothing about the uncompressed one, and a few hundred KB of
# zip can name terabytes of output. Refusing early beats filling the disk.
MAX_UNCOMPRESSED = 500 * 1024 * 1024


class SourceError(RuntimeError):
    """Raised when the input cannot be turned into a directory to analyse.

    The message is written for a CLI user or a dialog box, not a traceback.
    """


def _safe_members(zf: zipfile.ZipFile, dest: Path) -> list[zipfile.ZipInfo]:
    """Return the members worth extracting, rejecting anything that escapes.

    ``extractall`` already strips drive letters, leading separators and ``..``
    segments, so this is a second lock rather than the only one. It is here
    because relying on that behaviour silently means a future reader cannot
    tell whether the archive was trusted, and because it lets an escaping
    archive be reported rather than quietly rewritten to a safe path.
    """
    total = 0
    members = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        target = (dest / info.filename).resolve()
        if not target.is_relative_to(dest.resolve()):
            raise SourceError(
                f"the archive contains an entry that would be written outside "
                f"the extraction directory ({info.filename!r}); refusing to unpack it"
            )
        total += info.file_size
        if total > MAX_UNCOMPRESSED:
            raise SourceError(
                f"the archive expands to more than "
                f"{MAX_UNCOMPRESSED // (1024 * 1024)} MB; refusing to unpack it"
            )
        members.append(info)
    return members


def _project_root(extracted: Path) -> Path:
    """Descend through a single wrapping directory, if there is one.

    Archives made by GitHub, and by right-clicking a folder, hold one directory
    that holds the project. Analysing the wrapper would name the report after a
    temporary directory and hang every module off one useless package level, so
    the wrapper is stepped through when it is the only thing there.
    """
    entries = [p for p in extracted.iterdir() if not p.name.startswith("__MACOSX")]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extracted


@contextmanager
def open_source(path: Path) -> Iterator[Path]:
    """Yield a directory to analyse, cleaning up afterwards if one was made.

    Accepts a directory, which is yielded unchanged, or a ``.zip``, which is
    unpacked into a temporary directory that is removed on the way out. The
    yielded path is the project root, not necessarily the extraction root.
    """
    if path.is_dir():
        yield path
        return

    if not path.exists():
        raise SourceError(f"{path} does not exist")
    if path.suffix.lower() != ".zip":
        raise SourceError(
            f"{path} is neither a directory nor a .zip archive"
        )

    with tempfile.TemporaryDirectory(prefix="codecarto-") as tmp:
        dest = Path(tmp)
        try:
            with zipfile.ZipFile(path) as zf:
                zf.extractall(dest, members=_safe_members(zf, dest))
        except zipfile.BadZipFile as e:
            raise SourceError(f"{path} is not a readable zip archive ({e})") from e
        yield _project_root(dest)
