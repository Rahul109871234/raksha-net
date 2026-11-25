"""
emulator/gnuradio_backend.py
============================
GNU Radio <-> RAKSHA-NET ZeroMQ (ZMQ) Telemetry & Control Bridge.

This module connects RAKSHA-NET to physical Software-Defined Radios (SDRs)
like HackRF One, USRP B210, and ADALM-PLUTO running GNU Radio flowgraphs.

Architecture:
  [SDR Antenna / RF Front-End]
              │
              ▼
    GNU Radio Flowgraph (.grc)
      ├─ Demodulator / Decimator (measure RSSI, SNR, Packet Error Rate)
      ├─ ZMQ PUB Sink (tcp://127.0.0.1:5555) ───► Telemetry stream (JSON)
      └─ ZMQ SUB Source (tcp://127.0.0.1:5556) ◄── Control commands (Freq Hop / Failover)
              │
              ▼
      GnuRadioBackend (Python)
              │ (feeds sample() -> LinkTelemetry)
              ▼
   RAKSHA-NET Controller
      ├─ Anomaly Detection (EWMA > 0.60 when RF jamming strikes)
      ├─ Zero-Trust Failover (190ms migration to healthy backup link)
      └─ NIST ML-KEM-768 Native C Post-Quantum Rekeying & Quarantine
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Dict, List, Optional

from common.interfaces import LinkTelemetry

log = logging.getLogger("raksha.gnuradio")

# Standard ports for GNU Radio ZMQ blocks
DEFAULT_TELEMETRY_PORT = 5555  # GNU Radio ZMQ PUB Sink
DEFAULT_CONTROL_PORT   = 5556  # GNU Radio ZMQ SUB Source

class GnuRadioBackend:
    """
    SDR Telemetry backend connecting RAKSHA-NET to live GNU Radio flowgraphs.
    Drop-in replacement for NetworkEmulator and Open5GSBackend.
    """

    def __init__(
        self,
        link_ids: Optional[List[str]] = None,
        telemetry_addr: str = f"tcp://127.0.0.1:{DEFAULT_TELEMETRY_PORT}",
        control_addr: str = f"tcp://127.0.0.1:{DEFAULT_CONTROL_PORT}",
    ):
        self.link_ids = link_ids or ["A-GW", "GW-LEO1", "GW-LEO2", "LEO1-B", "LEO2-B"]
        self.telemetry_addr = telemetry_addr
        self.control_addr = control_addr
        self.t_ms: int = 0

        self._lock = threading.Lock()
        self._cache: Dict[str, Dict] = {}
        self._received_links: set[str] = set()
        self._running = False
        self._thread: Optional[threading.Thread] = None

        self._zmq_ctx = None
        self._zmq_sub = None
        self._zmq_pub = None

        self._init_zmq()

    def _init_zmq(self):
        """Initialize live ZeroMQ subscriber and publisher sockets (no synthetic fallback)."""
        try:
            import zmq
        except ImportError as exc:
            raise RuntimeError(
                "pyzmq is required for real GNU Radio ZMQ telemetry (fallback disabled)."
            ) from exc

        self._zmq_ctx = zmq.Context()

        # Telemetry Subscriber (Reads live RF telemetry from GNU Radio flowgraph)
        self._zmq_sub = self._zmq_ctx.socket(zmq.SUB)
        self._zmq_sub.connect(self.telemetry_addr)
        self._zmq_sub.setsockopt_string(zmq.SUBSCRIBE, "")
        self._zmq_sub.RCVTIMEO = 100

        # Command Publisher (Sends real-time SDR control back to GNU Radio flowgraph)
        self._zmq_pub = self._zmq_ctx.socket(zmq.PUB)
        self._zmq_pub.bind(self.control_addr)

        self._running = True
        self._thread = threading.Thread(target=self._telemetry_listener, daemon=True)
        self._thread.start()
        log.info("[GnuRadioBackend] Connected to live ZMQ telemetry at %s", self.telemetry_addr)

    def tick(self, dt_ms: int = 100):
        self.t_ms += dt_ms

    def wait_for_telemetry(self, link_ids: Optional[List[str]] = None, timeout_s: float = 3.0) -> None:
        """Block until live ZeroMQ frames arrive for all specified links."""
        targets = set(link_ids or self.link_ids)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._lock:
                if targets.issubset(self._received_links):
                    return
            time.sleep(0.01)
        with self._lock:
            missing = sorted(targets - self._received_links)
        raise RuntimeError(
            f"Timed out waiting for live GNU Radio ZMQ frames on {self.telemetry_addr}; missing links={missing}"
        )

    def _telemetry_listener(self):
        """Background thread listening for live RF telemetry messages from GNU Radio."""
        while self._running:
            try:
                raw_msg = self._zmq_sub.recv_string()
                data = json.loads(raw_msg)
                link_id = data.get("link_id")
                if link_id in self.link_ids:
                    with self._lock:
                        self._cache[link_id] = data
                        self._received_links.add(link_id)
            except Exception:
                pass

    def sample(self, link_id: str) -> LinkTelemetry:
        """Sample latest live RF telemetry received via ZMQ (raises if none received)."""
        with self._lock:
            if link_id not in self._received_links or link_id not in self._cache:
                raise RuntimeError(
                    f"No live GNU Radio ZMQ telemetry received for {link_id} on {self.telemetry_addr}."
                )
            stats = dict(self._cache[link_id])
        return LinkTelemetry(
            link_id=link_id,
            t_ms=int(stats.get("t_ms", int(time.time() * 1000))),
            latency_ms=float(stats["latency_ms"]),
            jitter_ms=float(stats["jitter_ms"]),
            loss=float(stats["loss"]),
            throughput_mbps=float(stats["throughput_mbps"]),
            queue_depth=float(stats["queue_depth"]),
        )

    def send(self, link_ids: List[str], n: int = 20):
        import random
        rng = random.Random()
        losses = [self.sample(lid).loss for lid in link_ids]
        ok = sum(1 for _ in range(n) if all(rng.random() > l for l in losses))
        return (ok, n)

    def send_sdr_command(self, action: str, params: Optional[dict] = None):
        """
        Send a real-time control command back to the GNU Radio flowgraph over ZMQ PUB.
        """
        if self._zmq_pub is None:
            raise RuntimeError("GNU Radio ZMQ control publisher is not initialized.")
        cmd = json.dumps({"action": action, "params": params or {}, "timestamp": time.time()})
        self._zmq_pub.send_string(cmd)
        log.info("[GnuRadioBackend] Sent SDR control command: %s", action)

    def set_profile(self, link_id: str, profile: str, ramp_steps: Optional[int] = None):
        """Publish SDR impairment/recovery instruction to GNU Radio over ZMQ (telemetry must come back over ZMQ)."""
        if profile in ("severe", "failed"):
            self.send_sdr_command("jamming_alert", {"link_id": link_id, "profile": profile})
        elif profile == "normal":
            self.send_sdr_command("channel_restored", {"link_id": link_id, "profile": profile})
        else:
            self.send_sdr_command("profile_update", {"link_id": link_id, "profile": profile})

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        for sock in (self._zmq_sub, self._zmq_pub):
            if sock is not None:
                try:
                    sock.close(linger=0)
                except Exception:
                    pass
        if self._zmq_ctx is not None:
            try:
                self._zmq_ctx.term()
            except Exception:
                pass
