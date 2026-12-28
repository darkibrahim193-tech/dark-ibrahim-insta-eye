# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Username intelligence over user-provided datasets and snapshots.

Similarity uses a stdlib Levenshtein implementation. Analysis works
only on data the user supplies locally (dataset files, saved
snapshots) plus format validation. Similarity is a text observation
only: it never proves identity, ownership or availability.
"""

from __future__ import annotations

import difflib
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .compare import clean_usernames, read_username_file
from .validation import parse_profile_reference

MAX_COMPARE_CHARS = 200

# Similarity scores run from 0.0 (no resemblance) to 1.0 (identical
# text). The default cut-off keeps the long-standing behaviour;
# module 11 lets the operator raise or lower it per search.
DEFAULT_MIN_SIMILARITY = 0.5

_THRESHOLD_RE = re.compile(r"^(?:\d+(?:[.,]\d+)?|[.,]\d+)%?$")


def parse_similarity_threshold(value: object) -> Optional[float]:
    """Parse an operator-entered similarity threshold.

    Accepts a plain score (``0.80``, ``.8``, comma decimal ``0,80``)
    or a percentage (``80%``), with decimal digits from any phone
    keyboard. Anything else -- scientific notation, underscores,
    ``nan``/``inf``, a plain number above 1.00 -- returns ``None``
    so the caller can reprompt instead of guessing.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if math.isnan(number) or math.isinf(number):
            return None
        return number if 0.0 <= number <= 1.0 else None
    if not isinstance(value, str):
        return None
    text = value.strip().replace("٫", ".")
    # Fold decimal digits from any script (Bengali, Arabic-Indic,
    # fullwidth, ...) to ASCII; other characters stay and fail the
    # pattern below.
    folded = "".join(
        str(int(char)) if char.isdecimal() else char for char in text
    )
    if not _THRESHOLD_RE.match(folded):
        return None
    percent = folded.endswith("%")
    number = float(folded.rstrip("%").replace(",", "."))
    if percent:
        number /= 100.0
    return number if 0.0 <= number <= 1.0 else None


def normalize_threshold(value: object) -> float:
    """Return a usable similarity threshold in the 0.0-1.0 range.

    Unparseable input falls back to the default so a bad value can
    never silently match everything or nothing; finite numbers are
    clamped into range, and percentage/comma-decimal strings parse
    the same way the module 11 prompt accepts them.
    """
    if isinstance(value, bool):
        return DEFAULT_MIN_SIMILARITY
    if isinstance(value, str):
        parsed = parse_similarity_threshold(value)
        return DEFAULT_MIN_SIMILARITY if parsed is None else parsed
    try:
        threshold = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_MIN_SIMILARITY
    if math.isnan(threshold):
        return DEFAULT_MIN_SIMILARITY
    return min(1.0, max(0.0, threshold))


def levenshtein(a: str, b: str) -> int:
    """Edit distance between two strings (insert/delete/substitute).

    Inputs are capped so hostile overlong strings cannot force a
    quadratic-time/memory blowup; real usernames are <= 30 chars.
    """
    a, b = str(a)[:MAX_COMPARE_CHARS], str(b)[:MAX_COMPARE_CHARS]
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


def _capped_lower(value: object) -> str:
    text = value if isinstance(value, str) else ""
    return text[:MAX_COMPARE_CHARS].lower()


def _shared_chars(a_counts: Counter, b: str) -> int:
    """Multiset overlap between counted ``a`` and string ``b``."""
    return sum(
        min(count, b.count(char)) for char, count in a_counts.items()
    )


def _score_pair(
    a: str,
    b: str,
    a_counts: Optional[Counter] = None,
    shared: Optional[int] = None,
) -> Tuple[float, int]:
    """One similarity definition, shared by compare and search.

    The score is the better of the edit-distance ratio and the
    sequence-matching ratio, so a transposed pair scores the same
    in module 11's compare view as in its dataset search. Both
    inputs are capped first, so an overlong string can never look
    near-identical merely because its distance was capped.
    """
    a, b = _capped_lower(a), _capped_lower(b)
    if not a and not b:
        return 1.0, 0
    if not a or not b:
        return 0.0, max(len(a), len(b))
    distance = levenshtein(a, b)
    longest = max(len(a), len(b))
    ratio = 1.0 - (distance / longest)
    # SequenceMatcher cannot beat the shared-character bound; skip
    # it when that bound cannot improve on the edit ratio.
    if shared is None:
        counts_a = a_counts if a_counts is not None else Counter(a)
        shared = _shared_chars(counts_a, b)
    if 2.0 * shared / (len(a) + len(b)) > ratio:
        ratio = max(
            ratio, difflib.SequenceMatcher(None, a, b).ratio()
        )
    return round(ratio, 4), distance


def _ratio_only(
    a: str, b: str, a_counts: Counter, shared: int
) -> float:
    """Similarity without edit distance, for large dataset scans.

    The sequence ratio is computed first; the edit-distance ratio
    is only computed when its shared-character upper bound could
    beat it, so rows that clearly match (or clearly do not) never
    pay for the quadratic distance table.
    """
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    total = len(a) + len(b)
    sequence = difflib.SequenceMatcher(None, a, b).ratio()
    edit_upper = 1.0 - math.ceil((total - 2 * shared) / 2) / max(
        len(a), len(b)
    )
    if edit_upper <= sequence:
        return round(sequence, 4)
    return _score_pair(a, b, a_counts, shared)[0]


