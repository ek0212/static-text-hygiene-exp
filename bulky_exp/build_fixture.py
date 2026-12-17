"""Materialize the synthetic LedgerFlow repository snapshots for before and no-docs arms."""

import shutil
from pathlib import Path
from typing import Dict

from bulky_exp.ast_guard import count_repo_non_code_lines
from bulky_exp.fixture_code import FIXTURE_CODE_FILES
from bulky_exp.fixture_docs import FIXTURE_DOC_FILES


def write_snapshot(target_dir: Path, include_docs: bool = True) -> Dict[str, int]:
    """Write a clean LedgerFlow repository snapshot to ``target_dir``.

    Args:
        target_dir: Destination directory (recreated cleanly).
        include_docs: When True, writes both source code and all bulky Markdown docs
            (the ``before`` arm). When False, writes only source code and starter tests
            (the ``no-docs`` arm).

    Returns:
        Non-code line statistics dictionary from ``count_repo_non_code_lines``.
    """
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    files: Dict[str, str] = dict(FIXTURE_CODE_FILES)
    if include_docs:
        files.update(FIXTURE_DOC_FILES)

    for rel_path, content in files.items():
        dest = target_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8", newline="\n")

    return count_repo_non_code_lines(target_dir)
