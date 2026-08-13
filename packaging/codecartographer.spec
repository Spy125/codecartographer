# PyInstaller build for the Windows executable.
#
# Build with:  pyinstaller packaging/codecartographer.spec --noconfirm
#
# This is a one-file build, which is the opposite of the call echolock makes,
# and for the opposite reason. The whole program is the standard library plus
# tkinter: there is no numpy, no native audio stack, nothing to unpack but
# Python itself. A one-file build of it comes to roughly 10 MB and starts in
# well under a second, so the single-file convenience costs nothing measurable.
# A project that grows a heavy dependency should revisit this.
#
# The analyser is pure `ast` from the standard library, so nothing needs to be
# collected by hand and the excludes below are all things that arrive as
# somebody else's dependency rather than ours.

a = Analysis(
    ["entry.py"],
    pathex=["../src"],
    binaries=[],
    datas=[],
    # cli imports the window lazily so that `codecarto analyze` never pays for
    # loading tkinter. PyInstaller finds modules by walking import statements,
    # so a deferred import is one it cannot see and has to be named here.
    hiddenimports=[
        "codecartographer.gui",
        "codecartographer.sources",
    ],
    hookspath=[],
    # None of this is imported by the application; it arrives as a dependency
    # of a dependency, and each entry costs download size and startup scan time.
    excludes=[
        "numpy",
        "scipy",
        "pytest",
        "matplotlib",
        "PIL",
        "pandas",
        "IPython",
        "notebook",
        "setuptools",
        "pip",
        "pydoc_data",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CodeCartographer",
    debug=False,
    strip=False,
    upx=False,
    # No console: this opens a window, and a terminal flashing up behind it
    # looks broken. entry.py borrows the calling terminal when it is handed a
    # subcommand, so the command line still prints.
    console=False,
    disable_windowed_traceback=False,
)
