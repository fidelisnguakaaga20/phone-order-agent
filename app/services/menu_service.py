from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List


DEFAULT_MENU_PATH = Path(__file__).resolve().parents[1] / "data" / "menu.json"


def load_menu(path: Path = DEFAULT_MENU_PATH) -> Dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for it in data.get("items", []):
        it["name"] = str(it["name"]).strip().lower()
    return data


def menu_items(menu: Dict) -> List[Dict]:
    return list(menu.get("items", []))


def menu_lookup(menu: Dict) -> Dict[str, int]:
    return {it["name"]: int(it["price_cents"]) for it in menu_items(menu)}
