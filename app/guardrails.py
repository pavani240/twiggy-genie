"""Safety rules in plain code. The LLM cannot talk its way past these."""

HIGH_VALUE_LIMIT = 2000


def _norm(allergen: str) -> str:
    # "Tree nuts", "tree_nut" and "Peanuts " must match the dataset's spelling.
    word = allergen.strip().lower().replace(" ", "_").replace("-", "_").rstrip("s")
    return {"milk": "dairy", "lactose": "dairy", "wheat": "gluten",
            "groundnut": "peanut", "soya": "soy"}.get(word, word)


def violation(user, dish) -> str | None:
    """Return why this user must not get this dish, or None if it is fine."""
    mine = {_norm(a) for a in user.allergens}
    if "nut" in mine:  # plain "nuts" means both kinds
        mine |= {"peanut", "tree_nut"}
    clash = mine & {_norm(a) for a in dish.allergens}
    if clash:
        return f"contains your allergen: {', '.join(sorted(clash))}"
    if user.diet == "nonveg":
        return None
    if user.diet == "eggetarian" and dish.food_type in ("veg", "egg"):
        return None
    if user.diet == "veg" and dish.food_type == "veg":
        return None
    if user.diet == "jain" and dish.food_type == "veg" and dish.jain:
        return None
    # Anything unrecognised is refused (fail closed).
    return f"does not fit your {user.diet} diet"
