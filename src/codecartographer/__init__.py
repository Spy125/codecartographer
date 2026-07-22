"""CodeCartographer: static analysis for Python codebases.

Analyzes a repository and reports its import graph, circular imports,
entry points, call graph, and functions with no static callers.
"""

from .analyzer import AnalysisResult, analyze, explain_path
from .graph import DiGraph

__version__ = "0.1.0"
__all__ = ["analyze", "explain_path", "AnalysisResult", "DiGraph", "__version__"]
