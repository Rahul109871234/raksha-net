"""Unit tests for lab/configs.py (no root, no namespaces). Each test pins a bug or rule found while bringing
up the full 5G SA lab on 13 Dec 2026."""
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
from lab import configs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
T = configs.load_topology(ROOT / "lab/topology.yaml")
PKI, RUN, ETC = Path("/pki"), Path("/run"), Path("/etc/open5gs")


def cfg(nf, profile):
    return configs.open5gs_config(T, nf, T["profiles"][profile], PKI, RUN, ETC)[nf]


def test_plmn_keeps_leading_zeros():
    # MNC "01" rendered as int 1 made NG Setup fail with unknown-PLMN
    plmn = cfg("amf", "pq")["guami"][0]["plmn_id"]
    assert plmn == {"mcc": "001", "mnc": "01"}
    assert "mnc: '01'" in configs.dump(configs.open5gs_config(T, "amf", T["profiles"]["pq"], PKI, RUN, ETC))


def test_https_uses_fqdn_and_advertises_it():
    # Open5GS rejects https URIs with IP literals ("HTTPS(TLS) must be set to FQDN")
    amf = cfg("amf", "pq")
    assert amf["sbi"]["client"]["nrf"][0]["uri"] == f"https://nrf.{T['domain']}:7777"
    assert amf["sbi"]["server"][0]["advertise"] == f"amf.{T['domain']}"
    assert amf["default"]["tls"]["server"]["verify_client"] is True


def test_plain_profile_has_no_tls():
    amf = cfg("amf", "plain")
    assert amf["sbi"]["client"]["nrf"][0]["uri"].startswith("http://127.0.0.10")
    assert "default" not in amf


def test_hosts_file_covers_every_nf():
    h = configs.hosts_file(T)
    for nf, v in T["nfs"].items():
        assert f"{v['sbi']} {nf}.{T['domain']}" in h


def test_db_uri_only_for_db_nfs():
    for nf in T["nfs"]:
        full = configs.open5gs_config(T, nf, T["profiles"]["pq"], PKI, RUN, ETC)
        assert ("db_uri" in full) == bool(T["nfs"][nf].get("db"))


def test_swanctl_selectors_match_3gpp_ports():
    ran = configs.swanctl_conf(T, "ran", T["profiles"]["pq"]["ike_proposal"])
    assert "remote_ts = 10.10.1.5/32[sctp/38412]" in ran            # N2 NGAP
    assert "local_ts = 10.100.0.1/32[udp/2152]" in ran               # N3 GTP-U uses 2152 both ways
    assert "remote_ts = 10.100.0.2/32[udp/2152]" in ran
    assert "ke1_mlkem768" in ran and "n4 {" not in ran               # ran does not terminate N4
    core = configs.swanctl_conf(T, "core", T["profiles"]["pq"]["ike_proposal"])
    assert "local_ts = 10.10.1.5/32[sctp/38412]" in core and "[udp/8805]" in core


def test_ue_uses_null_suci_scheme_explicitly():
    # documented gap: SUCI is not PQ-protected; keep it explicit so nobody claims otherwise
    assert configs.ue_config(T)["protectionScheme"] == 0
