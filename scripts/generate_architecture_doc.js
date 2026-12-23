const fs = require("fs");
const { ImageRun,
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, AlignmentType, LevelFormat,
  HeadingLevel, BorderStyle, WidthType, ShadingType, Footer, PageNumber, ExternalHyperlink,
} = require("docx");

const NAVY = "1F3A5F", TEAL = "1C7C7D", GREY = "F2F4F7", AMBER = "FFF4E0", GREEN = "E8F5EC";
const W = 9638; // A4 content width at 0.75in margins (11906 - 2*1134)
const border = { style: BorderStyle.SINGLE, size: 4, color: "C9CED6" };
const borders = { top: border, bottom: border, left: border, right: border };

const P = (text, o = {}) => new Paragraph({ spacing: { after: 120 }, ...o.p, children: runs(text, o) });
function runs(text, o = {}) {
  // **bold** inline markup
  return String(text).split(/(\*\*[^*]+\*\*)/).filter(Boolean).map(s =>
    s.startsWith("**") ? new TextRun({ text: s.slice(2, -2), bold: true, size: o.size, color: o.color })
                       : new TextRun({ text: s, size: o.size, color: o.color, italics: o.italics }));
}
const H1 = t => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const H2 = t => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const B = (t, lvl = 0) => new Paragraph({ numbering: { reference: "bul", level: lvl }, spacing: { after: 60 }, children: runs(t) });
const N = t => new Paragraph({ numbering: { reference: "num", level: 0 }, spacing: { after: 60 }, children: runs(t) });

function table(widths, rows, opts = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: rows.map((r, i) => new TableRow({
      tableHeader: i === 0,
      children: r.map((c, j) => new TableCell({
        borders, width: { size: widths[j], type: WidthType.DXA },
        margins: { top: 60, bottom: 60, left: 100, right: 100 },
        shading: i === 0 ? { fill: NAVY, type: ShadingType.CLEAR, color: "auto" }
               : (opts.highlightRow === i ? { fill: GREEN, type: ShadingType.CLEAR, color: "auto" }
               : (i % 2 === 0 ? { fill: GREY, type: ShadingType.CLEAR, color: "auto" } : undefined)),
        children: String(c).split("\n").map(line => new Paragraph({
          children: i === 0 ? [new TextRun({ text: line, bold: true, color: "FFFFFF", size: 18 })] : runs(line, { size: 18 }),
        })),
      })),
    })),
  });
}
function callout(text, fill = AMBER) {
  return new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: [W],
    rows: [new TableRow({ cantSplit: true, children: [new TableCell({
      borders: { top: border, bottom: border, right: border, left: { style: BorderStyle.SINGLE, size: 24, color: TEAL } },
      width: { size: W, type: WidthType.DXA }, shading: { fill, type: ShadingType.CLEAR, color: "auto" },
      margins: { top: 120, bottom: 120, left: 180, right: 180 },
      children: (Array.isArray(text) ? text : [text]).map(t => new Paragraph({ spacing: { after: 60 }, children: runs(t, { size: 20 }) })),
    })] })],
  });
}
const gap = () => new Paragraph({ spacing: { after: 60 }, children: [] });
const link = (label, url) => new Paragraph({ numbering: { reference: "src", level: 0 }, spacing: { after: 40 },
  children: [new TextRun({ text: label + " — ", size: 18 }), new ExternalHyperlink({ link: url, children: [new TextRun({ text: url, style: "Hyperlink", size: 18 })] })] });

const IMG = fs.readFileSync(process.argv[3]);
const code = (lines) => lines.map(t => new Paragraph({ spacing: { after: 0 }, shading: { fill: GREY, type: ShadingType.CLEAR, color: "auto" },
  children: [new TextRun({ text: t, font: "Courier New", size: 16 })] }));

