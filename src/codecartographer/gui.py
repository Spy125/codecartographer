"""Desktop front door: pick a repository, analyse it, open the map.

The map is a static HTML file, so it cannot go and read your disk; something
native has to choose the tree first. That is all this window is. It picks a
folder or a ``.zip``, runs the same :func:`analyzer.analyze` the command line
runs, writes the same reports, and hands the interesting part over to the
browser, where the map, findings and explain views live.

It is built on tkinter, which ships with Python, so the desktop picker keeps
the project's promise of no runtime dependencies.

Analysis blocks for as long as it takes to parse every file in the tree, so it
runs on a worker thread and reports back through a queue that the Tk event
loop polls. Doing it inline freezes the window for the whole run, which on a
large repository looks exactly like a crash.
"""

from __future__ import annotations

import ctypes
import json
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog

from .analyzer import analyze
from .report import to_json, to_markdown
from .sources import SourceError, open_source
from .webview import to_html

BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
SOFT = "#21262d"
TEXT = "#e6edf3"
DIM = "#8b949e"
FAINT = "#6e7681"
ACCENT = "#58a6ff"
ENTRY = "#e3b341"
CYCLE = "#f85149"
OK = "#3fb950"

FONT = "Segoe UI"
MONO = "Consolas"

RECENT_PATH = Path.home() / ".codecarto" / "recent.json"
MAX_RECENT = 6

# Desktop Window Manager attributes. Tk draws the client area but not the
# title bar, which Windows paints in the system light theme by default: a
# white caption above a near-black window, which reads as two applications
# stacked rather than one. These ask the compositor to paint it to match.
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19   # builds before 1903 numbered it 19
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36


