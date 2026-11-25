from __future__ import annotations

import json
import socket
import time

import pytest

from controller.controller import Controller
from controller.security_engine import BACKEND
from emulator.gnuradio_backend import GnuRadioBackend


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_gnuradio_requires_live_zmq_frames_without_fallback():
    """Verify GnuRadioBackend raises immediately if no live ZeroMQ telemetry was received."""
    import zmq  # Real pyzmq required; no fallback allowed

    tel_port = _free_tcp_port()
    ctrl_port = _free_tcp_port()
    backend = GnuRadioBackend(
        link_ids=["GW-LEO1"],
        telemetry_addr=f"tcp://127.0.0.1:{tel_port}",
        control_addr=f"tcp://127.0.0.1:{ctrl_port}",
    )
    try:
        with pytest.raises(RuntimeError):
            backend.sample("GW-LEO1")
    finally:
        backend.stop()


def test_gnuradio_real_zmq_loopback_failover_and_pqc_rekey():
    """Verify real ZeroMQ telemetry streaming -> failover -> ML-KEM-768 rekey -> SDR command."""
    import zmq

    links = ["A-GW", "GW-LEO1", "GW-LEO2", "LEO1-B", "LEO2-B"]
    tel_port = _free_tcp_port()
    ctrl_port = _free_tcp_port()
    tel_addr = f"tcp://127.0.0.1:{tel_port}"
    ctrl_addr = f"tcp://127.0.0.1:{ctrl_port}"

    ctx = zmq.Context()
    pub_tel = ctx.socket(zmq.PUB)
    pub_tel.bind(tel_addr)

    sub_ctrl = ctx.socket(zmq.SUB)
    sub_ctrl.connect(ctrl_addr)
    sub_ctrl.setsockopt_string(zmq.SUBSCRIBE, "")
    sub_ctrl.RCVTIMEO = 1500

    backend = GnuRadioBackend(link_ids=links, telemetry_addr=tel_addr, control_addr=ctrl_addr)
    try:
        # Publish live nominal RF frames until ZeroMQ subscriber latches
        nominal_payload = {
            "latency_ms": 20.0,
            "jitter_ms": 1.5,
            "loss": 0.01,
            "throughput_mbps": 48.0,
            "queue_depth": 0.1,
            "snr_db": 24.5,
        }
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            for lid in links:
                pub_tel.send_string(json.dumps({"link_id": lid, "t_ms": int(time.time() * 1000), **nominal_payload}))
            try:
                backend.wait_for_telemetry(timeout_s=0.1)
                break
            except RuntimeError:
                pass
        else:
            backend.wait_for_telemetry(timeout_s=0.5)

        ctrl = Controller(net=backend, detector_name="graphsage", allow_recovery=True, verbose=False)
        for _ in range(5):
            for lid in links:
                pub_tel.send_string(json.dumps({"link_id": lid, "t_ms": int(time.time() * 1000), **nominal_payload}))
            time.sleep(0.02)
            dec, _, _ = ctrl.step(dt_ms=100)
        assert dec.chosen == "R1"
        assert BACKEND == "liboqs-ML-KEM-768"

        # Inject real degraded RF frames over ZMQ on GW-LEO1 & LEO1-B
        jammed_payload = {
            "latency_ms": 170.0,
            "jitter_ms": 45.0,
            "loss": 0.42,
            "throughput_mbps": 8.0,
            "queue_depth": 0.9,
            "snr_db": 2.1,
        }
        for _ in range(12):
            for lid in links:
                payload = jammed_payload if lid in ("GW-LEO1", "LEO1-B") else nominal_payload
                pub_tel.send_string(json.dumps({"link_id": lid, "t_ms": int(time.time() * 1000), **payload}))
            time.sleep(0.03)
            dec, _, _ = ctrl.step(dt_ms=100)

        assert ctrl.router.active == "R2"
        assert any(ctrl.state[l].isolated for l in ("GW-LEO1", "LEO1-B"))
        assert ctrl.sec.suite.hybrid

        # Verify SDR command actually travels over ZeroMQ PUB -> SUB
        backend.send_sdr_command("frequency_hop", {"link_id": "GW-LEO1", "target_freq_mhz": 915.0})
        cmd_raw = sub_ctrl.recv_string()
        cmd = json.loads(cmd_raw)
        assert cmd["action"] == "frequency_hop"
        assert cmd["params"]["link_id"] == "GW-LEO1"
    finally:
        backend.stop()
        pub_tel.close(linger=0)
        sub_ctrl.close(linger=0)
        ctx.term()
