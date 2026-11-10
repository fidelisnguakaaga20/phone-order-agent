"""
Menu loading and item matching.

menu.json groups items into categories. load_menu() also returns a flat "items" list
(each item tagged with its category) so the rest of the code can stay simple.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List

import jellyfish

DEFAULT_MENU_PATH = Path(__file__).resolve().parents[1] / "data" / "menu.json"


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split())


def load_menu(path: Path = DEFAULT_MENU_PATH) -> Dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    items: List[Dict] = []
    for cat in data.get("categories", []):
        for it in cat.get("items", []):
            items.append({"name": _norm(it["name"]), "price_cents": int(it["price_cents"]), "category": cat["name"]})
    # Older flat format: {"items": [...]}
    for it in data.get("items", []):
        items.append({"name": _norm(it["name"]), "price_cents": int(it["price_cents"]), "category": "Menu"})
    data["items"] = items
    return data


def menu_items(menu: Dict) -> List[Dict]:
    return list(menu.get("items", []))


def menu_lookup(menu: Dict) -> Dict[str, int]:
    return {it["name"]: int(it["price_cents"]) for it in menu_items(menu)}


def menu_as_text(menu: Dict) -> str:
    """Menu for the AI prompt, grouped by category, with prices."""
    lines: List[str] = []
    by_cat: Dict[str, List[Dict]] = {}
    for it in menu_items(menu):
        by_cat.setdefault(it["category"], []).append(it)
    for cat, items in by_cat.items():
        lines.append(f"{cat}:")
        lines += [f"  - {it['name']}: ${it['price_cents'] / 100:.2f}" for it in items]
    return "\n".join(lines)


def find_menu_item(menu: Dict, spoken: str) -> Dict | None:
    """
    Match what the customer said to a menu item, tolerating plurals and speech-to-text typos
    ("pepperonis", "peperoni pizza", "cokes"). Returns None when nothing is close enough.
    """
    q = _norm(spoken)
    if not q:
        return None
    items = menu_items(menu)
    singular = " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in q.split())

    for cand in (q, singular):
        for it in items:
            if it["name"] == cand:
                return it

    # Unique partial match: "pepperoni" -> "pepperoni pizza"
    partial = [it for it in items if singular in it["name"] or it["name"] in singular]
    if len(partial) == 1:
        return partial[0]

    # Fuzzy match for misspellings / mis-transcriptions
    best, best_score = None, 0.0
    for it in items:
        score = max(
            jellyfish.jaro_winkler_similarity(singular, it["name"]),
            jellyfish.jaro_winkler_similarity(singular, it["name"].split()[0]),
        )
        if score > best_score:
            best, best_score = it, score
    return best if best_score >= 0.88 else None
