"""Render every Open5GS, UERANSIM and strongSwan config from lab/topology.yaml.

Nothing here is hand-maintained per NF: change the topology or the profile, re-render, re-run.
"""
from __future__ import annotations

from pathlib import Path

import yaml


def load_topology(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text())


def nf_ns(t: dict, nf: str) -> str:
    """Namespace hosting an NF (single-site topologies default everything to 'core'; UPF lives in 'upf')."""
    if nf == "upf":
        return "upf"
    return t["nfs"].get(nf, {}).get("ns", "core")


def _plmn(t):
    return {"mcc": str(t["plmn"]["mcc"]), "mnc": str(t["plmn"]["mnc"])}  # keep leading zeros: MNC length matters


# ----------------------------------------------------------------------------- Open5GS
def _tls_block(nf: str, pki: Path, groups: str = None) -> dict:
    blk = {"tls": {
        "server": {"scheme": "https", "private_key": str(pki / f"{nf}.key"), "cert": str(pki / f"{nf}.chain.pem"),
                   "verify_client": True, "verify_client_cacert": str(pki / "ca-bundle.pem")},
        "client": {"scheme": "https", "cacert": str(pki / "ca-bundle.pem"),
                   "client_private_key": str(pki / f"{nf}.key"), "client_cert": str(pki / f"{nf}.chain.pem")}}}
    if groups:  # needs the RAKSHA patch (configurable groups); stock Open5GS ignores unknown keys
        blk["tls"]["server"]["groups"] = groups
        blk["tls"]["client"]["groups"] = groups
    return blk


def open5gs_config(t: dict, nf: str, prof: dict, pki: Path, run: Path, o5_etc: Path) -> dict:
    sbi_ip = t["nfs"][nf]["sbi"] if nf in t["nfs"] else None
    scheme = "https" if prof["sbi_tls"] else "http"
    # Open5GS requires an FQDN for https URIs; names match the certificate SANs and lab /etc/hosts
    nrf_host = f"nrf.{t['domain']}" if prof["sbi_tls"] else t["nfs"]["nrf"]["sbi"]
    nrf_uri = f"{scheme}://{nrf_host}:7777"
    body: dict = {}
    if sbi_ip:
        srv = {"address": sbi_ip, "port": 7777}
        if prof["sbi_tls"]:
            srv["advertise"] = f"{nf}.{t['domain']}"
        body["sbi"] = {"server": [srv]}
        if nf != "nrf":
            body["sbi"]["client"] = {"nrf": [{"uri": nrf_uri}]}
        if prof["sbi_tls"]:
            grp = prof.get("nf_groups_override", {}).get(nf, prof["tls_groups"])
            body["default"] = _tls_block(nf, pki, grp if prof.get("open5gs") == "patched" else None)
            if prof.get("open5gs") == "patched" and "raksha_nf" in t:
                body["default"]["allowed_nf_types"] = ["NWDAF"]   # patch 0003: let the RAKSHA CAF see every NF
    plmn = _plmn(t)
    ns = t["namespaces"]
    if nf == "nrf":
        body["serving"] = [{"plmn_id": plmn}]
    elif nf == "udm":
        hnet = o5_etc / "hnet"
        body["hnet"] = [{"id": 1, "scheme": 1, "key": str(hnet / "curve25519-1.key")},
                        {"id": 2, "scheme": 2, "key": str(hnet / "secp256r1-2.key")}]
        if prof.get("suci_scheme") == 12:  # RAKSHA-H1 (needs the patched UDM)
            kd = pki / "hnet"  # pki/out/hnet, written by: python -m migration.pq_suci keygen --dir pki/out/hnet
            body["hnet"].append({"id": t["suci"]["hn_key_id"], "scheme": 12, "key": str(kd / "raksha-h1-x25519.key"),
                                 "kem_key": str(kd / "raksha-h1-mlkem768.dk")})
    elif nf == "nssf":
        body["sbi"]["client"]["nsi"] = [{"uri": nrf_uri, "s_nssai": {"sst": t["slice"]["sst"]}}]
    elif nf == "amf":
        body.update({
            "ngap": {"server": [{"address": ns[nf_ns(t, "amf")]["links"]["n2"]}]},
            "guami": [{"plmn_id": plmn, "amf_id": {"region": 2, "set": 1}}],
            "tai": [{"plmn_id": plmn, "tac": t["tac"]}],
            "plmn_support": [{"plmn_id": plmn, "s_nssai": [{"sst": t["slice"]["sst"]}]}],
            "security": {"integrity_order": ["NIA2", "NIA1", "NIA0"], "ciphering_order": ["NEA2", "NEA1", "NEA0"]},
            "network_name": {"full": "RAKSHA-NET", "short": "RAKSHA"},
            "amf_name": "raksha-amf0", "time": {"t3512": {"value": 540}}})
    elif nf == "smf":
        u = t["upf"]["session"]
        body.update({
            "pfcp": {"server": [{"address": ns[nf_ns(t, "smf")]["links"]["n4"]}],
                     "client": {"upf": [{"address": ns["upf"]["links"]["n4"]}]}},
            "gtpu": {"server": [{"address": ns[nf_ns(t, "smf")]["links"]["n4"]}]},
            "session": [{"subnet": u["subnet"], "gateway": u["gateway"]}],
            "dns": ["8.8.8.8"], "mtu": 1400})
    elif nf == "upf":
        u = t["upf"]["session"]
        body = {"pfcp": {"server": [{"address": ns["upf"]["links"]["n4"]}]},
                "gtpu": {"server": [{"address": ns["upf"]["links"]["n3"]}]},
                "session": [{"subnet": u["subnet"], "gateway": u["gateway"], "dev": u["tun"]}]}
    cfg = {"logger": {"file": {"path": str(run / "logs" / f"{nf}.log")}, "level": "info"},
           "global": {"max": {"ue": 64}}, nf: body}
    if t["nfs"].get(nf, {}).get("db"):
        cfg = {"db_uri": "mongodb://127.0.0.1/open5gs", **cfg}
    return cfg


