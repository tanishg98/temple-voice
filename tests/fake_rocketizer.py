"""A stand-in for Rocketizer's workspace API (same routes and event shapes as
the Rocketizer workspace API), for tests and for trying the bridge without the real app.

    python tests/fake_rocketizer.py 4820
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USERS = [{"id": "nikhil", "name": "Demo Admin", "title": "Admin"}, {"id": "ritika", "name": "Demo Support", "title": "Support"}]


class State:
    asks: list[dict] = []
    memory: list[dict] = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/ws/users"):
            return self._json(200, USERS)
        self._json(404, {"error": "not found"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if self.path == "/api/ws/ask":
            State.asks.append(body)
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            q = body.get("q", "")
            evs = [{"type": "step", "phase": "Route", "id": "route", "title": "Sent to the Logistics agent"},
                   {"type": "step", "phase": "Find", "id": "search", "title": "Searching the context graph"},
                   {"type": "answer", "text": f"[sample data] Answer to: {q[:200]}", "ms": 42, "source": "live"},
                   {"type": "done"}]
            for e in evs:
                self.wfile.write(f"data: {json.dumps(e)}\n\n".encode())
                self.wfile.flush()
            return
        if self.path == "/api/ws/memory":
            State.memory.append(body)
            return self._json(200, {"ok": True, "id": len(State.memory), "status": "active", "message": "Saved to your memory."})
        self._json(404, {"error": "not found"})


def serve(port: int = 0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    s = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 4820)
    print(f"fake Rocketizer on http://127.0.0.1:{s.server_address[1]}")
    threading.Event().wait()
