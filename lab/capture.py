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
            f.close()
        finally:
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
    return ip[9], ip[ihl:struct.unpack(">H", ip[2:4])[0]], socket.inet_ntoa(ip[12:16]), socket.inet_ntoa(ip[16:20])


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


def sbi_summary(pcap: Path, port: int = 7777) -> dict:
    """Reassemble TCP/7777 flows on the core loopback; report TLS groups and any cleartext HTTP/2."""
    from migration.tls_link import parse_hello
    flows: dict = {}
    for p in packets(pcap):
        r = _ip(p)
        if not r or r[0] != TCP:
            continue
        _, tcp, src, dst = r
        sp, dp, seq = struct.unpack(">HHI", tcp[:8])
        payload = tcp[(tcp[12] >> 4) * 4:]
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