# ----------------------------------------------------------------------------- UERANSIM
def gnb_config(t: dict) -> dict:
    ran = t["namespaces"]["ran"]["links"]
    return {"mcc": t["plmn"]["mcc"], "mnc": t["plmn"]["mnc"], "nci": "0x000000010", "idLength": 32, "tac": t["tac"],
            "linkIp": "127.0.0.1", "ngapIp": ran["n2"], "gtpIp": ran["n3"],
            "amfConfigs": [{"address": t["namespaces"][nf_ns(t, "amf")]["links"]["n2"], "port": 38412}],
            "slices": [{"sst": t["slice"]["sst"]}], "ignoreStreamIds": True, "cellAccessType": "nr"}


def ue_config(t: dict, prof: dict = None, hnet_dir: Path = None, hn_profile_a_key: Path = None) -> dict:
    s = t["subscriber"]
    scheme = (prof or {}).get("suci_scheme", 0)  # 0 = null scheme (SUPI in clear); 1 = ECIES Profile A; 12 = RAKSHA-H1 hybrid PQ
    extra, key, key_id = {}, "5a8d38864820197c3394b92613b20b91633cbd897119273bf8e4a6f4eec0a650", 1
    if scheme == 1 and hn_profile_a_key:
        # derive the public key from the key the UDM actually loads (packaged keys differ from UERANSIM's sample)
        from cryptography.hazmat.primitives import serialization
        sk = serialization.load_pem_private_key(Path(hn_profile_a_key).read_bytes(), None)
        key = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    if scheme == 12:
        key = (hnet_dir / "raksha-h1-x25519.pub.hex").read_text().strip()
        key_id = t["suci"]["hn_key_id"]
        extra = {"homeNetworkKemPublicKeyFile": str(hnet_dir / "raksha-h1-mlkem768.ek")}
    return {"supi": f"imsi-{s['imsi']}", "mcc": t["plmn"]["mcc"], "mnc": t["plmn"]["mnc"],
            "protectionScheme": scheme, **extra,
            "homeNetworkPublicKey": key,
            "homeNetworkPublicKeyId": key_id, "routingIndicator": "0000",
            "key": s["k"], "op": s["opc"], "opType": "OPC", "amf": s["amf"],
            "imei": "356938035643803", "imeiSv": "4370816125816151", "tunNetmask": "255.255.0.0",
            "useNamespace": False, "nsNamePrefix": "ueransim", "gnbSearchList": ["127.0.0.1"],
            "uacAic": {"mps": False, "mcs": False},
            "uacAcc": {"normalClass": 0, "class11": False, "class12": False, "class13": False, "class14": False, "class15": False},
            "sessions": [{"type": "IPv4", "apn": s["dnn"], "slice": {"sst": t["slice"]["sst"]}}],
            "configured-nssai": [{"sst": t["slice"]["sst"]}], "default-nssai": [{"sst": t["slice"]["sst"]}],
            "integrity": {"IA1": True, "IA2": True, "IA3": True}, "ciphering": {"EA1": True, "EA2": True, "EA3": True},
            "integrityMaxRate": {"uplink": "full", "downlink": "full"}}


