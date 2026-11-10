from app.services.menu_service import find_menu_item, load_menu
from app.services.name_matching import name_similarity, names_match

MENU = load_menu()


def test_menu_has_categories_and_15_items():
    cats = {it["category"] for it in MENU["items"]}
    assert {"Pizzas", "Sides", "Drinks", "Desserts"} <= cats
    assert len(MENU["items"]) == 15


def test_menu_item_matching_handles_plurals_and_typos():
    assert find_menu_item(MENU, "pepperonis")["name"] == "pepperoni pizza"
    assert find_menu_item(MENU, "Pepperoni Pizzas")["name"] == "pepperoni pizza"
    assert find_menu_item(MENU, "peperoni pizza")["name"] == "pepperoni pizza"
    assert find_menu_item(MENU, "cokes")["name"] == "coke"
    assert find_menu_item(MENU, "garlic bread")["name"] == "garlic bread"
    assert find_menu_item(MENU, "sushi") is None


def test_names_match_by_sound():
    assert names_match("Jon Smith", "John Smith")
    assert names_match("john smyth", "John Smith")
    assert names_match("Nguakaga Mvendaga", "Nguakaaga Mvendaga")
    assert names_match("Mvendaga", "Nguakaaga Mvendaga")       # surname only
    assert not names_match("Mary Jones", "John Smith")
    assert name_similarity("", "John Smith") == 0.0
