"""Entry point for the packaged executable.

The .exe opens the window, because someone who downloaded a binary rather than
the source is not looking for a command line. A path can be handed to it, so
dropping a folder or a .zip on the icon opens the window with that already
filled in:

    CodeCartographer.exe                  opens the window
    CodeCartographer.exe C:\\src\\myrepo    opens it with that preselected
    CodeCartographer.exe analyze C:\\src    runs the command line instead
    CodeCartographer.exe --help           lists everything

The build is windowed, so it starts with no console attached and Python leaves
sys.stdout as None. print() writes to nothing in that state and does not
complain, which would make the command-line subcommands appear to do nothing
at all. _attach_console reconnects to the terminal that launched the exe
before any of them run.
"""

import sys
from pathlib import Path

from codecartographer.cli import main

# Subcommands, as opposed to a bare path to preselect. Anything starting with a
# dash is argparse's business too.
_COMMANDS = {"analyze", "explain", "gui"}


def _attach_console() -> None:
    """Reconnect stdout and stderr to the calling terminal, on Windows.

    A windowed build has no console of its own. AttachConsole borrows the one
    the user typed into, when there is one; run from Explorer there is not, and
    the call fails harmlessly and output stays discarded, which is the right
    outcome for a double-click.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ATTACH_PARENT_PROCESS = -1
        if not ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            return
        for name, stream in (("stdout", sys.stdout), ("stderr", sys.stderr)):
            if stream is None:
                setattr(sys, name, open("CONOUT$", "w", encoding="utf-8",
                                        errors="replace", buffering=1))
    except (AttributeError, OSError):
        pass


if __name__ == "__main__":
    argv = sys.argv[1:]
    if argv and (argv[0] in _COMMANDS or argv[0].startswith("-")):
        _attach_console()
        sys.exit(main(argv))
    # A bare argument is the thing to analyse, not a command.
    if argv:
        sys.exit(main(["gui", str(Path(argv[0]))]))
    sys.exit(main(["gui"]))
