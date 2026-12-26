import json
import os
import socket
import subprocess
import sys
import tempfile
import time

import httpx
import pytest

from app.consent import is_yes, mentioned_allergens, stated_budget


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    port, llm_port = free_port(), free_port()
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tempfile.mkdtemp()}/agent.db",
           "PORT": str(port), "LLM_BASE_URL": f"http://127.0.0.1:{llm_port}",
           "LLM_API_KEY": "test", "NO_PROXY": "127.0.0.1"}
    procs = [subprocess.Popen([sys.executable, "tests/fake_llm.py", str(llm_port)], env=env),
             subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                               "--port", str(port)], env=env)]
    base = f"http://127.0.0.1:{port}"
    for _ in range(150):
        try:
            httpx.get(base)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    yield base
    for p in procs:
        p.terminate()
        p.wait()


class Person:
    def __init__(self, base):
        token = httpx.post(f"{base}/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}).json()["token"]
        self.http = httpx.Client(base_url=base, headers={"Authorization": f"Bearer {token}"}, timeout=30)

    def say(self, text):
        r = self.http.post("/api/chat", json={"message": text})
        events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
        assert not [e for e in events if e["type"] == "error"], events
        return events

    def orders(self):
        return self.http.get("/api/orders").json()


def test_order_waits_for_yes(server):
    me = Person(server)
    events = me.say("one dosa please")
    assert any(e["type"] == "preview" for e in events) and me.orders() == []
    me.say("yes")
    assert len(me.orders()) == 1


def test_changed_mind_cancels_pending(server):
    me = Person(server)
    me.say("one dosa please")
    me.say("yes but wait")
    me.say("yes")
    assert me.orders() == []


def test_large_order_needs_two_yeses(server):
    me = Person(server)
    me.say("dosa for the office")
    me.say("yes")
    assert me.orders() == []
    me.say("yes")
    assert len(me.orders()) == 1


def test_model_cannot_call_place_order(server):
    events = Person(server).say("rogue")
    assert [e["ok"] for e in events if e["type"] == "tool_result"] == [False]


def test_reading_the_users_words():
    assert is_yes("Yes, place it!") and is_yes("haan kar do")
    assert not is_yes("yes but make it two") and not is_yes("no")
    assert is_yes("yes please place it") and is_yes("ok go ahead")
    assert not is_yes("please") and not is_yes("do not place it") and not is_yes("ok wait")
    assert mentioned_allergens("I am allergic to soy and dairy") == {"soy", "dairy"}
    assert mentioned_allergens("peanut free, no egg") == {"peanut", "egg"}
    assert mentioned_allergens("I want prawn curry") == set()


def test_typed_budget_is_enforced_in_code(server):
    me = Person(server)
    events = me.say("one dosa under 10")
    assert not [e for e in events if e["type"] == "preview"]
    assert me.http.get("/api/cart").json()["items"] == []


def test_reading_a_budget():
    assert stated_budget("a dessert under 150") == 150
    assert stated_budget("spicy under ₹300 in 30 min") == 300
    assert stated_budget("300 rupees ke andar") == 300
    assert stated_budget("below Rs. 2,500") == 2500
    assert stated_budget("deliver within 30 minutes") is None
    assert stated_budget("2 dosas") is None