# ----------------------------------------------------------------------------- strongSwan
PLUGINS = ("random nonce openssl ml pem pkcs1 pkcs8 x509 revocation constraints pubkey kernel-netlink "
           "socket-default vici updown kdf drbg")


def strongswan_conf(nsdir: Path) -> str:
    return f"""charon {{
  load = {PLUGINS}
  install_routes = no
  retransmit_timeout = 4.0
  plugins {{ vici {{ socket = unix://{nsdir}/run/charon.vici }} }}
  filelog {{ log {{ path = {nsdir}/charon.log
                   default = 1
                   ike = 2
                   time_format = %H:%M:%S }} }}
}}
"""


def swanctl_conf(t: dict, ns_name: str, proposal: str) -> str:
    """One IKE connection per interface this namespace terminates."""
    ns = t["namespaces"]
    me_cert = ns[ns_name]["host_cert"]
    ke = proposal.split("prfsha384-", 1)[1]
    conns = []
    for iface, spec in t["ipsec_interfaces"].items():
        if ns_name not in (spec["initiator"], spec["responder"]):
            continue
        peer = spec["responder"] if ns_name == spec["initiator"] else spec["initiator"]
        mine, theirs = ns[ns_name]["links"][iface], ns[peer]["links"][iface]
        port = spec["port"]
        if spec.get("both_ports"):
            lts, rts = f"{mine}/32[{spec['proto']}/{port}]", f"{theirs}/32[{spec['proto']}/{port}]"
        elif ns_name == spec["responder"]:
            lts, rts = f"{mine}/32[{spec['proto']}/{port}]", f"{theirs}/32[{spec['proto']}]"
        else:
            lts, rts = f"{mine}/32[{spec['proto']}]", f"{theirs}/32[{spec['proto']}/{port}]"
        conns.append(f"""  {iface} {{
    version = 2
    local_addrs = {mine}
    remote_addrs = {theirs}
    proposals = {proposal}
    fragmentation = yes
    local {{ auth = pubkey
             certs = {me_cert}.crt
             id = "{me_cert}.n3.{t['domain']}" }}
    remote {{ auth = pubkey
              id = "{ns[peer]['host_cert']}.n3.{t['domain']}" }}
    children {{
      {iface} {{
        mode = transport
        local_ts = {lts}
        remote_ts = {rts}
        esp_proposals = aes256gcm16-{ke}
      }}
    }}
  }}""")
    return "connections {\n" + "\n".join(conns) + "\n}\n"


def hosts_file(t: dict) -> str:
    lines = ["127.0.0.1 localhost"] + [f"{v['sbi']} {nf}.{t['domain']} {nf}" for nf, v in t["nfs"].items()]
    if "raksha_nf" in t:
        lines.append(f"{t['raksha_nf']['sbi']} raksha.{t['domain']} raksha")
    return "\n".join(lines) + "\n"


def dump(cfg: dict) -> str:
    return yaml.safe_dump(cfg, sort_keys=False, default_flow_style=False)
