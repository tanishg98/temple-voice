"""Talk to Rocketizer (the workspace app on http://127.0.0.1:4820).

  ask       POST /api/ws/ask     streams Server-Sent Events: route/plan/find steps, then the answer
  remember  POST /api/ws/memory  saves a note into the person's memory

Both are tagged channel="voice" so Settings > audit shows they came from the Temple.
Anything else that speaks HTTP can be the target instead: set [rocketizer] webhook = "..."
and every command is POSTed there as JSON.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable, Optional

import httpx


@dataclass
class Answer:
    text: str
    steps: list[str] = field(default_factory=list)
    ms: int = 0
    source: str = ""
    ok: bool = True


class Rocketizer:
    def __init__(self, base: str = "http://127.0.0.1:4820", user_id: str = "nikhil", scope: str = "company",
                 timeout: float = 180.0, webhook: str | None = None):
        self.base, self.user_id, self.scope, self.webhook = base.rstrip("/"), user_id, scope, webhook
        self.http = httpx.Client(timeout=httpx.Timeout(timeout, connect=5.0))
        self.history: list[dict] = []

    def health(self) -> tuple[bool, str]:
        if self.webhook:
            return True, f"webhook {self.webhook}"
        try:
            r = self.http.get(f"{self.base}/api/ws/users")
            if r.status_code != 200:
                return False, f"{self.base} -> HTTP {r.status_code}"
            names = {u.get("id"): u.get("name") for u in r.json()}
            who = names.get(self.user_id)
            return True, f"{self.base} ok, answering as {who or self.user_id + ' (unknown user id!)'}"
        except httpx.HTTPError as e:
            return False, f"{self.base} unreachable ({e.__class__.__name__})"

    def ask(self, q: str, on_step: Optional[Callable[[str], None]] = None, extra: dict | None = None) -> Answer:
        if self.webhook:
            return self._hook("ask", q, extra)
        body = {"q": q, "user_id": self.user_id, "scope": self.scope, "channel": "voice", "history": self.history[-2:]}
        ans = Answer("", ok=False)
        try:
            with self.http.stream("POST", f"{self.base}/api/ws/ask", json=body) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        ev = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if ev.get("type") == "step":
                        ans.steps.append(ev.get("title", ""))
                        if on_step:
                            on_step(ev.get("title", ""))
                    elif ev.get("type") == "answer":
                        ans.text, ans.ms, ans.source, ans.ok = ev.get("text", ""), ev.get("ms", 0), ev.get("source", ""), True
                    elif ev.get("type") == "done":
                        break
        except httpx.HTTPError as e:
            ans.text = f"Could not reach Rocketizer at {self.base} ({e.__class__.__name__})."
            return ans
        if ans.ok:
            self.history.append({"q": q, "a": ans.text})
        return ans

    def remember(self, text: str, source: str = "voice note from Temple") -> Answer:
        if self.webhook:
            return self._hook("remember", text)
        try:
            r = self.http.post(f"{self.base}/api/ws/memory", json={"user_id": self.user_id, "scope": "personal", "kind": "note", "channel": "voice",
                                                                    "text": text, "source": source})
            r.raise_for_status()
            return Answer(r.json().get("message", "Saved."))
        except httpx.HTTPError as e:
            return Answer(f"Could not save to Rocketizer ({e.__class__.__name__}).", ok=False)

    def _hook(self, kind: str, text: str, extra: dict | None = None) -> Answer:
        try:
            r = self.http.post(self.webhook, json={"kind": kind, "text": text, "user_id": self.user_id, **(extra or {})})
            r.raise_for_status()
            try:
                j = r.json()
                return Answer(j.get("answer") or j.get("text") or j.get("message") or "Sent.")
            except ValueError:
                return Answer(r.text[:500] or "Sent.")
        except httpx.HTTPError as e:
            return Answer(f"Webhook failed ({e.__class__.__name__}).", ok=False)
