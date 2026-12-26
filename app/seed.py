"""Loads data/*.json into an empty database. Ids are kept exactly as given."""
import json
from pathlib import Path

from sqlalchemy import select

from .db import Dish, Restaurant, Session

DATA = Path(__file__).resolve().parent.parent / "data"


def seed():
    with Session() as s:
        if s.scalar(select(Restaurant).limit(1)):
            return
        for r in json.loads((DATA / "restaurants.json").read_text(encoding="utf-8")):
            s.add(Restaurant(**{k: r[k] for k in (
                "id", "name", "city", "cuisine", "description", "lat", "lng",
                "rating", "is_open")}))
        s.flush()  # restaurants must exist before dishes reference them
        for d in json.loads((DATA / "dishes.json").read_text(encoding="utf-8")):
            s.add(Dish(food_type=d["veg_type"], jain=d["jain_friendly"], **{k: d[k] for k in (
                "id", "restaurant_id", "name", "price", "allergens", "spice_level",
                "prep_minutes", "rating")}))
        s.commit()
