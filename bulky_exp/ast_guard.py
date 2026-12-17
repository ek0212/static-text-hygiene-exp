"""Non-code line counting and executable Python AST invariance checks."""

import ast
import io
import tokenize
from pathlib import Path
from typing import Dict, List, Set, Tuple

MARKDOWN_EXTENSIONS: Tuple[str, ...] = (".md", ".markdown", ".txt", ".rst")
EXCLUDED_DIRS: Set[str] = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"}


def _strip_docstrings(node: ast.AST) -> ast.AST:
    """Return a deep-normalized AST with module, class, and function docstrings removed.

    Args:
        node: Parsed Python AST root.

    Returns:
        Normalized AST with docstring expression statements removed.
    """
    for current in ast.walk(node):
        if isinstance(current, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(current, "body", None)
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                current.body = body[1:] or [ast.Pass()]
    return node


def executable_ast_signature(source: str) -> str:
    """Compute a canonical string signature of executable Python syntax ignoring comments and docstrings.

    Args:
        source: Python source file contents.

    Returns:
        Canonical ``ast.dump`` string representing executable statements only.
    """
    tree = ast.parse(source)
    stripped = _strip_docstrings(tree)
    return ast.dump(stripped, include_attributes=False)


def count_python_non_code_lines(source: str) -> int:
    """Count lines in a Python file containing comments or docstring text.

    Args:
        source: Python source file contents.

    Returns:
        Number of unique 1-based line numbers occupied by comments or docstrings.
    """
    non_code_lines: Set[int] = set()
    reader = io.StringIO(source).readline
    for tok in tokenize.generate_tokens(reader):
        if tok.type == tokenize.COMMENT:
            non_code_lines.add(tok.start[0])

    tree = ast.parse(source)
    for current in ast.walk(tree):
        if isinstance(current, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(current, "body", None)
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                expr = body[0]
                start = getattr(expr, "lineno", None)
                end = getattr(expr, "end_lineno", start)
                if start is not None and end is not None:
                    non_code_lines.update(range(start, end + 1))
    return len(non_code_lines)


def count_repo_non_code_lines(repo_dir: Path) -> Dict[str, int]:
    """Count tracked non-code text lines across Markdown/text files and Python comments/docstrings.

    Args:
        repo_dir: Repository root directory.

    Returns:
        Dictionary with ``markdown_lines``, ``python_non_code_lines``, ``total_non_code_lines``,
        and ``markdown_files``.
    """
    markdown_lines = 0
    markdown_files = 0
    python_non_code_lines = 0

    for path in sorted(repo_dir.rglob("*")):
        if not path.is_file():
            continue
        if any(part in EXCLUDED_DIRS for part in path.relative_to(repo_dir).parts):
            continue
        suffix = path.suffix.lower()
        if suffix in MARKDOWN_EXTENSIONS:
            markdown_files += 1
            markdown_lines += len(path.read_text(encoding="utf-8").splitlines())
        elif suffix == ".py":
            python_non_code_lines += count_python_non_code_lines(path.read_text(encoding="utf-8"))

    return {
        "markdown_files": markdown_files,
        "markdown_lines": markdown_lines,
        "python_non_code_lines": python_non_code_lines,
        "total_non_code_lines": markdown_lines + python_non_code_lines,
    }


def verify_python_ast_invariance(before_dir: Path, after_dir: Path) -> List[str]:
    """Verify that executable Python ASTs are identical between two repository snapshots.

    Args:
        before_dir: Snapshot directory before static text hygiene cleanup.
        after_dir: Snapshot directory after static text hygiene cleanup.

    Returns:
        List of violation messages; empty list means zero executable code changes.
    """
    before_py = {
        path.relative_to(before_dir).as_posix(): path
        for path in before_dir.rglob("*.py")
        if not any(part in EXCLUDED_DIRS for part in path.relative_to(before_dir).parts)
    }
    after_py = {
        path.relative_to(after_dir).as_posix(): path
        for path in after_dir.rglob("*.py")
        if not any(part in EXCLUDED_DIRS for part in path.relative_to(after_dir).parts)
    }

    violations: List[str] = []
    for rel in sorted(set(before_py) | set(after_py)):
        if rel not in before_py:
            violations.append(f"Unexpected new Python file added during cleanup: {rel}")
            continue
        if rel not in after_py:
            violations.append(f"Python file deleted during cleanup: {rel}")
            continue
        before_sig = executable_ast_signature(before_py[rel].read_text(encoding="utf-8"))
        after_sig = executable_ast_signature(after_py[rel].read_text(encoding="utf-8"))
        if before_sig != after_sig:
            violations.append(f"Executable Python syntax changed during cleanup in {rel}")
    return violations
