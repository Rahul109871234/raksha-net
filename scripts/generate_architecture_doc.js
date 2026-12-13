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
    children: [new TextRun({ text: "G. Rahul Reddy, Dept. of ECE, PDPM IIITDM Jabalpur  |  Architecture v1.0, 13 December 2026  |  Status: TRL 4 (software lab), requesting a real-RAN testbed for TRL 5", size: 18, color: "555555" })] }),

  callout([
    "**Purpose.** This document specifies the RAKSHA-NET architecture inside a 5G standalone network, states exactly what has been built and verified in software, and describes what the IIITDM 5G testbed would let us prove that a software lab cannot: real radio, real UEs, real RAN timing, real E2 telemetry.",
    "**Position in 5G SA.** RAKSHA-NET is native. Its post-quantum protections live inside the network functions (patched Open5GS AMF, UDM and SBI library; UERANSIM UE and gNB), and its assurance function is itself a 5GC NF registered with the NRF. A boundary sidecar exists only for brownfield networks whose vendor NFs cannot be modified.",
    "**Honesty rule.** Every number here comes from results/RESULTS.md, which is generated from the evidence JSON. Components are marked as implemented and tested, partly implemented, or planned. The AICOP AI component was independently audited, and several of its earlier claims are withdrawn (Section 7).",
  ], GREEN),
  gap(),

  H1("1. Executive summary"),
  P("RAKSHA-NET is a quantum-safe migration and assurance platform for 5G and non-terrestrial networks. In a single-host 5G SA lab (Open5GS 2.8.0, UERANSIM, strongSwan 6.2) the following are working and repeatable:"),
  B("Hybrid post-quantum protection on every core interface: SBI (TLS 1.3 X25519MLKEM768 with mutual ML-DSA-65 certificates), and N2, N3 and N4 (IKEv2 with x25519 + ML-KEM-768, ESP AES-256-GCM)."),
  B("A hybrid post-quantum SUCI scheme (RAKSHA-H1) in the UE and the UDM, interoperating across three implementations."),
  B("ML-DSA-signed, certificate-bound SBI access tokens."),
  B("Fail-closed IPsec that has been verified with kernel counters and positive controls."),
  B("A native Crypto-Assurance Function (CAF) that the NRF notifies about every NF and that verifies each one."),
  B("A signed CycloneDX CBOM generated from the live core."),
  P("All of it builds from upstream sources plus four small patches, and a clean-room rebuild passes every check."),
  P("**What a software lab cannot show:**"),
  B("the airtime and RRC cost of a 1.1 KB post-quantum SUCI on a real radio;"),
  B("how a real gNB (srsRAN or OAI) behaves under fail-closed IPsec;"),
  B("line-rate IPsec on N3;"),
  B("whether AI-based trust and anomaly detection works on real E2SM-KPM telemetry, which is the open scientific question after the AICOP audit."),
  P("Those four questions are the purpose of the testbed request."),

  H1("2. Architecture overview"),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 }, children: [new ImageRun({ data: IMG, type: "png", transformation: { width: 640, height: 373 } })] }),
  P("Figure 1. RAKSHA-NET in a 5G SA system. Green = implemented and tested in the software lab; amber = planned or under re-evaluation; red = IPsec-protected transport.", { size: 16, color: "666666" }),
  table([2300, 4300, 3038], [
    ["Plane", "RAKSHA-NET components", "Standards touch points"],
    ["UE / RAN", "PQ SUCI in the UE (RAKSHA-H1); gNB robust to fail-closed policy; AICOP xApp (planned, on the near-RT RIC)", "TS 33.501 Annex C, TS 38.4xx, O-RAN E2 / E2SM-KPM"],
    ["Transport", "IKEv2 + ML-KEM-768 on N2 / N3 / N4; fail-closed block policies", "TS 33.210 (NDS/IP), RFC 9370, TEC 910028 (N3)"],
    ["Core (SBA)", "PQ SBI TLS; PQ PKI; UDM PQ SUCI de-concealment; PQ access tokens; RAKSHA CAF as an NF", "TS 33.501 §13, TS 29.510, TS 33.310, TEC 910028 (SBI)"],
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
  H2("4.1 Post-quantum SBI"),
  table([2600, 7038], [
    ["Element", "Design and status"],
    ["Key exchange", "TLS 1.3 X25519MLKEM768 (OpenSSL 3.5), set per NF in YAML (patch 0001: default.tls.server/client.groups). Every SBI flow is hybrid (47 in the last pq-suci run); 0 cleartext HTTP/2."],
    ["Authentication", "Mutual TLS with ML-DSA-65 NF certificates under an ML-DSA-87 root, with a CRL. 3GPP-style FQDNs (<nf>.5gc.mnc001.mcc001.3gppnetwork.org)."],
    ["Client side", "Open5GS NF clients use libcurl. The patched build links an OpenSSL-backed libcurl (distributions ship libcurl-GnuTLS, which has no ML-KEM)."],
    ["Access tokens", "Nnrf_AccessToken (TS 29.510) JWS signed with ML-DSA-65 by the NRF key, bound to the client certificate (RFC 8705), per-NF scope policy, enforced at a gate. 14/14 test cases. **Gap:** Open5GS NFs neither request nor check tokens."],
  ]),
  gap(),
  H2("4.2 Post-quantum SUCI (RAKSHA-H1)"),
  P("This is an HPLMN-proprietary protection scheme (0xC, TS 33.501 Annex C.1), built like Profile A with the ECIES KEM replaced by hybrid X25519 + ML-KEM-768. KDF input: Z1 ‖ Z2. SharedInfo: \"RAKSHA-H1\" ‖ E ‖ C ‖ pk_x. AES-128-CTR, HMAC-SHA256 truncated to 8 bytes, strict MSIN validation. The scheme output is 1133 B."),
  P("It is implemented in UERANSIM (UE), in the Open5GS UDM and AMF (patch 0002) and in a Python reference. UE→UDM registration passes, and C↔Python interoperates in both directions. Commercial phones compute SUCI on the USIM or ME, so on COTS devices only Profile A and B are possible. PQ SUCI on the testbed would use srsUE or a modified UE."),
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
  B("**Discover:** live inventory turned into a signed CycloneDX 1.6 CBOM carrying CERT-In §8.3 elements, plus risk scoring mapped to DST milestones. PQ coverage is 0% in the plain profile and 100% in pq-suci; a known-unknowns list is included."),
  B("**Migrate:** make-before-break migration, downgrade rejection, operator-signed time-limited rollback. 20/20 runs on real TLS. Recovery after a fault: median 148.7 ms."),
  B("**PKI:** ML-DSA-87 root, ML-DSA-65 issuing CA, NF and host certificates, CRL. An ECDSA mode exists for baselines."),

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
  B("Over a WAN, the post-quantum cost comes from ML-DSA certificate size, not ML-KEM. Registration at 25 ms one-way: ECDSA 1,086 ms vs ML-DSA 1,412 ms vs ML-DSA + ML-KEM 1,321 ms."),
  B("Hybrid IKEv2 adds one RTT. GEO setup goes from 1,151 to 1,714 ms."),

  H1("6. Brownfield mode (boundary entity)"),
  P("Operators cannot modify vendor NFs. For them, RAKSHA-NET terminates hybrid PQ TLS at a boundary entity next to the NF (the SBI sidecar) and gives the same verification and evidence. This was demonstrated on unmodified Open5GS packages: 4 NFs registered with the NRF over hybrid mTLS via the sidecar. Verma (arXiv 2611.27735) uses the same pattern on AMF-NRF. In this architecture it is a migration path, not the end state."),

  H1("7. AI component (AICOP): audited status and redesign"),
  callout(["**Audit result (docs/AICOP_AUDIT.md).** Every headline number reproduces from the code, but several are produced by how the experiments are built:",
           "• The '+67 pp PDR' is the difference of two randomly drawn loss parameters.",
           "• Failover timing and PDR are identical with a detector that always outputs zero.",
           "• Energy saving never activates: sleep is always vetoed. So the PACIFISTA comparison is Always-ON against a hysteresis rule.",
           "• The BFD baseline is a 1.5 s loss-hold rule, not RFC 5880 BFD.",
           "• '8.4 ms deadline' has no source; the near-RT RIC loop is 10 ms – 1 s.",
           "• Removing GraphSAGE does not lower F1.",
           "• Detection F1 falls to about 5% under slow ramp attacks.",
           "These claims are withdrawn until re-evaluated. No direct label leakage was found."], AMBER),
  gap(),
  table([2600, 7038], [
    ["Keep", "Redesign"],
    ["The idea of per-cell trust from reported vs reference KPIs, and joining RAN trust with transport and crypto state", "Re-implement as a near-RT RIC xApp on E2SM-KPM, using real per-cell KPMs (PRB utilisation, DL/UL throughput, CQI/SINR distribution, RRC connected UEs)"],
    ["The CUSUM / EWMA change detectors as baselines", "Compare against a properly configured BFD (3 × 10–50 ms) and a tuned loss-threshold rule; report results at a matched false-alarm rate"],
    ["The crypto-state-aware steering concept (now fed by the CAF)", "Use attack models with persistent, ramped and colluding FDI, and ground truth that the detector cannot see (E2 proxy injection)"],
  ]),
  gap(),
  P("Scientific question for the testbed: does graph-based trust on real KPM telemetry detect falsified cell reports better than per-cell statistical baselines, at an operationally acceptable false-alarm rate? The answer may be no, and that would also be publishable."),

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
    ["Final lab runs", "All profiles pass (2–3 interleaved runs each); clean-room build passes 19/19 checks", "results/RESULTS.md, results/validation/"],
    ["UE registration, single host", "plain 43 ms; classical-ecdsa 252; classical 246; pq-native 210; pq-suci 231 (median, group-wise)", "results/e2e/comparison_interleaved_*.json"],
    ["Distributed core, 25 ms one-way", "ECDSA 1,086 ms; ML-DSA 1,412 ms; ML-DSA + ML-KEM 1,321 ms (n = 2)", "results/distributed/"],
    ["PQ SUCI interop", "UE→Python recovers the MSIN; Python→UDM gives HTTP 200", "results/e2e/pq-suci/summary.json"],
    ["CAF", "8/8 NFs assessed; negative control flags the BSF only", "results/e2e/pq-native, pq-misconfig"],
    ["Tests", "51 RAKSHA tests + 59 legacy tests pass", "tests/"],
  ]),
  gap(),

  H1("11. Risks and mitigations"),
  table([3200, 6438], [
    ["Risk", "Mitigation"],
    ["Real gNB build is incompatible with the patched core", "Patches are confined to SBI, AMF/UDM SUCI and allowedNfTypes. N2/NGAP is untouched; stock Open5GS packages are a fallback for P1"],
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

  H1("13. Reproduce (on any Ubuntu 22.04 host, no root)"),
  ...code(["bash scripts/setup_lab_env.sh                 # toolchain + patched Open5GS + UERANSIM",
           "python3.15 -m lab.core --profiles pq-native,pq-suci,pq-misconfig --repeats 2",
           "python3 scripts/summarize_results.py           # results/RESULTS.md"]),
  gap(),
  P("Patches: open5gs/patches/0001 (TLS groups), 0002 (PQ SUCI), 0003 (allowedNfTypes), ueransim/0001 (PQ SUCI UE), ueransim/0002 (UDP send robustness). Upstream submission text: open5gs/patches/UPSTREAM_SUBMISSION.md (not yet submitted)."),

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
