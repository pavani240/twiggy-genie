"""Starts a real server and talks to it with the official MCP client."""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time

import httpx
import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


@pytest.fixture(scope="module")
def server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tempfile.mkdtemp()}/live.db"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                             "--port", str(port)], env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(f"{base}/docs")
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    yield base
    proc.terminate()
    proc.wait()


def test_order_through_real_mcp_client(server):
    assert httpx.post(f"{server}/mcp", json={}).status_code == 401
    token = httpx.post(f"{server}/api/eval/token", json={
        "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}).json()["token"]

    async def run():
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
        async with http, Client(streamable_http_client(f"{server}/mcp", http_client=http)) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert names == {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                             "preview_order", "place_order", "track_order", "cancel_order"}

            async def call(tool, **args):
                return await c.call_tool(tool, args)

            found = (await call("search_restaurants", max_price=300)).structured_content["result"]
            dish = found[0]["dishes"][0]
            assert dish["price"] <= 300 and dish["veg_type"] == "veg"
            assert "peanut" not in dish["allergens"]
            assert not (await call("add_to_cart", dish_id=dish["dish_id"])).is_error
            assert (await call("place_order", confirmation_id="fake")).is_error
            cid = (await call("preview_order")).structured_content["confirmation_id"]
            order = (await call("place_order", confirmation_id=cid)).structured_content
            assert order["status"] == "PLACED"
            assert not (await call("cancel_order", order_id=order["order_id"])).is_error

    asyncio.run(run())