def _colorref(hex_colour: str) -> int:
    """#rrggbb -> the 0x00bbggrr integer Win32 expects."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return (b << 16) | (g << 8) | r


def _blend_titlebar(window: tk.Tk) -> None:
    """Paint the title bar to match the window, where the OS allows it.

    Two separate capabilities, requested in order of how long they have
    existed. Dark mode has been available since Windows 10 1809 and gets a
    dark caption; an exact caption colour needs Windows 11 22000+ and is what
    actually makes the seam disappear. Everything here is best-effort: on
    macOS, Linux, or an older Windows the window simply keeps the system
    caption, which is correct rather than broken.
    """
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()   # the HWND does not exist before this
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        dwm = ctypes.windll.dwmapi

        def _set(attr: int, value: int) -> bool:
            v = ctypes.c_int(value)
            return dwm.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0

        if not _set(_DWMWA_USE_IMMERSIVE_DARK_MODE, 1):
            _set(_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, 1)
        # The caption is given the same colour as the app's own header bar, so
        # the two read as one surface the way they do in the reference design.
        _set(_DWMWA_CAPTION_COLOR, _colorref(PANEL))
        _set(_DWMWA_TEXT_COLOR, _colorref(DIM))
        _set(_DWMWA_BORDER_COLOR, _colorref(PANEL))
    except (AttributeError, OSError):
        # No dwmapi, or a Windows too old to know the attribute. Not fatal.
        pass


def _load_recent() -> list[dict]:
    """Recently analysed trees, newest first.

    A corrupt or unreadable file is treated as an empty history rather than an
    error: this is a convenience list, and failing to open the window over it
    would be absurd.
    """
    try:
        data = json.loads(RECENT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _save_recent(entries: list[dict]) -> None:
    try:
        RECENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RECENT_PATH.write_text(json.dumps(entries[:MAX_RECENT], indent=1), encoding="utf-8")
    except OSError:
        # Losing the history is not worth interrupting a successful analysis.
        pass


class App:
    def __init__(self, root: tk.Tk, preselect: Path | None = None):
        self.root = root
        self.queue: queue.Queue = queue.Queue()
        self.busy = False
        self.recent = _load_recent()

        root.title("CodeCartographer")
        root.configure(bg=BG)
        root.geometry("880x600")
        root.minsize(720, 520)
        _blend_titlebar(root)

        self.path_var = tk.StringVar(value=str(preselect) if preselect else "")
        self.out_var = tk.StringVar(value="codecarto-report")
        self.want_html = tk.BooleanVar(value=True)
        self.want_json = tk.BooleanVar(value=True)
        self.want_md = tk.BooleanVar(value=True)
        self.want_open = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="")

        self._build()
        self.root.after(80, self._pump)

    # ---------- layout ----------

    def _build(self) -> None:
        head = tk.Frame(self.root, bg=PANEL, height=46)
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text="CodeCartographer", bg=PANEL, fg=ACCENT,
                 font=(FONT, 13, "bold")).pack(side="left", padx=16)
        tk.Label(head, text="no runtime dependencies · stdlib ast", bg=PANEL, fg=FAINT,
                 font=(MONO, 9)).pack(side="right", padx=16)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True, padx=(24, 12), pady=20)
        right = tk.Frame(body, bg=BG, width=250)
        right.pack(side="right", fill="y", padx=(12, 24), pady=20)
        right.pack_propagate(False)

        # -- source
        self._kicker(left, "Repository root")
        row = tk.Frame(left, bg=BG)
        row.pack(fill="x", pady=(6, 4))
        self.entry = tk.Entry(row, textvariable=self.path_var, bg=PANEL, fg=TEXT,
                              insertbackground=TEXT, relief="flat", font=(MONO, 10),
                              highlightthickness=1, highlightbackground=BORDER,
                              highlightcolor=ACCENT)
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self._button(row, "Folder…", self._pick_folder, primary=False).pack(side="left", padx=(8, 0))
        self._button(row, "Zip…", self._pick_zip, primary=False).pack(side="left", padx=(6, 0))
        tk.Label(left, text="a project folder, or a .zip of one · venvs, caches and build dirs skipped",
                 bg=BG, fg=FAINT, font=(MONO, 8), anchor="w").pack(fill="x")

        # -- recent
        self._kicker(left, "Recent", pady=(22, 6))
        self.recent_box = tk.Frame(left, bg=BG)
        self.recent_box.pack(fill="x")
        self._draw_recent()

        # -- results, filling whatever is left so the window is never mostly void
        self._kicker(left, "Result", pady=(22, 6))
        card = tk.Frame(left, bg=PANEL, highlightthickness=1,
                        highlightbackground=BORDER, highlightcolor=BORDER)
        card.pack(fill="both", expand=True)
        self.status_label = tk.Label(card, textvariable=self.status, bg=PANEL, fg=DIM,
                                     font=(MONO, 10), anchor="nw", justify="left",
                                     wraplength=470, padx=16, pady=14)
        self.status_label.pack(fill="both", expand=True)
        self._say("Choose a folder or a .zip, then Analyze.\n"
                  "The summary lands here and the map opens in your browser.", FAINT)

        # -- output column
        self._kicker(right, "Output")
        for var, label in ((self.want_html, "map.html"),
                           (self.want_json, "report.json"),
                           (self.want_md, "report.md")):
            self._check(right, var, label)
        tk.Frame(right, bg=SOFT, height=1).pack(fill="x", pady=(12, 12))
        self._check(right, self.want_open, "open the map when done")

        tk.Label(right, text="into", bg=BG, fg=DIM, font=(MONO, 9), anchor="w").pack(fill="x", pady=(16, 2))
        tk.Entry(right, textvariable=self.out_var, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=(MONO, 10), highlightthickness=1,
                 highlightbackground=BORDER, highlightcolor=ACCENT).pack(fill="x", ipady=5)

        self.go = self._button(right, "Analyze", self._start, primary=True)
        self.go.pack(fill="x", side="bottom")
        tk.Label(right, text="reproducible: two runs, identical output", bg=BG, fg=FAINT,
                 font=(MONO, 8)).pack(side="bottom", pady=(0, 8))

    def _kicker(self, parent, text, pady=(0, 0)):
        tk.Label(parent, text=text.upper(), bg=BG, fg=DIM, font=(MONO, 8, "bold"),
                 anchor="w").pack(fill="x", pady=pady)

    def _check(self, parent, var, label):
        tk.Checkbutton(parent, text=label, variable=var, bg=BG, fg=TEXT, font=(MONO, 10),
                       selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
                       highlightthickness=0, bd=0, anchor="w").pack(fill="x", pady=2)

    def _button(self, parent, label, command, primary):
        return tk.Button(
            parent, text=label, command=command, relief="flat", bd=0, cursor="hand2",
            font=(FONT, 10, "bold" if primary else "normal"),
            bg=ACCENT if primary else PANEL, fg="#08121f" if primary else TEXT,
            activebackground="#79b8ff" if primary else SOFT,
            activeforeground="#08121f" if primary else TEXT,
            padx=14, pady=8 if primary else 5,
        )

    def _draw_recent(self) -> None:
        for child in self.recent_box.winfo_children():
            child.destroy()
        self.recent_box.configure(bg=BG)
        if not self.recent:
            tk.Label(self.recent_box, text="Nothing analysed yet.", bg=BG, fg=FAINT,
                     font=(MONO, 9), anchor="w").pack(fill="x", pady=(2, 0))
            return
        # A one-pixel gap between rows, drawn by letting the container show
        # through, which is why it only takes the divider colour when it has
        # rows to divide.
        self.recent_box.configure(bg=SOFT)
        for item in self.recent[:MAX_RECENT]:
            row = tk.Frame(self.recent_box, bg=BG, cursor="hand2")
            row.pack(fill="x", pady=(0, 1))
            name = tk.Label(row, text=item.get("name", "?"), bg=BG, fg=TEXT,
                            font=(MONO, 10), anchor="w")
            name.pack(side="left", padx=14, pady=9)
            cyc = item.get("cycles", 0)
            state = tk.Label(row, text="no cycles" if not cyc else f"{cyc} cycles",
                             bg=BG, fg=OK if not cyc else CYCLE, font=(MONO, 9))
            state.pack(side="right", padx=14)
            mods = tk.Label(row, text=f"{item.get('modules', 0)} modules", bg=BG, fg=DIM,
                            font=(MONO, 9))
            mods.pack(side="right", padx=8)
            for w in (row, name, state, mods):
                w.bind("<Button-1>", lambda _e, p=item.get("path", ""): self._use_recent(p))

    def _use_recent(self, path: str) -> None:
        if not self.busy:
            self.path_var.set(path)

    # ---------- actions ----------

    def _pick_folder(self) -> None:
        chosen = filedialog.askdirectory(title="Choose a repository root")
        if chosen:
            self.path_var.set(chosen)

    def _pick_zip(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Choose a zipped repository",
            filetypes=[("Zip archives", "*.zip"), ("All files", "*.*")],
        )
        if chosen:
            self.path_var.set(chosen)

    def _start(self) -> None:
        if self.busy:
            return
        raw = self.path_var.get().strip().strip('"')
        if not raw:
            self._say("Choose a folder or a .zip first.", CYCLE)
            return
        if not (self.want_html.get() or self.want_json.get() or self.want_md.get()):
            self._say("Nothing to write: pick at least one output.", CYCLE)
            return
        self.busy = True
        self.go.configure(text="Analyzing…", state="disabled", bg=SOFT, fg=DIM)
        self._say(f"Reading {Path(raw).name}…", DIM)
        threading.Thread(target=self._work, args=(raw,), daemon=True).start()

    def _work(self, raw: str) -> None:
        """Runs off the Tk thread; every result goes back through the queue."""
        try:
            with open_source(Path(raw)) as root:
                result = analyze(root)
                if not result.modules:
                    self.queue.put(("error", f"No Python files found under {Path(raw).name}."))
                    return
                out_dir = Path(self.out_var.get().strip() or "codecarto-report")
                out_dir.mkdir(parents=True, exist_ok=True)
                written = []
                if self.want_json.get():
                    p = out_dir / "report.json"
                    p.write_text(to_json(result), encoding="utf-8")
                    written.append(p)
                if self.want_md.get():
                    p = out_dir / "report.md"
                    p.write_text(to_markdown(result), encoding="utf-8")
                    written.append(p)
                html = out_dir / "map.html" if self.want_html.get() else None
                if html is not None:
                    html.write_text(to_html(result), encoding="utf-8")
                    written.append(html)
                self.queue.put(("done", {
                    "summary": result.summary,
                    "name": result.root.name,
                    "path": raw,
                    "written": [str(p) for p in written],
                    "html": str(html.resolve()) if html is not None else "",
                }))
        except SourceError as e:
            self.queue.put(("error", str(e)))
        except OSError as e:
            self.queue.put(("error", f"Could not write the report: {e}"))

    def _pump(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "error":
                    self._finish()
                    self._say(payload, CYCLE)
                elif kind == "done":
                    self._finish()
                    self._done(payload)
        except queue.Empty:
            pass
        self.root.after(80, self._pump)

    def _finish(self) -> None:
        self.busy = False
        self.go.configure(text="Analyze", state="normal", bg=ACCENT, fg="#08121f")

    def _done(self, r: dict) -> None:
        s = r["summary"]
        cycles = s["cycles"]
        # Filenames and the directory once, not a full absolute path per file.
        # Three wrapped paths pushed the numbers the user came for off the top
        # of the panel, and the directory is the one they just chose anyway.
        names = ", ".join(Path(p).name for p in r["written"])
        where = str(Path(r["written"][0]).parent) if r["written"] else ""
        self._say(
            f"{r['name']}: {s['modules']} modules, {s['loc']:,} lines, "
            f"{s['functions']} functions.\n"
            f"{cycles} circular import{'' if cycles == 1 else 's'} · "
            f"{s['possibly_unused']} with no static caller · "
            f"{s['call_resolution']}% of calls resolved."
            + (f"\n\nwrote {names}\ninto {where}" if r["written"] else
               "\n\nNo output files were selected."),
            OK if not cycles else ENTRY,
        )
        self.recent = ([{"path": r["path"], "name": r["name"],
                         "modules": s["modules"], "cycles": cycles}]
                       + [x for x in self.recent if x.get("path") != r["path"]])
        _save_recent(self.recent)
        self._draw_recent()
        if r["html"] and self.want_open.get():
            webbrowser.open(Path(r["html"]).as_uri())

    def _say(self, text: str, colour: str) -> None:
        self.status.set(text)
        self.status_label.configure(fg=colour)


def run(preselect: Path | None = None) -> int:
    root = tk.Tk()
    App(root, preselect)
    root.mainloop()
    return 0
