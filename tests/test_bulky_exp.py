"""Tests for the LedgerFlow bulky-repo static text hygiene benchmark."""

import os
import subprocess
import sys
from pathlib import Path

from bulky_exp.ast_guard import (
    count_python_non_code_lines,
    verify_python_ast_invariance,
)
from bulky_exp.build_fixture import write_snapshot
from bulky_exp.runner import _strip_pycache_hunks
from bulky_exp.tasks import BULKY_TASKS


def test_ast_invariance_allows_comment_and_docstring_cleanup_only(tmp_path: Path) -> None:
    """Verify AST invariance accepts comment/docstring removal and rejects code edits."""
    before = tmp_path / "before"
    cleaned = tmp_path / "cleaned"
    mutated = tmp_path / "mutated"
    for d in (before, cleaned, mutated):
        d.mkdir()

    (before / "mod.py").write_text(
        '"""Long module doc."""\n# old comment\ndef add(a: int, b: int) -> int:\n    """Doc."""\n    return a + b\n',
        encoding="utf-8",
    )
    (cleaned / "mod.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    (mutated / "mod.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a - b\n",
        encoding="utf-8",
    )

    assert verify_python_ast_invariance(before, cleaned) == []
    violations = verify_python_ast_invariance(before, mutated)
    assert len(violations) == 1
    assert "mod.py" in violations[0]


def test_count_python_non_code_lines_counts_comments_and_docstrings() -> None:
    """Verify non-code line counter counts both comment lines and docstring lines."""
    src = (
        '"""Line 1\nLine 2\n"""\n'
        "# standalone comment\n"
        "def fn() -> int:\n"
        '    """Short doc."""\n'
        "    return 1  # inline comment\n"
    )
    assert count_python_non_code_lines(src) == 6


def test_write_snapshot_before_and_no_docs_match_ast_and_pass_baseline(tmp_path: Path) -> None:
    """Verify before and no-docs snapshots have identical Python AST and passing baseline tests."""
    before_dir = tmp_path / "before"
    no_docs_dir = tmp_path / "no-docs"
    before_stats = write_snapshot(before_dir, include_docs=True)
    no_docs_stats = write_snapshot(no_docs_dir, include_docs=False)

    assert before_stats["markdown_files"] == 15
    assert before_stats["total_non_code_lines"] > 1000
    assert no_docs_stats["markdown_files"] == 0
    assert verify_python_ast_invariance(before_dir, no_docs_dir) == []

    env = dict(os.environ, PYTHONPATH=str(before_dir / "src"))
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_baseline.py"],
        cwd=before_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_all_hidden_eval_suites_fail_on_untouched_base_repo(tmp_path: Path) -> None:
    """Verify every task's hidden evaluation test suite fails on the untouched starter code."""
    repo_dir = tmp_path / "repo"
    write_snapshot(repo_dir, include_docs=True)
    env = dict(os.environ, PYTHONPATH=str(repo_dir / "src"))

    eval_files = []
    for task in BULKY_TASKS:
        eval_file = repo_dir / task.eval_test_filename
        eval_file.write_text(task.eval_test_code, encoding="utf-8")
        eval_files.append(task.eval_test_filename)

    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *eval_files],
        cwd=repo_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    for task in BULKY_TASKS:
        assert task.eval_test_filename in res.stdout, f"{task.task_id} had no failing tests on base repo"


def test_strip_pycache_hunks_removes_binary_pyc_entries_only() -> None:
    """Verify binary __pycache__/.pyc hunks are dropped while Python source hunks stay intact."""
    raw_diff = (
        "diff --git a/src/ledgerflow/__pycache__/api.cpython-311.pyc b/src/ledgerflow/__pycache__/api.cpython-311.pyc\n"
        "new file mode 100644\n"
        "Binary files /dev/null and b/src/ledgerflow/__pycache__/api.cpython-311.pyc differ\n"
        "diff --git a/src/ledgerflow/api.py b/src/ledgerflow/api.py\n"
        "--- a/src/ledgerflow/api.py\n"
        "+++ b/src/ledgerflow/api.py\n"
        "@@ -1 +1 @@\n"
        "-pass\n"
        "+return 1\n"
    )
    cleaned = _strip_pycache_hunks(raw_diff)
    assert "__pycache__" not in cleaned
    assert ".pyc" not in cleaned
    assert "diff --git a/src/ledgerflow/api.py b/src/ledgerflow/api.py" in cleaned
    assert "+return 1\n" in cleaned

