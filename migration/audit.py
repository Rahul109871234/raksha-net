"""Tamper-evident (hash-chained) audit log."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import List, Optional


class AuditLog:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else None
        self.events: List[dict] = []
        self._prev = "0" * 64
        self._lock = threading.Lock()
        self.t0 = time.perf_counter()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("")

    def log(self, kind: str, **fields) -> dict:
        with self._lock:
            ev = {"t_ms": round((time.perf_counter() - self.t0) * 1000, 2), "kind": kind, **fields, "prev": self._prev}
            ev["hash"] = hashlib.sha256(json.dumps(ev, sort_keys=True, default=str).encode()).hexdigest()
            self._prev = ev["hash"]
            self.events.append(ev)
            if self.path:
                with self.path.open("a") as f:
                    f.write(json.dumps(ev, default=str) + "\n")
            return ev

    @staticmethod
    def verify_chain(events: List[dict]) -> bool:
        prev = "0" * 64
        for ev in events:
            body = {k: v for k, v in ev.items() if k != "hash"}
            if body["prev"] != prev:
                return False
            if hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest() != ev["hash"]:
                return False
            prev = ev["hash"]
        return True
