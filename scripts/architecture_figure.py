import pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

NAVY, TEAL, GREY, AMB, GRN, RED = "#1F3A5F", "#1C7C7D", "#EEF1F5", "#FFF1D6", "#E3F2E7", "#B03A2E"
fig, ax = plt.subplots(figsize=(14.4, 8.8))
ax.set_xlim(0, 140)
ax.set_ylim(-2.5, 88)
ax.axis("off")


def box(x, y, w, h, t, fc=GREY, ec=NAVY, fs=8.3, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.35,rounding_size=1.1", fc=fc, ec=ec, lw=1.2, zorder=3))
    ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=fs, color="#111",
            weight="bold" if bold else "normal", wrap=True, zorder=4)


def band(y, h, label, fc, right_note=""):
    ax.add_patch(FancyBboxPatch((1, y), 138, h, boxstyle="round,pad=0.2,rounding_size=1.4", fc=fc, ec="#9AA5B1", lw=0.8, alpha=0.55, zorder=1))
    ax.text(2.5, y + h - 2.1, label, fontsize=9.4, weight="bold", color=NAVY, zorder=2)
    if right_note:
        ax.text(137.5, y + h - 2.1, right_note, fontsize=8.3, color="#4A5568", ha="right", weight="bold", zorder=2)


def arrow(x1, y1, x2, y2, t="", c=TEAL, ls="-", tx=None, ty=None, ha="center"):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="<->", color=c, lw=1.4, ls=ls, shrinkA=0, shrinkB=0), zorder=2)
    if t:
        lx = tx if tx is not None else (x1 + x2) / 2
        ly = ty if ty is not None else (y1 + y2) / 2
        ax.text(lx, ly, t, fontsize=7.2, color=c, weight="bold", ha=ha, va="center",
                bbox=dict(boxstyle="round,pad=0.20", fc="#FFFFFF", ec="none", alpha=0.92), zorder=5)


# Band 1: Management / Assurance Plane
band(66.5, 19.5, "MANAGEMENT / ASSURANCE PLANE (non-real-time)", "#E8EEF7")
box(3, 68.3, 24, 11.5, "Discover\nlive inventory → signed\nCycloneDX CBOM + risk", GRN)
box(30, 68.3, 25, 11.5, "Migrate controller\nmake-before-break, signed\ntime-limited rollback", GRN)
box(58, 68.3, 24, 11.5, "PQ PKI\nML-DSA-87 root / ML-DSA-65\nNF + host + IPsec certs, CRL", GRN)
box(85, 68.3, 24, 11.5, "AICOP rApp (planned)\nnon-RT RIC policy / trust\nA1 / O1 / R1", AMB)
box(112, 68.3, 25, 11.5, "Evidence store\nhash-chained audit,\npcaps, RESULTS.md", GRN)

# Band 2: 5G Core (SBA)
band(32.5, 29.0, "5G CORE (SBA)  –  SBI: TLS 1.3 X25519MLKEM768 + mutual ML-DSA-65, native ML-DSA-65 OAuth2 (Open5GS 0001-0006)", "#EAF4F4")
for i, nf in enumerate(["NRF", "AMF", "SMF", "AUSF", "UDM\n+RAKSHA-H1\n+OAuth2 req", "UDR", "PCF", "NSSF", "BSF"]):
    box(3 + i * 11.5, 46.8, 10.2, 9.2, nf, "#FFFFFF", fs=7.3)

box(3, 34.3, 17, 7.6, "Brownfield sidecar\n(optional boundary\nentity for vendor NFs)", AMB, fs=7.2)
box(28.5, 34.3, 23, 7.6, "UPF\n(N3 / N4, GTP-U, ogstun)", "#FFFFFF", fs=7.6)
box(54.5, 34.3, 26, 7.6, "PQ OAuth2 / Token Service\nNnrf_AccessToken, ML-DSA-65\n+ RFC 8705 (UDM native 0006)", GRN, fs=7.2)
box(83.5, 34.3, 21.5, 7.6, "N32 SEPP (roaming)\nN32-c ML-KEM mTLS\n+ N32-f PRINS ML-DSA-65", GRN, fs=7.2)
box(110, 34.3, 27, 21.7, "RAKSHA Crypto-Assurance\nFunction (CAF)\n\nnative NF (NWDAF role),\nNRF-notified, probes every NF,\nnraksha-cas API, audit chain", GRN, fs=7.6, bold=True)

# Band 3: RAN + UE
band(1.5, 24.5, "RAN + UE  (Air & Edge)", "#FBF3E4", right_note="IIITDM testbed: USRP, srsRAN/OAI, UERANSIM")
box(3, 6.8, 23, 11.5, "UE / USIM\nProfile A/B (COTS / srsUE)\nRAKSHA-H1 (UERANSIM 0001-04)", "#FFFFFF", fs=7.3)
box(32, 6.8, 27, 11.5, "gNB (CU/DU)\nsurvives fail-closed EPERM\n(UERANSIM 0002 / srsRAN ZMQ/UHD)", "#FFFFFF", fs=7.3)
box(65, 6.8, 25, 11.5, "Near-RT RIC\nO-RAN SC / FlexRIC\nE2SM-KPM", AMB, fs=7.5)
box(104.5, 6.8, 32.5, 11.5, "AICOP xApp (post-audit V6 / P3)\ndrift + GNN + EARTH in sim (63/63),\nE2SM-KPM live radio test in P3", AMB, fs=7.3)

# Connections in clean gutters and corridors
arrow(26, 12.55, 32, 12.55, "Uu", tx=29, ty=14.5)
arrow(59, 12.55, 65, 12.55, "E2", tx=62, ty=14.5)
arrow(90, 12.55, 104.5, 12.55, "E2 control", tx=97.25, ty=14.5)

arrow(35, 18.3, 19.6, 46.8, "N2  IKEv2+ML-KEM-768 / ESP", c=RED, tx=20.0, ty=29.2)
arrow(45.5, 18.3, 45.5, 34.3, "N3  IKEv2+ML-KEM / fail-closed", c=RED, tx=54.5, ty=29.2)
arrow(31.1, 46.8, 36.5, 41.9, "N4  IKEv2+ML-KEM", c=RED, tx=42.2, ty=44.3)

arrow(123.5, 56.0, 123.5, 68.3, "CBOM / events", c=NAVY, ls="--", tx=123.5, ty=64.0)
arrow(107.2, 68.3, 107.2, 18.3, "A1 / O1", c=NAVY, ls="--", tx=107.2, ty=29.2)

ax.text(1, -1.6, "Green = implemented and verified in RAKSHA-NET software lab (17/17 scenarios, Dec 2026)   |   Amber = planned / under re-evaluation   |   Red = IPsec-protected transport",
        fontsize=8.0, color="#333333")

out_path = pathlib.Path(__file__).resolve().parents[1] / "docs" / "architecture_5gsa.png"
plt.tight_layout()
plt.savefig(out_path, dpi=180, bbox_inches="tight")
print("wrote", out_path)
