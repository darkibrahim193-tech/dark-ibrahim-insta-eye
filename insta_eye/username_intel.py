"""Username intelligence over user-provided datasets and snapshots.

Similarity uses a stdlib Levenshtein implementation. Analysis works
only on data the user supplies locally (dataset files, saved
snapshots) plus format validation.
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Dict, List

from .compare import clean_usernames, read_username_file
from .validation import validate_username


def levenshtein(a: str, b: str) -> int:
    """Edit distance between two strings (insert/delete/substitute)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            current.append(
                min(
                    previous[j] + 1,  # deletion
                    current[j - 1] + 1,  # insertion
                    previous[j - 1] + (0 if char_a == char_b else 1),
                )
            )
        previous = current
    return previous[-1]


def similarity_ratio(a: str, b: str) -> float:
    """Similarity between 0.0 and 1.0 based on edit distance."""
    a, b = a.lower(), b.lower()
    if not a and not b:
        return 1.0
    longest = max(len(a), len(b))
    if longest == 0:
        return 1.0
    return round(1.0 - (levenshtein(a, b) / longest), 4)


def _common_prefix(a: str, b: str) -> str:
    prefix = []
    for char_a, char_b in zip(a, b):
        if char_a != char_b:
            break
        prefix.append(char_a)
    return "".join(prefix)


def _common_suffix(a: str, b: str) -> str:
    suffix = []
    for char_a, char_b in zip(reversed(a), reversed(b)):
        if char_a != char_b:
            break
        suffix.append(char_a)
    return "".join(reversed(suffix))


def compare_usernames(first: str, second: str) -> Dict[str, object]:
    """Compare two usernames: distance, similarity, shared parts."""
    a = first.strip().lstrip("@").lower()
    b = second.strip().lstrip("@").lower()
    valid_a, _, reasons_a = validate_username(a)
    valid_b, _, reasons_b = validate_username(b)
    return {
        "first": a,
        "second": b,
        "first_valid": valid_a,
        "second_valid": valid_b,
        "first_issues": reasons_a,
        "second_issues": reasons_b,
        "edit_distance": levenshtein(a, b),
        "similarity": similarity_ratio(a, b),
        "common_prefix": _common_prefix(a, b),
        "common_suffix": _common_suffix(a, b),
        "same_length": len(a) == len(b),
    }


def similar_usernames(
    target: str, dataset: List[str], limit: int = 10, min_similarity: float = 0.5
) -> List[Dict[str, object]]:
    """Rank dataset usernames by similarity to ``target``."""
    name = target.strip().lstrip("@").lower()
    scored = []
    for candidate in clean_usernames(dataset):
        if candidate == name:
            continue
        ratio = max(
            similarity_ratio(name, candidate),
            round(difflib.SequenceMatcher(None, name, candidate).ratio(), 4),
        )
        if ratio >= min_similarity:
            scored.append(
                {
                    "username": candidate,
                    "similarity": ratio,
                    "edit_distance": levenshtein(name, candidate),
                }
            )
    scored.sort(key=lambda item: (-float(item["similarity"]), str(item["username"])))
    return scored[: max(1, limit)]


def similar_from_file(
    target: str, dataset_path: Path, limit: int = 10
) -> List[Dict[str, object]]:
    """Find similar usernames in a user-provided dataset file."""
    return similar_usernames(target, read_username_file(Path(dataset_path)), limit)
