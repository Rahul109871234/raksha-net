"""RAKSHA-H1 hybrid PQ SUCI reference implementation (migration/pq_suci.py). Needs liboqs."""
import pytest

oqs = pytest.importorskip("oqs")
from migration import pq_suci as s  # noqa: E402


@pytest.fixture(scope="module")
def hn():
    return s.hn_keygen()


def test_round_trip_and_size(hn):
    out = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    assert len(out) == 32 + 1088 + 5 + 8 == 1133          # 10-digit MSIN -> 5 BCD bytes
    assert s.deconceal(out, hn["x_sk"], hn["kem_dk"]) == "0000000001"


def test_each_part_is_authenticated(hn):
    out = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    for pos in (0, 31, 32, 600, 1119, 1120, 1124, len(out) - 1):  # E, C, CT and MAC regions
        bad = bytearray(out); bad[pos] ^= 1
        with pytest.raises(ValueError):
            s.deconceal(bytes(bad), hn["x_sk"], hn["kem_dk"])


def test_fresh_randomness_each_registration(hn):
    a = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    b = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    assert a[:32] != b[:32] and a[32:1120] != b[32:1120]   # unlinkable SUCIs for the same SUPI


def test_wrong_home_network_key_rejected(hn):
    other = s.hn_keygen()
    out = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    with pytest.raises(ValueError):
        s.deconceal(out, other["x_sk"], other["kem_dk"])


def test_hybrid_needs_both_secrets(hn):
    """Keeping the right X25519 key but the wrong ML-KEM key (and vice versa) must fail: both secrets feed the KDF."""
    other = s.hn_keygen()
    out = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    for x_sk, dk in ((hn["x_sk"], other["kem_dk"]), (other["x_sk"], hn["kem_dk"])):
        with pytest.raises(ValueError):
            s.deconceal(out, x_sk, dk)


def test_bcd_matches_3gpp_nibble_order():
    assert s.bcd("0000000001").hex() == "0000000010"
    assert s.unbcd(s.bcd("123456789")) == "123456789"


def test_suci_string_format():
    assert s.suci_string("001", "01", "0000", 3, b"\x01\x02").startswith("suci-0-001-01-0000-12-3-0102")


def test_valid_mac_but_non_digit_msin_rejected(hn, monkeypatch):
    """Anyone can encrypt to the HN public key, so a valid MAC proves nothing about the content: the decrypted
    MSIN must be strictly BCD digits (nibbles A-E would otherwise reach UDR URIs as ':;<=>')."""
    monkeypatch.setattr(s, "bcd", lambda msin: bytes([0x10, 0x32, 0x54, 0x76, 0xAB]))   # 0xA/0xB nibbles
    out = s.conceal("0000000001", hn["x_pk"], hn["kem_ek"])
    with pytest.raises(ValueError, match="BCD"):
        s.deconceal(out, hn["x_sk"], hn["kem_dk"])


@pytest.mark.parametrize("bad", ["000000001٣", "12345", "00000000012", "abcdefghij", ""])
def test_conceal_rejects_bad_msin(hn, bad):
    with pytest.raises(ValueError):
        s.conceal(bad, hn["x_pk"], hn["kem_ek"])
