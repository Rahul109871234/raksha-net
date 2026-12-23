"""Wire evidence: AF_PACKET capture inside a network namespace -> standard pcap, plus analyzers.

tcpdump cannot drop privileges inside a user namespace, so capture is done with a raw socket in a
forked child that setns()-es into the target namespace (Python >= 3.12 for os.setns).
"""
from __future__ import annotations

import json
import os
import signal
import socket
import struct
import sys
import time
from pathlib import Path

ESP, UDP, SCTP, TCP = 50, 17, 132, 6


class NsCapture:
    def __init__(self, netns: str, iface: str, pcap: Path):
        self.pcap = Path(pcap)
        self.pid = os.fork()
        if self.pid == 0:
            self._child(netns, iface)

    def _child(self, netns, iface):
        fd = None
        s = None
        f = None
        try:
            fd = os.open(f"/run/netns/{netns}", os.O_RDONLY)
            os.setns(fd, os.CLONE_NEWNET)
            s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
            s.bind((iface, 0)); s.settimeout(0.2)
            f = open(self.pcap, "wb")
            f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
            stop = {"v": False}
            signal.signal(signal.SIGTERM, lambda *_: stop.__setitem__("v", True))
            while not stop["v"]:
                try:
                    pkt, addr = s.recvfrom(65535)
                except (socket.timeout, InterruptedError):
                    continue
                if iface == "lo" and addr[2] == socket.PACKET_OUTGOING:
                    continue  # loopback shows each packet twice
                if iface != "lo" and addr[2] == socket.PACKET_OUTGOING:
                    pass  # on veth keep both directions (outgoing = sent by this ns)
                ts = time.time()
                f.write(struct.pack("<IIII", int(ts), int((ts % 1) * 1e6), len(pkt), len(pkt)) + pkt)
                f.flush()  # analyzers may read the pcap while capture is still running
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"NsCapture({netns}, {iface}) failed: {e}\n")
        finally:
            for h in (f, s):
                if h is not None:
                    try:
                        h.close()
                    except OSError:
                        pass
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            os._exit(0)

    def stop(self):
        try:
            os.kill(self.pid, signal.SIGTERM)
            os.waitpid(self.pid, 0)
        except (ProcessLookupError, ChildProcessError):
            pass


def packets(pcap: Path):
    data = Path(pcap).read_bytes()
    off = 24
    while off + 16 <= len(data):
        _, _, incl, _ = struct.unpack("<IIII", data[off:off + 16])
        yield data[off + 16:off + 16 + incl]
        off += 16 + incl


def _ip(pkt):
    if len(pkt) < 34 or pkt[12:14] != b"\x08\x00":
        return None
    ip = pkt[14:]
    ihl = (ip[0] & 15) * 4
    tot_len = min(struct.unpack(">H", ip[2:4])[0], len(ip))
    if ihl < 20 or tot_len < ihl:
        return None
    return ip[9], ip[ihl:tot_len], socket.inet_ntoa(ip[12:16]), socket.inet_ntoa(ip[16:20])


def link_summary(pcap: Path, proto: int, port: int) -> dict:
    """Count ESP packets vs cleartext packets of the protected protocol/port on an N2/N3/N4 link."""
    esp = clear = other = ike = 0
    for p in packets(pcap):
        r = _ip(p)
        if not r:
            continue
        pr, l4, _, _ = r
        if pr == ESP:
            esp += 1
        elif pr == proto and len(l4) >= 4 and port in struct.unpack(">HH", l4[:4]):
            clear += 1
        elif pr == UDP and len(l4) >= 4 and {500, 4500} & set(struct.unpack(">HH", l4[:4])):
            ike += 1
        else:
            other += 1
    return {"esp_packets": esp, "cleartext_protocol_packets": clear, "ike_packets": ike, "other_packets": other}


_TLS_GROUP_IDS = {0x11EC: "X25519MLKEM768", 0x001D: "X25519", 0x0017: "secp256r1", 0x0201: "MLKEM768"}


def _parse_server_group(s2c: bytes) -> dict:
    """Minimal pure-byte ServerHello key_share (0x0033) fallback when tls_link cannot import."""
    if len(s2c) < 44 or s2c[0] != 0x16 or s2c[5] != 0x02:
        return {"selected_group": None}
    n = struct.unpack(">H", s2c[3:5])[0]
    body = s2c[9:5 + n] if len(s2c) >= 5 + n else b""
    i = 34
    if i >= len(body):
        return {"selected_group": None}
    i += 1 + body[i] + 3
    if i + 2 > len(body):
        return {"selected_group": None}
    end = min(i + 2 + struct.unpack(">H", body[i:i + 2])[0], len(body))
    i += 2
    while i + 4 <= end:
        t, ln = struct.unpack(">HH", body[i:i + 4])
        if t == 0x0033 and ln >= 4 and i + 4 + 4 <= end:
            g = struct.unpack(">H", body[i + 4:i + 6])[0]
            return {"selected_group": _TLS_GROUP_IDS.get(g, hex(g))}
        i += 4 + ln
    return {"selected_group": None}


def _get_parse_hello():
    try:
        from migration.tls_link import parse_hello
        return parse_hello
    except (ImportError, RuntimeError):
        return lambda _c2s, s2c: _parse_server_group(s2c)


def sbi_summary(pcap: Path, port: int = 7777) -> dict:
    """Reassemble TCP/7777 flows on the core loopback; report TLS groups and any cleartext HTTP/2."""
    parse_hello = _get_parse_hello()
    flows: dict = {}
    for p in packets(pcap):
        r = _ip(p)
        if not r or r[0] != TCP:
            continue
        _, tcp, src, dst = r
        if len(tcp) < 20:
            continue
        sp, dp, seq = struct.unpack(">HHI", tcp[:8])
        doff = (tcp[12] >> 4) * 4
        if doff < 20 or doff > len(tcp):
            continue
        payload = tcp[doff:]
        if not payload or port not in (sp, dp):
            continue
        to_srv = dp == port
        cli = (src, sp) if to_srv else (dst, dp)
        srv = dst if to_srv else src
        flows.setdefault((cli, srv), {True: {}, False: {}})[to_srv].setdefault(seq, payload)
    groups, plaintext_h2, tls_flows, pairs = {}, 0, 0, set()
    for (cli, srv), d in flows.items():
        c2s = b"".join(v for _, v in sorted(d[True].items()))
        s2c = b"".join(v for _, v in sorted(d[False].items()))
        if c2s.startswith(b"PRI * HTTP/2.0"):
            plaintext_h2 += 1
            pairs.add((cli[0], srv, "h2c"))
            continue
        h = parse_hello(c2s, s2c)
        if h["selected_group"]:
            tls_flows += 1
            groups[h["selected_group"]] = groups.get(h["selected_group"], 0) + 1
            pairs.add((cli[0], srv, h["selected_group"]))
    return {"tcp_flows": len(flows), "tls_flows": tls_flows, "selected_groups": groups,
            "cleartext_http2_flows": plaintext_h2, "client_server_pairs": sorted(pairs)}


if __name__ == "__main__":
    import sys
    print(json.dumps(sbi_summary(Path(sys.argv[1])), indent=2))
