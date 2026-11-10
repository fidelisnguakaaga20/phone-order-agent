"""
Phonetic name comparison.

Speech-to-text rarely spells names exactly ("Nguakaaga" may come through as "Nwa Kaga"),
so we compare names by sound (Metaphone / NYSIIS codes) and by spelling similarity
(Jaro-Winkler) instead of requiring an exact match.
"""
from __future__ import annotations

import re

import jellyfish


def _tokens(name: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z ]", " ", (name or "").lower()).split() if t]


def _token_score(a: str, b: str) -> float:
    if a == b:
        return 1.0
    score = jellyfish.jaro_winkler_similarity(a, b)
    if jellyfish.metaphone(a) == jellyfish.metaphone(b) or jellyfish.nysiis(a) == jellyfish.nysiis(b):
        score = max(score, 0.9)
    return score


def name_similarity(spoken: str, registered: str) -> float:
    """
    0.0-1.0 similarity between two full names, order-insensitive.
    Each word of the shorter name is matched to its best word in the longer name;
    the joined form is also compared so "Nwa Kaga" can match "Nguakaaga".
    """
    a, b = _tokens(spoken), _tokens(registered)
    if not a or not b:
        return 0.0
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    per_word = sum(max(_token_score(s, l) for l in long_) for s in short) / len(short)
    joined = _token_score("".join(a), "".join(b))
    return max(per_word, joined)


def names_match(spoken: str, registered: str, threshold: float = 0.85) -> bool:
    return name_similarity(spoken, registered) >= threshold