def similarity_ratio(a: str, b: str) -> float:
    """Similarity between 0.0 and 1.0 (see :func:`_score_pair`)."""
    return _score_pair(a, b)[0]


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


def _reference_name(value: object) -> Tuple[str, bool, List[str]]:
    """Normalize a username/@name/profile-URL reference.

    Valid references reduce to the canonical lowercase username;
    invalid ones keep a bounded lowercase form for display with the
    reasons they failed, so ``@@name`` or a foreign URL is never
    silently treated as the name it resembles.
    """
    if not isinstance(value, str) or not value.strip():
        return "", False, ["username is empty"]
    valid, name, reasons = parse_profile_reference(value)
    if valid:
        return name.lower(), True, []
    display = value.strip().removeprefix("@").lower()
    return display[:MAX_COMPARE_CHARS], False, reasons


def compare_usernames(first: str, second: str) -> Dict[str, object]:
    """Compare two usernames: distance, similarity, shared parts."""
    a, valid_a, reasons_a = _reference_name(first)
    b, valid_b, reasons_b = _reference_name(second)
    similarity, distance = _score_pair(a, b)
    return {
        "first": a,
        "second": b,
        "first_valid": valid_a,
        "second_valid": valid_b,
        "first_issues": reasons_a,
        "second_issues": reasons_b,
        "identical": bool(a) and a == b,
        "edit_distance": distance,
        "similarity": similarity,
        "common_prefix": _common_prefix(a, b),
        "common_suffix": _common_suffix(a, b),
        "same_length": len(a) == len(b),
    }


def _safe_limit(limit: object) -> int:
    if isinstance(limit, bool):
        return int(limit)
    if isinstance(limit, (int, float, str)):
        try:
            return int(limit)
        except (TypeError, ValueError, OverflowError):
            return 10
    return 10


def similar_usernames_detailed(
    target: str,
    dataset: Iterable[str],
    limit: int = 10,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
) -> Tuple[List[Dict[str, Any]], int]:
    """Rank dataset usernames by similarity to ``target``.

    Returns the top ``limit`` matches plus the exact total above
    the threshold, so a capped list is never presented as the
    whole result. A target that is not a valid username reference
    (plain, ``@name`` or profile URL) matches nothing, and a
    dataset that is not an iterable of strings contributes no
    candidates -- booleans, numbers and nested values never become
    plausible usernames.
    """
    threshold = normalize_threshold(min_similarity)
    name, valid, _ = _reference_name(target)
    empty: Tuple[List[Dict[str, Any]], int] = ([], 0)
    if not valid:
        return empty
    if dataset is None or isinstance(dataset, (str, bytes)):
        return empty
    try:
        rows = [row for row in dataset if isinstance(row, str)]
    except TypeError:
        return empty
    name_counts = Counter(name)
    scored: List[Dict[str, Any]] = []
    for candidate in dict.fromkeys(clean_usernames(rows)):
        if candidate == name:
            continue
        # Length bound: neither ratio can exceed 2*min/(sum), so a
        # candidate outside it cannot reach the threshold (the
        # small epsilon covers the 4-decimal rounding).
        shorter, longer = sorted((len(name), len(candidate)))
        if 2.0 * shorter / (shorter + longer) < threshold - 0.00005:
            continue
        # Shared-character bound: neither ratio can exceed what the
        # overlapping characters allow, so most dissimilar rows in
        # a large dataset never reach the quadratic scorers.
        shared = _shared_chars(name_counts, candidate)
        total = shorter + longer
        best_possible = max(
            2.0 * shared / total,
            1.0 - math.ceil((total - 2 * shared) / 2) / longer,
        )
        if best_possible < threshold - 0.00005:
            continue
        ratio = _ratio_only(name, candidate, name_counts, shared)
        if ratio >= threshold:
            scored.append(
                {"username": candidate, "similarity": ratio}
            )
    scored.sort(key=lambda item: (-float(item["similarity"]), str(item["username"])))
    safe_limit = _safe_limit(limit)
    matches = scored[:safe_limit] if safe_limit > 0 else []
    # Edit distance is display detail: compute it only for the
    # rows actually shown, not for every match in a large dataset.
    for match in matches:
        match["edit_distance"] = levenshtein(
            name, str(match["username"])
        )
    return matches, len(scored)


def similar_usernames(
    target: str,
    dataset: List[str],
    limit: int = 10,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
) -> List[Dict[str, object]]:
    """Top dataset usernames similar to ``target``, best first."""
    matches, _total = similar_usernames_detailed(
        target, dataset, limit, min_similarity
    )
    return matches


def similar_from_file(
    target: str,
    dataset_path: Path,
    limit: int = 10,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
) -> List[Dict[str, object]]:
    """Find similar usernames in a user-provided dataset file."""
    return similar_usernames(
        target,
        read_username_file(Path(dataset_path)),
        limit,
        min_similarity=min_similarity,
    )
