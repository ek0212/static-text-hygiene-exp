"""Pick candidate CTXbench tasks for the pilot before any cleanup or agent run.

Candidates are ordered round-robin across repositories with a fixed seed, so the
pilot spans as many repositories as possible. ``extract_originals`` keeps the first
candidates, up to the profile's task count, whose original context file it can recover.
"""

import json
import random
from collections import defaultdict
from typing import Any, Dict, List

import fire
from datasets import load_dataset

from experiment.constants import DATASET_NAME, DATASET_SPLIT, REPO_ROOT, SELECTION_SEED

CANDIDATES_FILE = REPO_ROOT / "experiment" / "candidates.json"
CANDIDATE_FIELDS = ("instance_id", "base_repo", "base_sha", "created_at")


def order_candidates(rows: List[Dict[str, Any]], seed: int) -> List[Dict[str, Any]]:
    """Order tasks round-robin across repositories with a seeded shuffle.

    Args:
        rows: Dataset rows with at least ``instance_id`` and ``base_repo``.
        seed: Random seed recorded in the candidates file.

    Returns:
        Rows reordered so consecutive picks come from different repositories.
    """
    rng = random.Random(seed)
    by_repo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in sorted(rows, key=lambda r: r["instance_id"]):
        by_repo[row["base_repo"]].append(row)
    repos = sorted(by_repo)
    rng.shuffle(repos)
    for repo in repos:
        rng.shuffle(by_repo[repo])
    ordered: List[Dict[str, Any]] = []
    while any(by_repo[repo] for repo in repos):
        for repo in repos:
            if by_repo[repo]:
                ordered.append(by_repo[repo].pop(0))
    return ordered


def main(seed: int = SELECTION_SEED) -> None:
    """Write the ordered candidate list to ``experiment/candidates.json``.

    Args:
        seed: Random seed for repository and task order.
    """
    rows = list(load_dataset(DATASET_NAME, split=DATASET_SPLIT))
    candidates = [{key: row[key] for key in CANDIDATE_FIELDS} for row in order_candidates(rows, seed)]
    payload = {"dataset": DATASET_NAME, "split": DATASET_SPLIT, "seed": seed, "candidates": candidates}
    CANDIDATES_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {len(candidates)} ordered candidates to {CANDIDATES_FILE}")


if __name__ == "__main__":
    fire.Fire(main)
