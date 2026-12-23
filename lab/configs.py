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


def hnet_dir(t: dict, pki: Path, root: Path = None) -> Path:
    cand = Path(pki) / "hnet"
    if (cand / "raksha-h1-x25519.pub.hex").exists():
        return cand
    kd = (t.get("suci") or {}).get("keys_dir")
    if kd and root is not None:
        rel = Path(root) / kd
        if rel.exists():
            return rel
    return cand


# ----------------------------------------------------------------------------- Open5GS
def _tls_block(nf: str, pki: Path, groups: str = None, min_version: str = None) -> dict:
    blk = {"tls": {
        "server": {"scheme": "https", "private_key": str(pki / f"{nf}.key"), "cert": str(pki / f"{nf}.chain.pem"),
                   "verify_client": True, "verify_client_cacert": str(pki / "ca-bundle.pem")},
        "client": {"scheme": "https", "cacert": str(pki / "ca-bundle.pem"),
                   "client_private_key": str(pki / f"{nf}.key"), "client_cert": str(pki / f"{nf}.chain.pem")}}}
    if groups:  # needs the RAKSHA patch (configurable groups); stock Open5GS ignores unknown keys
        blk["tls"]["server"]["groups"] = groups
        blk["tls"]["client"]["groups"] = groups
    if min_version:  # needs patch 0005 (configurable min_version); stock Open5GS ignores unknown keys
        blk["tls"]["server"]["min_version"] = min_version
        blk["tls"]["client"]["min_version"] = min_version
    return blk


