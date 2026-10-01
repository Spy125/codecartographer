# CodeCartographer

Static analysis for Python codebases. Point it at a repository and it reports the
import graph, circular imports, entry points, a call graph, and functions that
nothing appears to call.

Analysis is derived from the abstract syntax tree, so results are reproducible:
running it twice over unchanged sources produces identical output.

## Features

| Analysis | Method |
|---|---|
| Module dependency graph | Resolves `import` and `from ... import` statements, including relative imports, against the modules found in the project |
| Circular imports | Strongly connected components (Tarjan's algorithm), reported as concrete cycle paths |
| Entry points | Modules with a `__main__` guard, plus modules nothing imports |
| Most depended-on modules | Ranked by in-degree in the import graph |
| Call graph | Resolves call sites across files using imported symbols, module aliases, `self`/`cls` methods, and constructors |
| Unused functions | Functions with no inbound edge in the call graph |
| Call chain lookup | Breadth-first search from an entry point to a target function |

The package has no runtime dependencies and uses only the standard library,
including the built-in `ast` module for parsing. The graph algorithms are
implemented directly rather than pulled from a library.

## Installation

```bash
git clone https://github.com/ShezinKhais/codecartographer
cd codecartographer
pip install -e .
```

Requires Python 3.10 or later.

### Windows executable

Download `CodeCartographer.exe` from the
[latest release](https://github.com/ShezinKhais/codecartographer/releases/latest)
and run it. No Python, no dependencies. It opens the window; dropping a folder
or a `.zip` on the icon opens it with that already filled in, and passing a
subcommand still gets the command line, so `CodeCartographer.exe analyze src`
works too.

It ships as a single file rather than a folder, which is the opposite of the
choice [echolock](https://github.com/ShezinKhais/echolock) makes and for the
opposite reason: this program is the standard library plus tkinter, so the
whole build is about 10 MB and there is nothing heavy to unpack at startup.

## Usage

Analyze a repository. By default this writes `report.json`, `report.md`, and an
interactive `map.html` into `codecarto-report/`:

```bash
codecarto analyze path/to/repo
```

Useful options:

```bash
codecarto analyze path/to/repo --open          # open the HTML map when done
codecarto analyze path/to/repo -o out --json   # JSON only, custom output directory
```

Trace how execution reaches a particular function:

```bash
codecarto explain path/to/repo process_order
```

```
Call chain to shop.orders::process_order (3 hops):

  shop.cli (top-level)         shop/cli.py:1
     -> shop.cli::main         shop/cli.py:12
        -> shop.api::submit    shop/api.py:40
           -> shop.orders::process_order   shop/orders.py:18
```

The target can be a bare name, a `Class.method`, or a fully qualified
`module::name`. Bare names resolve when they match exactly one function.

### Library use

```python
from codecartographer import analyze

result = analyze("path/to/repo")

result.cycles         # [['pkg.alpha', 'pkg.beta']]
result.entry_points   # ['main']
result.summary        # counts, edges, call resolution rate
```

## The HTML report

`map.html` is a single file with no external requests, so it can be opened
directly from disk, committed, or served as a static page. It carries three
views behind a switcher, and the figures across the top belong to all of them.

**Map** draws the import graph with a force-directed layout. Selecting a module
shows its imports, importers, external dependencies, functions and classes.

**Findings** is the static analysis as prose and ruled rows: the circular
imports as concrete chains, the most depended-on modules ranked on a shared
scale, the functions nothing appears to call, and the entry points with the
reason each one qualifies. Selecting a module name here jumps to it on the map.

**Explain** is the `explain` subcommand without the terminal. Give it a function
name and it lays out the call chain from an entry point as indented hops, naming
which end is the entry point and which is the target. A name matching more than
one function says so rather than guessing.

Marks are readable without colour, since colour alone is not information:

| Mark | Meaning |
|---|---|
| Round | A module. Its size is how many project modules import it |
| Square | An entry point: nothing imports it, or it carries a `__main__` guard |
| Concentric ring | The module is part of a circular import |
| Doubled line | An import that takes part in a cycle |

The page follows the operating system's light or dark setting. Every control is
reachable from the keyboard: the view switcher is a tab list, the map pans with
the arrow keys and zooms with plus and minus, and the module names in Findings
and Explain are buttons rather than decoration. Below 860px the columns stack
into one, so the report is legible on a phone.

To see it applied to this repository:

```bash
codecarto analyze . --open
```

## How it works

```
repository -> walker -> extractor -> analyzer -> reports
```

1. **walker** finds every `.py` file and derives its dotted module name,
   accounting for `src/` layouts and skipping virtual environments, caches, and
   build directories.
2. **extractor** parses each file once with `ast` and records imports (resolving
   relative ones), function and class definitions, call sites, and `__main__`
   guards. Unreadable files and syntax errors are recorded on the result rather
   than raised, so one bad file cannot abort a run.
3. **analyzer** resolves names across files and builds two graphs, one of modules
   and imports and one of functions and calls, then runs the graph algorithms
   over them.
4. **report** renders the result as JSON, Markdown, or HTML.

`graph.py` contains the graph implementation: Tarjan's strongly connected
components, breadth-first shortest path, reachability, and Kahn's topological
sort. The traversals are iterative so that large repositories do not exceed
Python's recursion limit.

## Limitations

Static analysis of a dynamic language is necessarily incomplete, and the output
should be read with that in mind:

- Calls through variables whose type is unknown are only resolved when exactly
  one class in the project defines a method of that name.
- Calls on the result of another call, such as `build().save()`, are not tracked.
- Dynamic dispatch, `getattr`, reflection, and monkey-patching are invisible to
  it. A function reported as having no static callers may still be reached at
  runtime, or called from outside the project, so treat those results as
  candidates to review rather than confirmed dead code.
- The reported call resolution percentage indicates how much of the call graph
  was resolved, which is a useful check on how complete the rest of the output is.

Only Python sources are analyzed.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The test suite covers the graph algorithms, AST extraction, cross-file analysis,
and the CLI. It includes fixture repositories with known properties, such as a
deliberate import cycle and a deliberately uncalled function, so the analyzer's
findings are checked against expected results. One test asserts that two runs
over the same sources produce identical output.
