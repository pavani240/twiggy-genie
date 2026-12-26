"""A scripted stand-in for the model, so the agent loop can be tested offline."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        last = body["messages"][-1]
        assert "place_order" not in [t["function"]["name"] for t in body["tools"]]
        user = [m["content"] for m in body["messages"] if m["role"] == "user"][-1]
        call, text = None, ""
        if last["role"] == "user" and "dosa" in user:
            call = ("add_to_cart", {"dish_id": "D0001", "qty": 7 if "office" in user else 1})
        elif last["role"] == "user" and "rogue" in user:
            call = ("place_order", {"confirmation_id": "x"})
        elif last["role"] == "tool" and "rogue" not in user:
            call = ("preview_order", {})
        else:
            text = "What would you like?"
        delta = {"content": text} if text else {"tool_calls": [{
            "id": "c1", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n"
                         "data: [DONE]\n\n".encode())

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