const N2 = t => new Paragraph({ numbering: { reference: "num2", level: 0 }, spacing: { after: 60 }, children: runs(t) });
const children = [
  new Paragraph({ spacing: { after: 60 }, children: [new TextRun({ text: "RAKSHA-NET", bold: true, size: 52, color: NAVY, font: "Arial" })] }),
  new Paragraph({ spacing: { after: 60 }, children: [new TextRun({ text: "Technical Architecture for a Quantum-Safe, Self-Verifying 5G SA Network, and Integration Plan for the IIITDM Jabalpur 5G Testbed", size: 26, color: TEAL })] }),
  new Paragraph({ border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: TEAL, space: 4 } }, spacing: { after: 200 },
    children: [new TextRun({ text: "G. Rahul Reddy, Dept. of ECE, PDPM IIITDM Jabalpur  |  Architecture v1.2, 23 December 2026  |  Status: TRL 4 (5G SA 17/17 scenarios + V6 AICOP 63/63 tests passed), requesting real-RAN testbed for TRL 5", size: 18, color: "555555" })] }),

  callout([
    "**Purpose.** This document specifies the RAKSHA-NET architecture inside a 5G standalone network, states exactly what has been built and verified in software, and describes what the IIITDM 5G testbed would let us prove that a software lab cannot: real radio, real UEs, real RAN timing, real E2 telemetry.",
    "**Position in 5G SA.** RAKSHA-NET is native. Its post-quantum protections live inside the network functions (patched Open5GS AMF, UDM, NRF config and SBI/HTTP2 library; patched UERANSIM UE and gNB; optional OCUDU/srsRAN backend), and its assurance function is itself a 5GC NF registered with the NRF. A boundary sidecar exists only for brownfield networks whose vendor NFs cannot be modified.",
    "**Honesty rule.** Every number here comes from results/RESULTS.md, results/e2e/pq-suci/summary.json, and post-audit V6 AICOP CSVs in results/. The 13 Dec AICOP audit findings (docs/AICOP_AUDIT.md) were resolved on 23 Dec 2026 (Section 7); remaining testbed unknowns are stated explicitly.",
  ], GREEN),
  gap(),

  H1("1. Executive summary"),
  P("RAKSHA-NET is a quantum-safe migration and assurance platform for 5G and non-terrestrial networks. In a single-host 5G SA lab (Open5GS 2.8.0, UERANSIM, strongSwan 6.2, plus distributed WAN and srsRAN/external-RAN backends) the following are working and repeatable across 17/17 scenarios (34/34 runs):"),
  B("Hybrid post-quantum protection on every core interface: SBI (TLS 1.3 X25519MLKEM768 with mutual ML-DSA-65 certificates, TLSv1.3 minimum enforced via patch 0005), and N2, N3 and N4 (IKEv2 with x25519 + ML-KEM-768, ESP AES-256-GCM)."),
  B("A hybrid post-quantum SUCI scheme (RAKSHA-H1) in patched UERANSIM UE and Open5GS UDM/AMF, interoperating across three implementations (C UE, Python, C UDM)."),
  B("Native ML-DSA-65, certificate-bound (RFC 8705) SBI access-token verification inside patched Open5GS UDM (patch 0006, 14/14 cases) backed by Nnrf_AccessToken issuance."),
  B("Post-quantum inter-PLMN N32-c (X25519MLKEM768 mTLS) and N32-f PRINS (AES-256-GCM + ML-DSA-65) roaming verification (8/8 cases)."),
  B("Fail-closed IPsec verified with kernel XfrmOutPolBlock counters and positive controls."),
  B("A native Crypto-Assurance Function (CAF) that the NRF notifies about every NF and that actively probes each one."),
  B("A signed CycloneDX 1.6 CBOM generated from the live core."),
  P("All of it builds from upstream sources plus ten targeted patches (6 Open5GS + 4 UERANSIM), verified on 23 Dec 2026 across 17/17 scenarios (34/34 runs)."),
  P("**What a software lab cannot show:**"),
  B("the airtime and RRC cost of a 1.1 KB post-quantum SUCI on a real radio;"),
  B("how a real gNB (srsRAN or OAI) behaves under fail-closed IPsec;"),
  B("line-rate IPsec on N3;"),
  B("whether AICOP-v2 trust gating (85.3–86.0% F1 in post-audit synthetic benchmarks) holds on real E2SM-KPM radio telemetry."),
  P("Those four questions are the purpose of the testbed request."),

  H1("2. Architecture overview"),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 }, children: [new ImageRun({ data: IMG, type: "png", transformation: { width: 640, height: 402 } })] }),
  P("Figure 1. RAKSHA-NET in a 5G SA system. Green = implemented and tested in the software lab; amber = post-audit V6 in simulation / E2SM-KPM integration in P3; red = IPsec-protected transport.", { size: 16, color: "666666" }),
  table([2300, 4300, 3038], [
    ["Plane", "RAKSHA-NET components", "Standards touch points"],
    ["UE / RAN", "PQ SUCI in the UE (RAKSHA-H1); gNB robust to fail-closed policy; AICOP xApp (post-audit V6 ready in sim, live E2SM-KPM on near-RT RIC in P3)", "TS 33.501 Annex C, TS 38.4xx, O-RAN E2 / E2SM-KPM"],
    ["Transport", "IKEv2 + ML-KEM-768 on N2 / N3 / N4; fail-closed block policies", "TS 33.210 (NDS/IP), RFC 9370, TEC 910028 (N3)"],
    ["Core (SBA)", "PQ SBI TLS; PQ PKI; UDM PQ SUCI de-concealment; native PQ OAuth2 + N32 SEPP PRINS; RAKSHA CAF as an NF", "TS 33.501 §13, TS 29.510, TS 29.573, TS 33.310, TEC 910028"],
    ["Management", "Discover (CBOM), Migrate (policy, rollback), evidence store; AICOP rApp (planned)", "CERT-In CBOM v2.0 §8, DST roadmap M1–M3, O-RAN A1 / O1 / R1"],
  ]),
  gap(),

  H1("3. Design principles"),
  N("**Native first, sidecar only for brownfield.** Protections go inside NFs and as NFs. The boundary entity is a migration tool for vendor NFs nobody can patch."),
  N("**Verify, do not assume.** Every claim of protection is checked on the wire (pcaps parsed independently of the endpoints) or by active probing. Configuration is not evidence."),
  N("**Fail closed, recover deliberately.** Losing an SA or a policy must drop traffic, never leak it. Recovery is make-before-break, and rollback to classical needs a signed, time-limited operator token."),
  N("**Crypto-agility as policy.** Groups, proposals and allowed NF types are configuration, not code (patches 0001 and 0003)."),
  N("**Hybrid during transition.** X25519 + ML-KEM-768 everywhere. Security holds if either component holds."),
  N("**Evidence-grade outputs.** Hash-chained audit logs, a signed CBOM, and generated result tables that a third party can regenerate."),

  H1("4. Core-network components (implemented)"),
  H2("4.1 Post-quantum SBI and N32 roaming"),
  table([2600, 7038], [
    ["Element", "Design and status"],
    ["Key exchange", "TLS 1.3 X25519MLKEM768 (OpenSSL 3.5), set per NF in YAML (patch 0001: default.tls.server/client.groups; patch 0005: min_version TLSv1.3). Every SBI flow is hybrid (72 in the latest pq-suci run); 0 cleartext HTTP/2."],
    ["Authentication", "Mutual TLS with ML-DSA-65 NF certificates under an ML-DSA-87 root, with a CRL. 3GPP-style FQDNs (<nf>.5gc.mnc001.mcc001.3gppnetwork.org)."],
    ["Client side", "Open5GS NF clients use libcurl. The patched build links an OpenSSL-backed libcurl (distributions ship libcurl-GnuTLS, which has no ML-KEM)."],
    ["Access tokens", "Nnrf_AccessToken (TS 29.510) JWS signed with ML-DSA-65 by the NRF key, bound to the client certificate (RFC 8705), per-NF scope policy. Enforced natively inside patched Open5GS UDM (patch 0006, 14/14 cases, direct_unauthenticated=401, 6.83 ms median, 4,846 B ML-DSA-65 JWS vs 420 B ES256). **Remaining gap:** only UDM sets oauth2.require by default, and consumer NFs read provisioned token files (auto-refreshed in lab runs) rather than natively calling /oauth2/token."],
    ["Inter-PLMN N32 SEPP", "N32-c TLS 1.3 X25519MLKEM768 mTLS capability negotiation + N32-f PRINS (AES-256-GCM + ML-DSA-65 JSON patches, 8/8 cases, 4.056 ms median, 9,651 B ML-DSA-65 envelope vs 394 B ES256)."],
  ]),
  gap(),
  H2("4.2 Post-quantum SUCI (RAKSHA-H1)"),
  P("This is an HPLMN-proprietary protection scheme (0xC, TS 33.501 Annex C.1), built like Profile A with the ECIES KEM replaced by hybrid X25519 + ML-KEM-768. KDF input: Z1 ‖ Z2. SharedInfo: \"RAKSHA-H1\" ‖ E ‖ C ‖ pk_x. AES-128-CTR, HMAC-SHA256 truncated to 8 bytes, strict 9–10 digit MSIN validation (hardened by patch 0004). The scheme output is 1133 B."),
  P("It is implemented in patched UERANSIM (UE patches 0001/0003/0004), in the Open5GS UDM and AMF (patches 0002/0004) and in a Python reference. UE→UDM registration passes, and C↔Python interoperates in both directions. Commercial phones compute SUCI on the USIM or ME, and stock srsUE does not yet implement RAKSHA-H1; both use Profile A/B on day one (verified in pq-suci-a), while RAKSHA-H1 on srsUE is planned for Phase P1."),
  H2("4.3 RAKSHA Crypto-Assurance Function (native NF)"),
  table([2600, 7038], [
    ["Aspect", "Design"],
    ["Role", "A 5GC NF that continuously verifies the cryptographic state of every other NF and publishes it to operations and to Discover / Migrate."],
    ["NRF interaction", "NFRegister, NFUpdate heartbeats and NFStatusSubscribe for 8 NF types (TS 29.510), all over PQ mTLS. The NRF notifies the CAF as each NF registers, deregisters or changes profile."],
    ["Verification", "Active SBI probing of each NF: accepted key-exchange groups, TLS 1.2 acceptance, certificate chain. Verdicts: compliant, accepts-off-policy-groups, tls1.2, cleartext, unreachable. Every event goes to a hash-chained audit log."],
    ["NF type", "Open5GS accepts only 3GPP NF types and enum service names, so the CAF registers as an NWDAF (closest role: consumes NF state, produces analytics) without advertising NWDAF services. Its own API (nraksha-cas: crypto-state, events, NRF callback) is reached by FQDN."],
    ["Authorisation", "TS 29.510 allowedNfTypes is operator policy. Patch 0003 adds default.allowed_nf_types so the operator can authorise the CAF. As a plain AF, the NRF (correctly) hides the AMF / SMF / UDM / UDR / AUSF / NSSF from it."],
    ["Evidence", "pq-native and pq-suci: 8/8 NFs notified, assessed and compliant. Negative control pq-misconfig: the BSF also accepts X25519, and the CAF flags exactly the BSF."],
  ]),
  gap(),
  H2("4.4 Discover, Migrate and PKI"),
  B("**Discover:** live inventory turned into a signed CycloneDX 1.6 CBOM carrying CERT-In §8.3 elements, plus risk scoring mapped to DST milestones. PQ coverage rises from 7.1% in plain (with N32) to 100.0% in pq-suci; a known-unknowns list is included."),
  B("**Migrate:** make-before-break migration, downgrade rejection, operator-signed time-limited rollback. 20/20 runs on real TLS. Recovery after a fault: median 148.7 ms."),
  B("**PKI:** ML-DSA-87 root, ML-DSA-65 issuing CA, NF and host certificates (including --topology custom SAN derivation), CRL. An ECDSA mode exists for baselines."),

  H1("5. Transport security (implemented)"),
  table([1300, 2800, 2800, 2738], [
    ["Interface", "Protection", "Verified", "Open"],
    ["N2", "IKEv2 x25519 + ML-KEM-768, ML-DSA certs, ESP transport (SCTP/38412)", "Strict: only ESP and IKE on the wire", "Fail-closed not exercised on N2"],
    ["N3", "Same, on GTP-U (UDP 2152 both ports)", "ESP only. Fail-closed: 10/10 probes refused, block counter +10, 0 cleartext; UE recovers 5/5 after SA restore", "Line-rate throughput (tested only with a Python traffic generator)"],
    ["N4", "Same, on PFCP (UDP 8805)", "ESP only; ICMP covered (a PFCP-quoting ICMP leak was found and fixed)", "Fail-closed not exercised on N4"],
  ]),
  gap(),
  P("**Findings that shape the design:**"),
  B("Default strongSwan deployments fail open."),
  B("Block policies need selectors distinct from strongSwan's, because strongSwan installs them with UPDPOLICY."),
  B("Upstream UERANSIM's gNB aborted on EPERM, so an SA loss caused a RAN outage. Patch ueransim/0002 fixes this."),
  B("Over a WAN, the post-quantum cost comes from ML-DSA certificate size, not ML-KEM. Registration at 25 ms one-way: ECDSA 866 ms (835–896) vs ML-DSA 1,130 ms (1,115–1,146) vs ML-DSA + ML-KEM 1,144 ms (1,143–1,145)."),
  B("Hybrid IKEv2 adds one RTT. GEO setup goes from 1,151 to 1,714 ms."),

  H1("6. Brownfield mode (boundary entity)"),
  P("Operators cannot modify vendor NFs. For them, RAKSHA-NET terminates hybrid PQ TLS at a boundary entity next to the NF (the SBI sidecar) and gives the same verification and evidence. This was demonstrated on unmodified Open5GS packages: 4 NFs registered with the NRF over hybrid mTLS via the sidecar. Verma (arXiv 2611.27735) uses the same pattern on AMF-NRF. In this architecture it is a migration path, not the end state."),

  H1("7. AI component (AICOP): post-audit redesign and V6 status"),
  callout(["**Post-audit resolution (23 Dec 2026, WP-AICOP-RAKSHA-2026-V6).** Every finding from the 13 Dec audit (docs/AICOP_AUDIT.md) has now been rebuilt and re-verified in software (docs/WHITEPAPER_AICOP_RAKSHA.md; 63/63 run_all_tests.py tests passing):",
           "• **Packet-stream PDR & honest timing:** Replaced parameter-difference PDR and hard-coded 168/188 ms FIB delays with packet delivery over active paths.",
           "• **NullDetector & authentic RFC 5880 BFD/TWAMP:** Aligns onset across arms; NullDetector shows severe-loss 185 ms switching comes from RouteEngine QoS weights, while CUSUM cuts medium-jam switch delay to 320 ms (vs 1,972–3,455 ms for RFC 5880 BFD). In 100-seed 20 ms ticks: CUSUM detects in 75.6 ms vs 463.8 ms (BFD 3x50 ms) and 1,719.0 ms (BFD 3x300 ms NTN) at 96.63% packet PDR.",
           "• **Fixed EARTH energy conflict veto:** Micro capacity cells sleep off-peak (838 cell-epochs/trial), saving 27.15 ± 1.41% capacity-tier power with 0 coverage holes and holding peak P=2 SLA violations at 10.77% (8.0% vs Fixed-Hysteresis Guard 23.0–36.25% at P=4,6).",
           "• **Matched-FAR detection ablation:** On diurnal traffic, warmup attacks, slow ramps (20–30 epochs) and collusion at 0.50% val FAR, Temporal/Peer Drift Filter (No GNN) achieves 86.0 ± 2.5% F1 (69.8% Ramp) vs 85.3 ± 2.3% F1 for GNN + Drift (1.9 ep delay; 0.169–0.409 ms NumPy compute vs 10 ms–1 s Near-RT RIC budget excluding E2 transport)."], GREEN),
  gap(),
  table([2600, 7038], [
    ["Verified in V6 simulation", "Target for IIITDM testbed (Phase P3)"],
    ["Tier-aware slow-anchor + CUSUM drift filtering + healthy-neighbor imputation (85.3–86.0% F1, 0.62–0.68% FAR) and EARTH Macro/Micro utility arbitration", "Deploy as a near-RT RIC xApp on E2SM-KPM telemetry (PRB utilisation, DL/UL throughput, CQI/SINR distribution, RRC connected UEs)"],
    ["Real liboqs ML-KEM-768 rekey + RFC 5880 BFD / TWAMP / NullDetector comparisons over ZeroMQ and Open5GS feeder routes", "Inject persistent, ramped and colluding FDI via an E2 proxy without synthetic KPM assumptions"],
  ]),
  gap(),
  P("Scientific question for the testbed: on real E2SM-KPM radio telemetry (replacing the V6 synthetic generators), does adding graph context (GNN) improve detection or delay over sequential peer drift alone, at an operationally acceptable false-alarm rate?"),

  H1("8. Integration plan for the IIITDM 5G testbed"),
  table([1500, 3700, 2300, 2138], [
    ["Phase", "Work", "Testbed resources", "Exit criterion"],
    ["P0 (week 1)", "Install the RAKSHA core (patched Open5GS, strongSwan, PKI, CAF, Discover) on lab servers; run the existing lab profiles", "1 server (8 cores, 16 GB, Ubuntu 22.04), lab LAN", "RESULTS.md reproduced on lab hardware"],
    ["P1 (weeks 2–3)", "Real gNB: srsRAN Project (or OAI) on USRP; COTS UE with programmable SIMs (Profile A/B SUCI); srsUE for PQ SUCI", "USRP B210/X310, RF cabling or shielded box, 2 COTS phones, sysmoISIM-type SIMs, GPS/PTP if needed", "UE registration and data through the real gNB with PQ SBI and N2/N3/N4 IPsec"],
    ["P2 (weeks 3–4)", "Measurements: PQ SUCI airtime and RRC segmentation; IPsec on N3 at line rate (iperf3); real-gNB behaviour on SA loss; certificate-size cost over the lab network", "Same, plus a traffic generator", "Tables M1–M4 (Section 9) with n ≥ 20"],
    ["P3 (weeks 5–8)", "O-RAN: deploy O-RAN SC near-RT RIC or FlexRIC; AICOP-v2 xApp on E2SM-KPM; attack injection via an E2 proxy", "RIC host, E2-capable gNB build", "Detection results at matched false-alarm rate against fair baselines"],
  ]),
  gap(),
  H2("8.1 What the testbed must provide (to be confirmed by the lab)"),
  table([3000, 6638], [
    ["Item", "Need"],
    ["Radio", "SDR model(s) and count; frequency band and licence status; shielded or conducted (cabled) setup to avoid any over-the-air emission outside licence"],
    ["UEs and SIMs", "COTS 5G SA phones; programmable SIMs with keys we can provision (test PLMN 001/01); option for srsUE on a second SDR"],
    ["Compute and network", "Core server(s); RIC host; VLANs or isolated lab network; time sync (GPS or PTP) if TDD requires it"],
    ["Software already installed", "srsRAN / OAI / Open5GS versions; any existing RIC; restrictions on installing patched builds"],
    ["Access", "Booked hours per week, supervision rules, data-handling policy, contact person and approval route"],
  ]),
  gap(),
  H2("8.2 Safety, spectrum and data"),
  B("Conducted RF or a shielded enclosure only, unless the lab's licence covers the band. Never use a live operator PLMN: test PLMN 001/01 only."),
  B("Only lab-provisioned test SIMs. No personal subscriber data. Logs and pcaps stay on lab storage. PKI and SIM keys are generated for the lab and destroyed at the end."),
  B("Patched software runs on an isolated lab network. Nothing connects to the campus network or the internet except package mirrors, through the lab's proxy."),

  H1("9. Evaluation plan on the testbed"),
  table([700, 3300, 3300, 2338], [
    ["ID", "Question", "Method", "Metric / pass criterion"],
    ["M1", "Real-radio cost of 1.1 KB PQ SUCI", "srsUE (RAKSHA-H1) vs Profile A on the same gNB, n ≥ 20, 2 SNR levels", "Registration latency, RRC segments, uplink bytes"],
    ["M2", "N3 IPsec with ML-KEM at line rate", "iperf3 UE → DN through the UPF; ESP vs no ESP", "Throughput, CPU per Gbit/s, rekey impact"],
    ["M3", "Real gNB under fail-closed policy", "Tear down the N3 SA during traffic on srsRAN / OAI", "No cleartext; gNB stays up; recovery time after SA restore"],
    ["M4", "Certificate-size cost of ML-DSA SBI", "ECDSA vs ML-DSA-65 vs ML-DSA-44 leaves; pcaps of handshake round trips", "Registration latency vs RTT; round trips per handshake"],
    ["M5", "CAF detection on the real core", "Inject a misconfigured NF; revoke a certificate; downgrade attempt", "Time to detect; correct NF flagged; no false flags"],
    ["M6", "AICOP-v2 on real KPMs", "E2SM-KPM xApp; FDI via E2 proxy; fair baselines", "F1 and AUC at matched false-alarm rate; detection delay"],
  ]),
  gap(),

  H1("10. Current evidence (software lab)"),
  table([2300, 4000, 3338], [
    ["Result", "Value", "Source"],
    ["Lab E2E suite (23 Dec 2026)", "17/17 scenarios (34/34 runs) pass (8 single-site profiles + 3 WAN delays, 2 interleaved repeats each)", "results/RESULTS.md"],
    ["UE registration, single host (Group A median, n=2)", "plain 46 ms; classical-ecdsa 182; classical 311; pq 234; pq-native 246; pq-suci 430; pq-suci-a 394; pq-misconfig 568 (PDU: 241–800 ms)", "results/RESULTS.md"],
    ["Distributed core, 25 ms one-way", "ECDSA 866 ms (835–896); ML-DSA 1,130 ms (1,115–1,146); ML-DSA + ML-KEM 1,144 ms (1,143–1,145) (n = 2)", "results/RESULTS.md, results/distributed/"],
    ["Wire & PQ SUCI interop", "72/72 SBI flows X25519MLKEM768 (0 cleartext); N2 33 / N3 70 / N4 20 ESP-only; UE→Python recovers MSIN; Python→UDM returns HTTP 200", "results/e2e/pq-suci/summary.json"],
    ["Native OAuth2 & N32 SEPP", "UDM native ML-DSA-65 OAuth2: 14/14 cases (6.83 ms median, unauth=401); N32-c/N32-f PRINS: 8/8 cases (4.056 ms median)", "results/e2e/pq-suci/summary.json"],
    ["CAF & Discover", "8/8 NFs assessed & compliant (pq-native, pq-suci); negative control pq-misconfig flags BSF only; Discover PQ coverage 100.0% (pq-suci)", "results/e2e/pq-native, pq-misconfig, pq-suci"],
    ["Automated test suites (Ubuntu 24.04)", "pytest: 103 passed (10 skipped requiring OpenSSL 3.5 in system pytest); run_all_tests.py V6 AICOP suite: 63 passed, 0 failed", "tests/, run_all_tests.py"],
  ]),
  gap(),

  H1("11. Risks and mitigations"),
  table([3200, 6438], [
    ["Risk", "Mitigation"],
    ["Real gNB build is incompatible with the patched core", "Patches are confined to SBI, AMF/UDM SUCI, allowedNfTypes and UDM OAuth2. N2/N3/N4 3GPP protocols (NGAP, GTP-U, PFCP) are untouched because PQ protection operates underneath via strongSwan IPsec/IKEv2; stock Open5GS packages are a fallback for P1"],
    ["PQ SUCI not supported by COTS phones", "Expected. Use srsUE for PQ SUCI and COTS phones with Profile A/B for the rest"],
    ["AICOP-v2 shows no advantage", "Publish the negative result with fair baselines; the PQ core work does not depend on AICOP"],
    ["Testbed time is limited", "P0 runs on any server; scripts are one-command; every phase has an exit criterion"],
    ["Overclaiming", "Generated result tables, independent review, explicit retractions (Section 7)"],
  ]),
  gap(),

  H1("12. Open architecture decisions (for paper review)"),
  P("These are the points to settle from the literature before freezing the design:"),
  N2("**CAF identity:** a dedicated NF type vs the NWDAF role vs the OAM plane (TS 23.288, TS 28.5xx). Which survives standardisation?"),
  N2("**Assurance placement:** the SCP path (inline, sees all SBI) or the NRF-notified prober (out of band, used here)?"),
  N2("**PQ SUCI:** follow the TR 33.703 candidate profiles once they mature, or keep the HPLMN-proprietary RAKSHA-H1 for research?"),
  N2("**Certificates:** ML-DSA-44 vs -65 for NF leaves; composite certificates; RFC 8879 compression, given the WAN result."),
  N2("**AI on the RIC:** which E2SM-KPM measurements (TS 28.552) carry enough signal for falsified-report detection; xApp vs rApp split."),
  N2("**Fail-closed vs availability:** what is the operator policy when an SA is lost on N3? Drop (current), or queue with bounded time?"),

  H1("13. Reproduce (on Ubuntu 22.04 / 24.04 host, no root required)"),
  ...code(["bash scripts/setup_lab_env.sh                 # toolchain + patched Open5GS + UERANSIM",
           "unshare -rnm --propagation private ~/py315/python/bin/python3 -m lab.core --profiles plain,classical-ecdsa,classical,pq,pq-native,pq-suci,pq-suci-a,pq-misconfig --repeats 2 --n32",
           "python3 scripts/summarize_results.py           # regenerate results/RESULTS.md"]),
  gap(),
  P("Patches: open5gs/patches/0001 (TLS groups), 0002 (PQ SUCI RAKSHA-H1), 0003 (allowedNfTypes), 0004 (SUCI/policy hardening), 0005 (configurable TLSv1.3 min_version), 0006 (native ML-DSA-65 + RFC 8705 OAuth2 enforcement on UDM); ueransim/0001 (PQ SUCI UE), 0002 (UDP EPERM drop), 0003 (Profile A CSPRNG + disable IMEI fallback), 0004 (cleanse SUCI stack buffers). Upstream submission text: open5gs/patches/UPSTREAM_SUBMISSION.md (not yet submitted)."),

  H1("14. References"),
  link("3GPP TS 33.501 Security architecture for 5G (SUCI Annex C, SBA security)", "https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3169"),
  link("3GPP TR 33.703 Study on transitioning to PQC", "https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=4422"),
  link("3GPP TS 29.510 NRF services", "https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=3345"),
  link("TEC 910028:2025 Quantum Secure 5G Core (docs/sources/)", "https://www.tec.gov.in/quantum-technology-qt"),
  link("DST Quantum-Safe Ecosystem in India (docs/sources/)", "https://www.tec.gov.in/pdf/TR/Quantum-Safe-Ecosystem-in-India_260514_174510_.pdf"),
  link("Verma, hybrid PQC on Open5GS AMF-NRF", "https://arxiv.org/abs/2611.27735"),
  link("Gupta et al., O-RAN crypto policy rApp/xApp", "https://arxiv.org/abs/2602.11820"),
  link("OpenSSL 3.5 (ML-KEM, ML-DSA, hybrid groups)", "https://openssl-library.org/news/openssl-3.5-notes/"),
  link("strongSwan 6 (RFC 9370 additional key exchanges)", "https://strongswan.org/blog/2024/12/03/strongswan-6.0.0-released.html"),
  link("Open5GS", "https://github.com/open5gs/open5gs"),
  link("UERANSIM", "https://github.com/aligungr/UERANSIM"),
];

const doc = new Document({
  creator: "G. Rahul Reddy", title: "RAKSHA-NET Technical Architecture (IIITDM 5G testbed)",
  styles: {
    default: { document: { run: { font: "Arial", size: 20 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: "Arial", size: 28, bold: true, color: NAVY }, paragraph: { spacing: { before: 280, after: 120 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: "Arial", size: 22, bold: true, color: TEAL }, paragraph: { spacing: { before: 200, after: 100 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [
    { reference: "bul", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
    { reference: "num", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 300 } } } }] },
    { reference: "num2", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 300 } } } }] },
    { reference: "src", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "[%1]", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 400 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [
      new TextRun({ text: "RAKSHA-NET technical architecture v1.0  |  page ", size: 16, color: "888888" }),
      new TextRun({ children: [PageNumber.CURRENT], size: 16, color: "888888" })] })] }) },
    children,
  }],
});
Packer.toBuffer(doc).then(b => { fs.writeFileSync(process.argv[2], b); console.log("ok"); });