def open5gs_config(t: dict, nf: str, prof: dict, pki: Path, run: Path, o5_etc: Path, hnet_dir_path: Path = None) -> dict:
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
            is_patched = prof.get("open5gs") == "patched"
            body["default"] = _tls_block(
                nf, pki,
                groups=grp if is_patched else None,
                min_version=prof.get("tls_min_version", "TLSv1.3") if is_patched else None,
            )
            if is_patched and "raksha_nf" in t:
                body["default"]["allowed_nf_types"] = ["NWDAF"]   # patch 0003: let the RAKSHA CAF see every NF
            if is_patched and prof.get("token_gate"):          # patch 0006: NF-native ML-DSA-65 OAuth2 enforcement
                if nf == "udm":
                    body["default"]["oauth2"] = {
                        "require": True, "issuer_cert": str(pki / "nrf.crt"), "nf_type": "UDM",
                    }
                elif nf in ("ausf", "amf", "smf", "pcf"):
                    body["default"]["oauth2"] = {
                        "tokens": {"nudm": str(run / "cfg" / f"oauth2-{nf}.token")},
                    }
    plmn = _plmn(t)
    ns = t["namespaces"]
    if nf == "nrf":
        body["serving"] = [{"plmn_id": dict(plmn)}]
    elif nf == "udm":
        hnet = o5_etc / "hnet"
        body["hnet"] = [{"id": 1, "scheme": 1, "key": str(hnet / "curve25519-1.key")},
                        {"id": 2, "scheme": 2, "key": str(hnet / "secp256r1-2.key")}]
        if prof.get("suci_scheme") == 12:  # RAKSHA-H1 (needs the patched UDM)
            kd = hnet_dir_path if hnet_dir_path is not None else (pki / "hnet")  # pki/out/hnet, written by: python -m migration.pq_suci keygen --dir pki/out/hnet
            body["hnet"].append({"id": t["suci"]["hn_key_id"], "scheme": 12, "key": str(kd / "raksha-h1-x25519.key"),
                                 "kem_key": str(kd / "raksha-h1-mlkem768.dk")})
    elif nf == "nssf":
        body["sbi"]["client"]["nsi"] = [{"uri": nrf_uri, "s_nssai": {"sst": t["slice"]["sst"]}}]
    elif nf == "amf":
        body.update({
            "ngap": {"server": [{"address": ns[nf_ns(t, "amf")]["links"]["n2"]}]},
            "guami": [{"plmn_id": dict(plmn), "amf_id": {"region": 2, "set": 1}}],
            "tai": [{"plmn_id": dict(plmn), "tac": t["tac"]}],
            "plmn_support": [{"plmn_id": dict(plmn), "s_nssai": [{"sst": t["slice"]["sst"]}]}],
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
        key_path = Path(hn_profile_a_key)
        if not key_path.exists():
            raise FileNotFoundError(f"Profile A home-network key missing: {key_path}")
        # derive the public key from the key the UDM actually loads (packaged keys differ from UERANSIM's sample)
        from cryptography.hazmat.primitives import serialization
        sk = serialization.load_pem_private_key(key_path.read_bytes(), None)
        key = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    if scheme == 12:
        if not hnet_dir:
            raise ValueError("hnet_dir is required when suci_scheme=12")
        key = (Path(hnet_dir) / "raksha-h1-x25519.pub.hex").read_text().strip()
        key_id = t["suci"]["hn_key_id"]
        extra = {"homeNetworkKemPublicKeyFile": str(Path(hnet_dir) / "raksha-h1-mlkem768.ek")}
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


def srsran_gnb_config(t: dict, zmq_rf: bool = True, log_path: str = "/tmp/srsran_gnb.log",
                      band: int = 3, dl_arfcn: int = 368500) -> dict:
    """Render an srsRAN Project / OCUDU gnb.yml wired to the lab's AMF/UPF IPsec endpoints."""
    ran = t["namespaces"]["ran"]["links"]
    amf_n2 = t["namespaces"][nf_ns(t, "amf")]["links"]["n2"]
    plmn_id = f"{t['plmn']['mcc']}{t['plmn']['mnc']}"
    sdr = ({"device_driver": "zmq",
            "device_args": "tx_port=tcp://127.0.0.1:2000,rx_port=tcp://127.0.0.1:2001,base_srate=23.04e6"}
           if zmq_rf else {"device_driver": "uhd", "device_args": "type=b200"})
    return {
        "gnb_id": 411,
        "gnb_id_bit_length": 22,
        "ran_node_name": "raksha-gnb0",
        "amf": {"addr": amf_n2, "port": 38412, "bind_addr": ran["n2"],
                "supported_tracking_areas": [{"tac": t["tac"],
                                              "plmn_list": [{"plmn": plmn_id,
                                                             "tai_slice_support_list": [{"sst": t["slice"]["sst"]}]}]}]},
        "cu_up": {"upf": {"bind_addr": ran["n3"]}},
        "ru_sdr": {**sdr, "srate": 23.04, "tx_gain": 75, "rx_gain": 75},
        "cell_cfg": {"dl_arfcn": dl_arfcn, "band": band, "channel_bandwidth_MHz": 10,
                     "common_scs": 15, "plmn": plmn_id, "tac": t["tac"],
                     "slicing": [{"sst": t["slice"]["sst"]}]},
        "log": {"filename": log_path, "all_level": "info"},
    }


def srsue_config(t: dict, netns: str = "ue1", dev: str = "tun_srsue", zmq_rf: bool = True,
                 band: int = 3, nof_carriers: int = 1) -> str:
    """Render matching srsUE configuration for ZMQ virtual RF or USRP hardware."""
    s = t["subscriber"]
    rf_args = ("tx_port=tcp://127.0.0.1:2001,rx_port=tcp://127.0.0.1:2000,base_srate=23.04e6"
               if zmq_rf else "type=b200")
    rf_drv = "zmq" if zmq_rf else "uhd"
    gw_netns = f"netns = {netns}\n" if netns else ""
    return (
        f"[rf]\nfreq_offset = 0\nsrate = 23.04e6\ndevice_name = {rf_drv}\n"
        f"device_args = {rf_args}\n\n"
        f"[rat.nr]\nbands = {band}\nnof_carriers = {nof_carriers}\n\n"
        f"[rrc]\nrelease = 15\n\n"
        f"[usim]\nalgo = milenage\nop_type = OPC\nopc = {s['opc']}\nk = {s['k']}\n"
        f"imsi = {s['imsi']}\namf = {s['amf']}\n\n"
        f"[nas]\napn = {s['dnn']}\napn_protocol = ipv4\n\n"
        f"[gw]\n{gw_netns}ip_devname = {dev}\n"
    )


def namespace_manifest(t: dict, ns_name: str, prof: dict, pki: Path, run: Path,
                       o5_etc: Path, hnet_dir_path: Path = None) -> dict:
    """Per-host deployment manifest for --only-ns <ns_name> (VMs / multi-host topologies)."""
    if ns_name not in t["namespaces"]:
        raise ValueError(f"Unknown namespace {ns_name!r}; available: {sorted(t['namespaces'])}")
    db_ns = t.get("db_ns", "core")
    nfs = [n for n in t["start_order"] if nf_ns(t, n) == ns_name]
    has_upf = ns_name == "upf"
    has_db = ns_name == db_ns
    has_caf = bool(prof.get("sbi_tls") and "raksha_nf" in t and t["raksha_nf"].get("ns", "core") == ns_name)
    has_ran = ns_name == "ran"
    ipsec_ifaces = [
        iface for iface, spec in t["ipsec_interfaces"].items()
        if prof.get("ipsec") and ns_name in (spec["initiator"], spec["responder"])
    ]
    rendered_nfs = {n: open5gs_config(t, n, prof, pki, run, o5_etc, hnet_dir_path)
                    for n in (nfs + (["upf"] if has_upf else []))}
    return {
        "namespace": ns_name,
        "profile": prof,
        "nfs": nfs,
        "has_db": has_db,
        "has_upf": has_upf,
        "has_caf": has_caf,
        "has_ran": has_ran,
        "ipsec_interfaces": ipsec_ifaces,
        "links": dict(t["namespaces"][ns_name].get("links", {})),
        "routes": [r for r in t.get("routes", []) if r.get("ns") == ns_name],
        "sbi_ips": ([t["nfs"][n]["sbi"] for n in nfs] +
                    ([t["raksha_nf"]["sbi"]] if has_caf else [])),
        "configs": rendered_nfs,
    }


def dump(cfg: dict) -> str:
    return yaml.safe_dump(cfg, sort_keys=False, default_flow_style=False)
