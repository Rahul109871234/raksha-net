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


def test_patched_profile_enforces_tls13_min_version():
    udm = cfg("udm", "pq-native")
    assert udm["default"]["tls"]["server"]["min_version"] == "TLSv1.3"
    assert udm["default"]["tls"]["client"]["min_version"] == "TLSv1.3"
    assert "min_version" not in cfg("udm", "pq")["default"]["tls"]["server"]


def test_pq_suci_configures_native_oauth2():
    udm = cfg("udm", "pq-suci")
    assert udm["default"]["oauth2"] == {
        "require": True, "issuer_cert": str(PKI / "nrf.crt"), "nf_type": "UDM",
    }
    for caller in ("ausf", "amf", "smf", "pcf"):
        c = cfg(caller, "pq-suci")
        assert c["default"]["oauth2"]["tokens"]["nudm"] == str(RUN / "cfg" / f"oauth2-{caller}.token")
    assert "oauth2" not in cfg("udm", "pq-native")["default"]


def test_srsran_and_multihost_manifest_and_render_only(tmp_path):
    from lab.core import CoreLab
    gnb = configs.srsran_gnb_config(T)
    assert gnb["amf"]["addr"] == "10.10.1.5" and gnb["amf"]["bind_addr"] == "10.10.1.1"
    assert gnb["cu_up"]["upf"]["bind_addr"] == "10.100.0.1"
    assert gnb["cell_cfg"]["plmn"] == "00101" and gnb["ru_sdr"]["device_driver"] == "zmq"
    ue_txt = configs.srsue_config(T)
    assert "imsi = 001010000000001" in ue_txt and "ip_devname = tun_srsue" in ue_txt

    dist = configs.load_topology(ROOT / "lab/topology_distributed.yaml")
    edge_m = configs.namespace_manifest(dist, "edge", dist["profiles"]["pq-native"], PKI, RUN, ETC)
    assert edge_m["nfs"] == ["smf", "amf"] and edge_m["has_db"] is False and edge_m["has_upf"] is False
    assert edge_m["ipsec_interfaces"] == ["n2", "n4"]

    lab = CoreLab(ROOT / "lab/topology_distributed.yaml", "pq-native", tmp_path / "out", work=tmp_path / "work")
    lab.only_ns = "edge"
    lab.render_only = True
    lab.ran_backend = "srsran"
    res = lab.run_all()
    assert res["pass"] is True and res["manifests"]["edge"]["nfs"] == ["smf", "amf"]
    assert (tmp_path / "out/pq-native/cfg/amf.yaml").exists()
    assert (tmp_path / "out/pq-native/cfg/swanctl-edge.conf").exists()


def test_amf_yaml_has_no_yaml_anchors():
    dumped = configs.dump(configs.open5gs_config(T, "amf", T["profiles"]["pq"], PKI, RUN, ETC))
    assert "&id" not in dumped and "*id" not in dumped


def test_srsue_config_supports_nr_and_empty_netns(tmp_path):
    from lab.core import CoreLab

    ue_txt = configs.srsue_config(T, netns="", zmq_rf=False)
    assert "[rat.nr]" in ue_txt and "bands = 3" in ue_txt and "[rrc]" in ue_txt
    assert "device_name = uhd" in ue_txt and "netns =" not in ue_txt

    lab = CoreLab(ROOT / "lab/topology.yaml", "pq-native", tmp_path / "out", work=tmp_path / "work")
    lab.render_only = True
    lab.ran_backend = "srsran"
    lab.rf_driver = "uhd"
    res = lab.run_all()
    assert res["pass"] is True and res["rf_driver"] == "uhd"
    rendered_ue = (tmp_path / "out/pq-native/cfg/srsue.conf").read_text()
    assert "device_name = uhd" in rendered_ue and "netns =" not in rendered_ue
    rendered_gnb = yaml.safe_load((tmp_path / "out/pq-native/cfg/srsran_gnb.yml").read_text())
    assert rendered_gnb["ru_sdr"]["device_driver"] == "uhd"
    assert rendered_gnb["log"]["filename"].endswith("logs/srsran_gnb.log")


def test_make_pki_topology_sans_preserves_loopback_and_distributed_ips():
    from pki.make_pki import build_sans_from_topology

    dist = configs.load_topology(ROOT / "lab/topology_distributed.yaml")
    domain, nfs, peers = build_sans_from_topology(dist)
    assert domain == dist["domain"]
    assert "127.0.0.10" in nfs["nrf"] and "127.0.0.1" in nfs["nrf"] and "10.20.0.10" in nfs["nrf"]
    assert "10.21.0.5" in nfs["amf"]
    assert "10.30.0.1" in peers["core"] and "10.30.0.2" in peers["core"]

