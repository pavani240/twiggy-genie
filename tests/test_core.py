import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest
from fastapi.testclient import TestClient

from app.db import Dish, Restaurant, Session
from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        with Session() as s:
            s.add_all([Restaurant(id="r1", name="Open Place", city="Pune"),
                       Restaurant(id="r2", name="Shut Place", city="Pune", is_open=False)])
            s.add_all([
                Dish(id="ok", restaurant_id="r1", name="Paneer", price=300, food_type="veg"),
                Dish(id="nut", restaurant_id="r1", name="Satay", price=200,
                     food_type="veg", allergens=["peanuts"]),
                Dish(id="meat", restaurant_id="r1", name="Kebab", price=200, food_type="nonveg"),
                Dish(id="shut", restaurant_id="r2", name="Dosa", price=100, food_type="veg"),
            ])
            s.commit()
        yield c


def login(client, **extra):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], **extra})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def add(client, h, dish, qty=1):
    return client.post("/api/cart", headers=h, json={"dish_id": dish, "qty": qty})


def preview(client, h):
    return client.post("/api/orders/preview", headers=h).json()


def place(client, h, cid, **extra):
    return client.post("/api/orders", headers=h, json={"confirmation_id": cid, **extra})


@pytest.mark.parametrize("dish", ["nut", "meat", "shut"])
def test_unsafe_or_closed_is_refused(client, dish):
    assert add(client, login(client), dish).status_code == 409


def test_order_needs_a_valid_single_use_confirmation(client):
    h = login(client)
    add(client, h, "ok")
    assert place(client, h, "made-up").status_code == 409
    cid = preview(client, h)["confirmation_id"]
    assert place(client, h, cid).json()["status"] == "PLACED"
    add(client, h, "ok")
    assert place(client, h, cid).status_code == 409


def test_cart_change_voids_confirmation(client):
    h = login(client)
    add(client, h, "ok")
    cid = preview(client, h)["confirmation_id"]
    add(client, h, "ok", 2)
    assert place(client, h, cid).status_code == 409


def test_other_user_cannot_use_my_confirmation(client):
    mine, theirs = login(client), login(client)
    add(client, mine, "ok")
    add(client, theirs, "ok")
    assert place(client, theirs, preview(client, mine)["confirmation_id"]).status_code == 409


def test_large_order_asks_again(client):
    h = login(client)
    add(client, h, "ok", 7)
    cid = preview(client, h)["confirmation_id"]
    assert place(client, h, cid).status_code == 409
    assert place(client, h, cid, confirm_high_value=True).status_code == 200
