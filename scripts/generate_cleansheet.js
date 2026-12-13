const fs = require("fs");
const {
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

const children = [
  new Paragraph({ spacing: { after: 60 }, children: [new TextRun({ text: "RAKSHA-NET", bold: true, size: 52, color: NAVY, font: "Arial" })] }),
  new Paragraph({ spacing: { after: 60 }, children: [new TextRun({ text: "Clean-Sheet: Verified Quantum-Safe Migration with Crypto-Aware Autonomous Resilience for 5G / NTN Cores", size: 26, color: TEAL })] }),
  new Paragraph({ border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: TEAL, space: 4 } }, spacing: { after: 200 },
    children: [new TextRun({ text: "G. Rahul Reddy, PDPM IIITDM Jabalpur  |  Version 1.3, 13 December 2026  |  Status: TRL 4 (lab), clean-room reproduced, independently reviewed", size: 18, color: "555555" })] }),

  callout([
    "**One line.** RAKSHA-NET is the control loop that moves a telecom link to post-quantum cryptography, proves on the wire that it happened, refuses downgrades, rolls back only with a signed operator token, and steers traffic away from any node whose cryptographic state or behaviour cannot be trusted.",
    "**Why it is different.** PQC libraries make hybrid crypto possible. Inventory tools tell you where crypto lives. Migration studies show one link can be upgraded. Nothing we found treats verified cryptographic state as a live input to routing and failover. That join is the product.",
  ], GREEN),
  gap(),

  H1("1. The reviewer's verdict (read this first)"),
  P("Written from the standpoint of a senior O-RAN / telecom-security reviewer who has to decide whether to fund, partner or pilot."),
  table([2300, 1500, 5838], [
    ["Question", "Answer", "Reason"],
    ["Is the problem real and timed?", "Yes", "India's roadmap puts telecom (CII) on a 2027 / 2028 / 2029 track; 3GPP Rel-20 normative PQC work has started; OpenSSL 3.5 ships hybrid TLS by default."],
    ["Is hybrid PQC itself a moat?", "No", "OpenSSL 3.5, strongSwan 6 and liboqs make it a commodity. Hybrid AMF-NRF on Open5GS was already published (Verma, Nov 2026)."],
    ["Is there a defensible wedge?", "Yes, narrow", "Crypto-state-aware routing + fail-closed signed rollback + evidence trail. Measured today in the lab, not yet on a live core."],
    ["Is it market-ready?", "No", "TRL 4. Full 5G SA call flow with PQ SBI, N2, N3, N4, SUCI and SBI tokens on Open5GS (patched upstream-style, clean-room reproduced), but one host, simulated radio, no NF-side token enforcement and no external validation yet."],
    ["What would change my mind fastest?", "One external lab run", "The scripts already run on unmodified Open5GS 2.8.0 and strongSwan 6.2. What is missing is a C-DOT / TEC / operator lab reproducing them on their own hardware."],
  ]),
  gap(),

  H1("2. Why now: policy clock, checked against the primary documents"),
  P("Read on 13 Dec 2026 from the DST roadmap PDF (140 pp) and TEC 910028:2025 (78 pp), now in docs/sources/. Page numbers are physical PDF pages. Full clause mapping: docs/POLICY_SOURCES_AND_TEC_MAPPING.md."),
  table([2900, 5238, 1500], [
    ["Fact", "What the document says", "Page"],
    ["Telecom is an urgent adopter", "\"Urgent Adopters, including Power Sector, Telecom Sector, ISRO, DRDO, ONGC, and other operators of critical information infrastructure\"", "DST 114"],
    ["CII deadlines", "Milestones 1, 2, 3 \"must be completed by 31 December 2027, 31 December 2028 and 31 December 2029\". Other enterprises: 31 Dec 2028 / 2030 / 2033", "DST 115, 104"],
    ["Milestone 1 scope", "Inventory, quantum risk analysis, crypto-agility assessment, PQC / hybrid pilots with rollback plans, governance, vendor CBOM requests, start of PQC / hybrid signatures", "DST 106"],
    ["CBOM", "Requested from vendors from FY 2026-27; mandated through procurement from FY 2027-28 (CERT-In formats)", "DST 106, 67"],
    ["Indian products", "Preferential consideration subject to technical suitability and interoperability; also \"Indigenous PQC implementation is recommended to be used by critical sectors\"", "DST 37, 57"],
    ["Legal status", "Guidance for sectoral regulators to turn into \"specific and binding mandates\"; the framework \"is not itself a regulatory mandate\"", "DST 103, 30"],
    ["Downgrade", "Migration must proceed \"without leading to downgrade attacks\"", "DST 110"],
    ["TEC 910028 status", "Technical Report, Release 1.0, January 2025; \"does not intend to forge a strict regulatory agreement\"", "TEC 1, 18"],
    ["TEC SBI profile", "ML-DSA-44/65/87 certificates, hybrid ECDHE_ML-KEM (e.g. X25519MLKEM768), AES256_GCM, private internal CA", "TEC 51-52"],
    ["TEC fallback", "Allows TLS 1.2 and classical algorithms during transition; RAKSHA-NET's downgrade rejection is stricter and follows DST 110", "TEC 52"],
    ["TEC N3", "IKEv2 with post-quantum key exchange and PQ certificates", "TEC 64-65"],
  ]),
  gap(),
  callout(["**Two things the primary sources change.** First, nothing here is yet mandatory: the pull comes when TRAI / DoT turn the roadmap into binding rules and when CBOMs enter procurement in FY 2027-28. Second, DST recommends *indigenous* PQC implementations for critical sectors. RAKSHA-NET uses OpenSSL / liboqs / strongSwan. The defensible position is an Indian-built control, verification and evidence layer that works with any validated (including indigenous) crypto library, not a claim of indigenous cryptography."]),
  gap(),
  table([2600, 7038], [
    ["Global driver", "Status"],
    ["3GPP TR 33.703 (Rel-20)", "PQC transition study under change control since June 2026; normative follow-on targets TS 33.210 / 33.310"],
    ["NIST", "FIPS 203 (ML-KEM) and FIPS 204 (ML-DSA) 13 Aug 2024; IR 8547 final 27 Oct 2026"],
    ["Tooling", "OpenSSL 3.5 (Apr 2025) native ML-KEM / ML-DSA; strongSwan 6 ML-KEM in IKEv2"],
  ]),
  gap(),

  H1("3. What is built and measured (12 to 13 Dec 2026)"),
  P("All numbers below were produced in this repository on 12 and 13 December 2026 with liboqs 0.15.0, OpenSSL 3.5.4 / 3.5.10, Open5GS 2.8.0 and strongSwan 6.2.0. Every table names the file that holds the raw data; scripts/run_all_evidence.sh regenerates all of it."),
  H2("3.0 Headline: full 5G SA call flow, post-quantum from SUCI to N4"),
  P("Open5GS 2.8.0 (10 NFs) with MongoDB, a UERANSIM gNB and UE, and strongSwan 6.2 in three namespaces, all driven by one topology file (lab/). Every number below comes from results/RESULTS.md, which is generated from the JSON evidence. Profiles were interleaved within two groups (A, B); compare latencies only within a group. 12/12 final runs passed."),
  table([1500, 850, 1450, 1100, 2100, 1100, 1538], [
    ["Profile", "Group", "UE registration ms (min-max)", "PDU session ms", "SBI key exchange", "SUCI", "Discover PQ coverage"],
    ["plain", "A", "43 (42-44)", "246", "none (h2c)", "null", "0%"],
    ["classical-ecdsa", "A", "252 (242-263)", "412", "X25519, ECDSA certs", "null", "0%"],
    ["classical", "A", "246 (237-256)", "382", "X25519, ML-DSA certs", "null", "0%"],
    ["pq", "B", "218 (197-239)", "430", "X25519MLKEM768", "null", "92.3%"],
    ["pq-native", "B", "212 (211-212)", "435", "X25519MLKEM768 (patched build)", "null", "92.3%"],
    ["pq-suci", "B", "258 (244-271)", "442", "X25519MLKEM768 (patched build)", "RAKSHA-H1", "100%"],
  ], { highlightRow: 6 }),
  gap(),
  P("Wire evidence (pq-suci): N2, N3 and N4 carry only ESP and IKE (strict check, 0 other IPv4 packets); all 33 SBI TLS flows use X25519MLKEM768, with 0 cleartext HTTP/2. Fail-closed, N3: with the SA torn down, 10/10 GTP-U probes are refused and XfrmOutPolBlock rises by 10, with 0 cleartext; after the SA is restored the probes leave as ESP."),
  callout([
    "**What the numbers say.** On one host, neither ML-KEM nor ML-DSA has a cost that can be resolved: differences are within run-to-run spread. The big step is turning on TLS at all (43 to ~250 ms). PQ SUCI adds about +46 ms median (n = 2, an upper estimate). Over a WAN the picture changes: see 3.0c.",
    "**Patched, not hacked.** The pq-native and pq-suci profiles use Open5GS built from v2.8.0 plus two RAKSHA patches: configurable TLS groups (+40/-3, ready for upstream) and PQ SUCI. The shim and libcurl swap from v1.2 remain only in the packaged-binary profiles.",
  ]),
  gap(),

  H2("3.0a Post-quantum SUCI, PQ SBI tokens and the Discover CBOM"),
  table([2300, 4300, 3038], [
    ["Capability", "What was built and proven", "Evidence"],
    ["PQ SUCI (RAKSHA-H1, scheme 0xC)", "Hybrid X25519 + ML-KEM-768 in a Profile-A-style construction; 1133 B scheme output. Implemented in UE (UERANSIM), UDM (Open5GS) and Python. Interop both ways: UE SUCI de-concealed by Python; Python SUCI gets HTTP 200 from the live UDM. Strict MSIN validation; labelled, key-bound KDF.", "docs/PQ_SUCI_RAKSHA_H1.md, results/e2e/pq-suci"],
    ["PQ SBI access tokens", "Nnrf_AccessToken (TS 29.510) JWS signed with ML-DSA-65 by the NRF's certified key, bound to the client certificate (RFC 8705), per-NF scope policy, enforcing gate in front of the UDM. 14/14 attack and valid cases behave as expected. Token 4.8 KB vs 0.4 KB for ES256.", "migration/pq_oauth.py, sbi_token_gate.py"],
    ["Discover: live CBOM", "Probes every NF's SBI with each TLS group, reads IKE SAs per interface, UDM SUCI keys and the crypto libraries loaded per NF. Outputs a signed CycloneDX 1.6 CBOM with CERT-In §8.3 elements and a risk report mapped to DST milestones. Coverage goes from 0% (plain) to 100% (pq-suci).", "discover/, results/e2e/*/discover"],
  ]),
  gap(),

  H2("3.0b Validation: clean-room build and independent review"),
  P("Clean room: fresh upstream clones (Open5GS v2.8.0, UERANSIM e22e057), repo patches applied with git am, built in empty directories with a fresh dependency root. The pq-suci profile passes 19/19 checks on those binaries; hashes are recorded. Independent review (fresh-context reviewer, code and claims) found 3 High, 3 Medium and several Low issues, among them a token-gate path traversal, a cleartext ICMP leak on N4 and a fail-closed test that could pass vacuously. All were fixed or re-scoped, and the docs were rewritten to quote generated numbers only. docs/VALIDATION_PACKAGE.md has the disposition table and a test plan for an external lab."),

  H2("3.0c Distributed core: edge (AMF, SMF) to central (other NFs) over a WAN"),
  table([2000, 2500, 2700, 2438], [
    ["One-way WAN delay", "classical-ecdsa", "classical (ML-DSA certs)", "pq-native"],
    ["0 ms", "214 ms", "274 ms", "278 ms"],
    ["10 ms", "641 ms", "776 ms", "798 ms"],
    ["25 ms", "1,086 ms", "1,412 ms", "1,321 ms"],
  ]),
  gap(),
  P("UE registration, median of 2 interleaved runs. **Over a WAN, the PQ cost comes from ML-DSA certificates (chain 10.5x larger than ECDSA), not from ML-KEM.** This is consistent with handshake flights exceeding TCP's initial window; that is an inference, not yet verified packet by packet. Mitigations to test: connection reuse, ML-DSA-44 leaves, RFC 8879 certificate compression."),

  H2("3.1 Real TLS 1.3 hybrid handshake (stock OpenSSL 3.5.4)"),
  table([2800, 4300, 2538], [
    ["Test", "Result (parsed from raw bytes by an on-path relay)", "Status"],
    ["T1 hybrid negotiation", "ServerHello group X25519MLKEM768; key shares 1216 B (client) / 1120 B (server) = ML-KEM-768 + X25519; ML-DSA-65 certificate verified; TLS_AES_256_GCM_SHA384", "PASS"],
    ["T2 classical-only client", "Hybrid-only server refuses with TLS alert 40 (handshake failure)", "PASS"],
    ["T3 key-share tampering", "One bit flipped in ML-KEM share on the wire; handshake fails", "PASS"],
  ]),
  P("Data: results/tls_hybrid_evidence.json  |  Script: scripts/tls_hybrid_evidence.py", { size: 16, color: "666666" }),

  H2("3.2 Migration demonstrator: migrate, verify, break, roll back, report (20 runs)"),
  table([3700, 3600, 2338], [
    ["Scenario", "Measured", "Pass rate"],
    ["Make-before-break classical to hybrid", "PDR 1.00, 0 ms outage (10 ms probe)", "20/20"],
    ["Downgrade attack (offer stripped)", "Rejected by server; detected by client via signed transcript even when server is lenient", "20/20"],
    ["Link cut mid-migration", "Old verified session kept, PDR 1.00, retry succeeds", "20/20"],
    ["Peer loses PQ capability", "Fails closed; unsigned, forged and replayed rollback tokens all denied", "20/20"],
    ["Authorised rollback", "Fault detected median 31.8 ms; service restored median 58.9 ms (p95 67.1 ms)", "20/20"],
    ["Handshake overhead (loopback)", "1.17 ms / 5,043 B classical vs 1.26 ms / 8,101 B hybrid (both with Ed25519 + ML-DSA-65 auth)", "n/a"],
    ["Audit trail", "Hash-chained log, tamper test passes", "20/20"],
  ]),
  P("Data: results/migration_batch.csv, results/migration_demo/  |  Code: migration/  |  Note: this loop uses a purpose-built protocol, not TLS; section 3.1 is the TLS evidence.", { size: 16, color: "666666" }),

  H2("3.3 Migration controller on real TLS 1.3 with a post-quantum PKI (20 runs)"),
  P("The same migrate / verify / break / roll-back loop now runs on real TLS 1.3 (Python 3.15 on OpenSSL 3.5.10) with mutual authentication: ML-DSA-87 root, ML-DSA-65 issuing CA, ML-DSA-65 certificates for 11 entities using 3GPP-style FQDNs, and a CRL."),
  table([3700, 3600, 2338], [
    ["Check", "Measured", "Result"],
    ["All 8 scenarios (S0 to S4c) over TLS", "PDR 1.00 during migration; fault detect median 27.8 ms; restore median 148.7 ms (p95 168.4 ms)", "20/20"],
    ["Active downgrade (hybrid stripped from ClientHello)", "Strict server: handshake_failure alert. Lenient server: client fails on transcript integrity", "PASS"],
    ["Revoked server certificate", "Rejected: \"certificate revoked\" (CRL)", "PASS"],
    ["Client without certificate", "Rejected: TLS alert certificate_required", "PASS"],
    ["Handshake cost (mutual ML-DSA, no tickets)", "2.80 ms / 33,019 B classical vs 2.80 ms / 35,019 B hybrid", "n/a"],
  ]),
  P("Data: results/migration_batch_tls.csv, results/migration_demo_tls/  |  Code: migration/tls_link.py, pki/make_pki.py", { size: 16, color: "666666" }),

  H2("3.4 Focused SBI experiment: NF registration via sidecar, negative tests, benchmark"),
  P("NRF, AUSF, UDM, NSSF and BSF from the official Open5GS PPA, run in an isolated network namespace. All four NFs registered with the NRF over TLS 1.3 using X25519MLKEM768 and mutual ML-DSA-65 certificates; an independent packet capture confirms the ServerHello group and the 1216 B / 1120 B key shares."),
  callout([
    "**Finding worth reporting upstream.** Open5GS v2.8.0 hard-codes SSL_CTX_set1_curves_list(ssl_ctx, \"P-256\") in lib/sbi/nghttp2-server.c (line 265). Linking it to OpenSSL 3.5 is therefore not enough: the SBI server can never negotiate a post-quantum group. NF clients use libcurl-GnuTLS, which has no ML-KEM or ML-DSA at all.",
    "**How RAKSHA-NET handles it without touching the binaries.** Server side: OpenSSL 3.5 loaded at runtime plus a 40-line crypto-agility shim that swaps the hard-coded list for the operator policy. Client side: a RAKSHA SBI sidecar that originates hybrid mTLS with each NF's own certificate and logs what was negotiated. A one-line upstream patch is drafted in open5gs/patches/.",
  ]),
  gap(),
  table([3700, 3600, 2338], [
    ["Check", "Measured", "Result"],
    ["NF registration (AUSF, UDM, NSSF, BSF)", "All registered via sidecar; pcap: X25519MLKEM768, ML-DSA-65", "4/4"],
    ["Off-policy client (classical group)", "NRF refuses: handshake_failure", "PASS"],
    ["Client without certificate", "NRF refuses: certificate_required", "PASS"],
    ["NRF with revoked certificate", "Sidecar refuses: certificate revoked", "PASS"],
    ["Handshake vs live NRF (200 sequential)", "6.85 ms hybrid vs 6.41 ms classical (median); within run-to-run noise", "n/a"],
  ]),
  P("Data: results/open5gs_sbi/{hybrid,classical}/ (summary.json, sbi.pcap, NF logs)  |  Code: scripts/open5gs_pqc_sbi.py, migration/sbi_sidecar.py, open5gs/", { size: 16, color: "666666" }),

  H2("3.5 N3 user plane: IKEv2 with ML-KEM-768 + ESP over GTP-U, under NTN delays"),
  P("strongSwan 6.2.0 in separate gNB and UPF network namespaces, kernel XFRM, mutual ML-DSA-65 certificate authentication, ESP transport mode on UDP 2152 both ways (as GTP-U uses). Link delay emulated with tc netem."),
  table([2300, 2000, 2000, 3338], [
    ["Link (RTT)", "Classical IKE setup", "Hybrid IKE setup", "Note"],
    ["Terrestrial (~2 ms)", "18.6 ms", "21.6 ms", "CPU cost of ML-KEM is negligible"],
    ["LEO (50 ms)", "124.5 ms", "184.5 ms", "Hybrid adds one round trip"],
    ["GEO (560 ms)", "1,151 ms", "1,714 ms", "+563 ms: one IKE_INTERMEDIATE exchange"],
  ]),
  gap(),
  P("Data path: 2,000 / 2,000 GTP-U packets delivered through ESP in both modes; a wire tap on the UPF side saw 2,000 ESP and 0 cleartext GTP-U packets (the unprotected baseline shows 2,000 cleartext). ESP throughput 330 to 348 Mbps against 398 Mbps unprotected, limited by the Python traffic generator; identical for classical and hybrid because ML-KEM only affects key establishment."),
  callout(["**Why this matters for NTN.** On a GEO backhaul, the post-quantum cost is latency, not CPU: each hybrid IKE setup or rekey waits one extra 560 ms round trip. That is exactly what RAKSHA-NET's make-before-break migration hides: the old SA keeps carrying traffic until the new one is verified."]),
  gap(),
  P("Data: results/n3_ipsec/summary.json, swanctl_*.conf  |  Code: scripts/n3_pq_ipsec.py", { size: 16, color: "666666" }),

  H2("3.6 The differentiator: crypto-state-aware UPF selection (10 seeds, real handshakes)"),
  P("Three UPFs, each re-keyed every 25 ticks through a real hybrid handshake. UPF-1 (fastest) is hit by a downgrade attack with perfect telemetry; UPF-2 is behaviourally compromised while its crypto stays valid; UPF-3 has one benign timeout. 600 ticks, 1 tick = 100 ms emulated."),
  table([2400, 1700, 1900, 1300, 1000, 1338], [
    ["Selection mode", "Crypto-exposed ticks", "Behaviour-compromised ticks", "Latency ms", "PDR", "Switches"],
    ["Latency-only", "225.0", "0.0", "35.04", "0.9948", "0.0"],
    ["Telemetry AI (prior RAKSHA)", "225.0", "0.0", "35.04", "0.9948", "0.0"],
    ["Crypto gate only (PQC tools)", "0.0", "150.0", "44.19", "0.9887", "1.0"],
    ["RAKSHA crypto + behaviour", "0.0", "2.7", "46.11", "0.9947", "3.0"],
  ], { highlightRow: 4 }),
  P("Data: results/security_routing.csv  |  Script: scripts/run_security_routing.py", { size: 16, color: "666666" }),
  callout([
    "**How to read this honestly.** The scenario is constructed to show the coverage gap; it is not a statistical claim about real networks. It does show the mechanism works with real verifier outputs: crypto-blind routing stays on the downgraded node; crypto-only gating walks onto the behaviourally compromised node; combining both avoids both, at about 11 ms extra latency. Downgrade detection is bounded by the rekey interval (median 15 ticks = 1.5 s here); during that window the previously established hybrid session is still intact.",
  ]),
  gap(),
  H2("3.7 Carried over from earlier work (emulated, see README)"),
  B("Proactive failover vs reactive BFD under jamming: 100 to 200 ms vs 1.5 to 2.8 s; attack-window PDR 0.970 vs 0.762 (n = 20; 100-seed batch +67.2 pp vs static)."),
  B("GraphSAGE + Bayesian trust: 84.2 ± 2.7 % F1, 96.3 % precision, **74.9 % recall**, 0.1 % FAR; 0.207 ms loop vs 8.4 ms near-RT RIC budget."),
  B("Regression suite: 59 existing + 16 new tests passing (10 lab protocol, 6 real TLS)."),

  H1("4. Competitive landscape"),
  P("Verified on the web on 12 Dec 2026 unless marked. \"Gap\" is what RAKSHA-NET adds, not a criticism of the product."),
  table([2000, 3600, 4038], [
    ["Player", "What it does", "Gap RAKSHA-NET targets"],
    ["Open Quantum Safe (liboqs, oqs-provider)", "PQC algorithms and OpenSSL 3 provider; prototyping, not production", "No control loop, no routing, no evidence. RAKSHA uses liboqs as a dependency"],
    ["OpenSSL 3.5", "Native ML-KEM / ML-DSA; hybrid X25519MLKEM768 default", "Library only; does not tell an operator which links actually negotiated what"],
    ["strongSwan 6.0", "IKEv2 with RFC 9370 multiple key exchanges incl. ML-KEM", "Building block for N3; no cross-link policy, verification or steering"],
    ["Open5GS / free5GC / OAI", "Open 5G cores. Open5GS 2.8.0 pins SBI to P-256 (verified in source). free5GC / OAI: not checked", "RAKSHA adds PQC to unmodified Open5GS via shim + sidecar; upstream patch drafted"],
    ["Verma, arXiv 2611.27735 (Nov 2026)", "Hybrid X25519MLKEM768 on Open5GS AMF-NRF via boundary entities; +14.7 % registration latency; packet-verified rollback", "**Closest prior art.** Single link, migration-focused. RAKSHA extends to multi-node, crypto-aware steering and trust. Collaborate, do not compete"],
    ["Gupta et al., arXiv 2602.11820", "O-RAN Crypto Policy rApp + xApp scheduling PQC handshakes; simulation", "RAN-side scheduling; RAKSHA is core / UPF-side with real handshakes. Must be cited"],
    ["IBM Quantum Safe", "Explorer (code discovery), Cryptography Manager, Proxy", "Enterprise IT focus; not telecom-interface aware, no routing"],
    ["SandboxAQ AQtive Guard", "Crypto inventory, risk scoring, CBOM, remediation", "Inventory and remediation, not live network steering"],
    ["QNu Labs (India)", "QKD, QRNG, PQC (Hodos), CBOM discovery; on GeM", "Strong Indian incumbent; potential partner or channel rather than rival"],
    ["KavachQ (V Innovation Labs, India)", "PQC discovery, signed CycloneDX CBOM (CERT-In v2.0 §8), migrate and gateway products; BFSI focus, telecom pages", "**Direct Discover competitor.** RAKSHA's edge must be 5G-core depth: per-NF SBI probing, per-interface IKE, SUCI, TEC mapping, and the Migrate/Assure loop"],
    ["Nokia / Telia / QMill (Nov 2026)", "ML-KEM IPsec PoC between base station and security gateway", "Vendor-locked; shows N3 / backhaul IPsec is the next battleground"],
    ["Ericsson (May 2026)", "Hybrid key exchange favoured; 6G PQC from first release", "Vendor roadmap; operators still need multi-vendor verification"],
  ]),
  P("Not checked: Keyfactor, Entrust, Thales, O-RAN SC RIC PQC status. Check these before any investor deck.", { size: 16, color: "666666" }),

  H1("5. Positioning: what to claim and what not to claim"),
  table([4819, 4819], [
    ["Claim (supported by evidence today)", "Do NOT claim"],
    ["Hybrid ML-KEM-768 TLS 1.3 with ML-DSA-65 certs, verified from raw bytes", "\"3GPP-compliant\" or \"TEC-compliant\" (TR 33.703 and TEC 910028 are reports, not conformance specs)"],
    ["Downgrade rejection on both ends; fail-closed with signed, expiring, replay-proof rollback", "\"First PQC 5G core\" (Verma, vendors and OQS demos predate it)"],
    ["Crypto-state as a live routing input, measured against three baselines", "Real-network performance (all routing results are emulated)"],
    ["Hash-chained audit evidence per migration", "Production readiness or security certification"],
    ["Full 5G SA call flow with SBI, N2, N3, N4 post-quantum on unmodified Open5GS (pcap-verified)", "\"Open5GS supports PQC\" (it does not natively; RAKSHA supplies the shim and the drop-in libcurl)"],
    ["Hybrid ML-KEM adds +6 ms to UE registration over classical TLS in this lab", "Field performance (single host, simulated radio, loopback SBI)"],
    ["Fail-closed IPsec on N3: SA loss leaks no cleartext (counter-verified, positive control)", "\"Indigenous PQC\" (the crypto libraries are OpenSSL, liboqs and strongSwan)"],
    ["Hybrid PQ SUCI interoperating across three implementations", "A standardised or 3GPP-approved SUCI profile (it is an HPLMN-proprietary scheme 0xC)"],
    ["ML-DSA-signed, certificate-bound SBI tokens enforced at a gate", "NF-side token enforcement (Open5GS NFs do not use tokens)"],
  ]),
  gap(),

  H1("6. Gaps: what v1.3 closed and what remains"),
  table([3000, 6638], [
    ["Gap in v1.2", "Status in v1.3"],
    ["SUCI not post-quantum", "**Closed in the lab.** RAKSHA-H1 in UE + UDM + reference, interop both ways (3.0a)"],
    ["No PQ token signing on SBI", "**Closed at a gate.** ML-DSA JWS, cert-bound, scope policy. **Open:** NF-side enforcement needs Open5GS OAuth2 support"],
    ["Shim and libcurl swap are lab techniques", "**Closed.** Patched build from source; patch 0001 and upstream text ready to send (not yet sent)"],
    ["One host, simulated radio", "**Partly.** Distributed two-site core over WAN measured. **Open:** separate machines, real gNB and UE (docs/DISTRIBUTED_AND_REAL_RAN.md)"],
    ["No CBOM or inventory scanner", "**Closed (v0).** Discover: signed CycloneDX 1.6 CBOM from the live core"],
    ["No validation outside the lab", "**Partly.** Clean-room reproduction plus independent review done. **Open:** an external lab run; package and outreach drafts ready"],
  ]),
  gap(),
  P("**What a reviewer will still push on:**"),
  N("**External validation** is still missing. Everything above has been reproduced only by the author and a fresh-context reviewer."),
  N("**Real radio and SIM:** PQ SUCI airtime cost, USIM implementation and gNB behaviour under fail-closed policies (UERANSIM's gNB aborts on EPERM) are untested."),
  N("**Not covered:** HSM/KMS key custody, N32/SEPP, composite certificates and a side-channel review of RAKSHA-H1."),
  N("**Discover is v0:** it reads one lab topology; there is no fleet-scale discovery, no SBOM/VEX and no live CERT-In format conformance check."),
  N("**Small samples:** n = 2 to 3 per cell for latency; distributed runs predate the review fixes (timing only)."),
  H1("7. Product and go-to-market hypothesis"),
  table([1900, 3700, 4038], [
    ["Module", "What it does", "Status"],
    ["Discover", "Interface inventory (SBI, N2, N3, N4), quantum-risk ranking, CBOM export", "Not started. Fits the 2027 \"foundations\" milestone"],
    ["Migrate", "Policy-driven hybrid migration, downgrade rejection, signed rollback", "Lab prototype (this work)"],
    ["Assure", "Wire-level verification, crypto + behaviour trust, steering, audit pack", "Lab prototype (this work + earlier AICOP)"],
  ]),
  gap(),
  P("**First buyers to approach (hypothesis):** C-DOT and TEC test labs (credibility), captive non-public networks (defence, railways, power PSUs) that need indigenous tools, and telco security teams preparing 2027 inventory and pilots."),
  P("**Wedge offer:** a \"migration assurance pack\": run Migrate + Assure on one interface in the customer's lab and hand over the evidence report. Pricing is untested; do not quote numbers until a pilot exists."),
  P("**Funding routes to check (current calls not verified):** DoT Telecom Technology Development Fund, National Quantum Mission programmes, iDEX for defence, and institute incubators."),

  H1("8. Plan: 14 to 17 December 2026"),
  table([1500, 4600, 3538], [
    ["Day", "Deliverable", "Done when"],
    ["Mon 14", "Send the Open5GS issue and PR (patch 0001) and contact Verma; send the validation package to C-DOT / TEC QT", "Links and messages sent"],
    ["Tue 15", "Packet-level check of the WAN finding (handshake round trips with ML-DSA vs ECDSA); try ML-DSA-44 leaves and connection reuse", "Mechanism confirmed or refuted with pcaps"],
    ["Wed 16", "4-page paper draft: PQ SUCI scheme + distributed-core cost + fail-closed findings", "Draft circulated"],
    ["Thu 17", "Run setup and run_all_evidence on a fresh VM; record the 3-minute demo", "RESULTS.md reproduced on new hardware"],
  ]),
  P("**Cut order if late:** Tue 15 first. Never cut the external outreach on Mon 14, which is the biggest open gap."),

  H1("9. Next 6 months (to June 2027)"),
  B("Multi-host deployment (separate machines or VMs for RAN, core and UPF) and a real gNB (srsRAN / OCUDU), so SBI is no longer loopback-only and timings include real links."),
  B("PQ SUCI (TEC profiles) with a modified UE and UDM, and PQ-signed OAuth 2.0 tokens on SBI."),
  B("Composite (classical + ML-DSA) certificates and an NF certificate lifecycle service (issue, rotate, revoke) driven by the migration controller."),
  B("Discover module: scan a live core for interfaces, groups and certificate algorithms, and export a CBOM aligned with the DST roadmap."),
  B("Adversarial evaluation: random attack timing, colluding nodes, false-positive budget; report recall honestly."),
  B("One external pilot (C-DOT, TEC lab or an academic 5G testbed), one upstream Open5GS contribution, one peer-reviewed paper."),

  H1("10. Reproduce everything"),
  ...["bash scripts/setup_lab_env.sh       # liboqs, OpenSSL 3.5, Python 3.15, strongSwan 6.2, Open5GS 2.8, PKI",
      "bash scripts/run_all_evidence.sh      # tests + every results/ artefact",
      "",
      "# individual pieces",
      "bash scripts/build_open5gs_patched.sh && bash scripts/build_ueransim_pq.sh",
      "python3.15 -m lab.core --profiles pq-native,pq-suci --repeats 2   # full call flow + SUCI + tokens + CBOM",
      "python3 scripts/summarize_results.py  # regenerates results/RESULTS.md",
      "python3.15 -m migration.demo --transport tls --pki pki/out",
      "unshare -rn python3.15 scripts/open5gs_pqc_sbi.py --mode hybrid",
      "unshare -rnm --propagation private python3.15 scripts/n3_pq_ipsec.py"]
    .map(t => new Paragraph({ spacing: { after: 0 }, shading: { fill: GREY, type: ShadingType.CLEAR, color: "auto" },
      children: [new TextRun({ text: t, font: "Courier New", size: 17 })] })),
  gap(),

  H1("11. Sources"),
  link("DST roadmap summary (secondary)", "https://postquantum.com/security-pqc/indias-quantum-safe-roadmap/"),
  link("PQShield on India roadmap (secondary)", "https://pqshield.com/india-publishes-national-roadmap-for-quantum-resilience/"),
  link("TEC quantum technology reports (links to all primary PDFs)", "https://www.tec.gov.in/quantum-technology-qt"),
  link("DST roadmap, primary PDF (May 2026; read 13 Dec, docs/sources/)", "https://www.tec.gov.in/pdf/TR/Quantum-Safe-Ecosystem-in-India_260514_174510_.pdf"),
  link("TEC 910028:2025, primary PDF (read 13 Dec, docs/sources/)", "https://www.tec.gov.in/pdf/TR/final%20Technical%20Report%20on%20Q%20Secure%205G%20and%20beyond%205G%20core%2028-03-25.pdf"),
  link("Open5GS v2.8.0 nghttp2-server.c (P-256 pin)", "https://github.com/open5gs/open5gs/blob/v2.8.0/lib/sbi/nghttp2-server.c"),
  link("UERANSIM", "https://github.com/aligungr/UERANSIM"),
  link("TEC 910028 summary (secondary)", "https://kavachq.in/industries/telecom"),
  link("3GPP TR 33.703", "https://portal.3gpp.org/desktopmodules/Specifications/SpecificationDetails.aspx?specificationId=4422"),
  link("3GPP SA3 PQC", "https://www.3gpp.org/technologies/pqc-sa3"),
  link("NIST FIPS 203", "https://csrc.nist.gov/pubs/fips/203/final"),
  link("NIST IR 8547", "https://csrc.nist.gov/pubs/ir/8547/final"),
  link("OpenSSL 3.5 release notes", "https://openssl-library.org/news/openssl-3.5-notes/"),
  link("Open Quantum Safe TLS", "https://openquantumsafe.org/applications/tls.html"),
  link("strongSwan 6.0", "https://strongswan.org/blog/2024/12/03/strongswan-6.0.0-released.html"),
  link("Open5GS PQC discussion", "https://github.com/open5gs/open5gs/discussions/2996"),
  link("Verma, hybrid PQC AMF-NRF", "https://arxiv.org/abs/2611.27735"),
  link("Gupta et al., O-RAN crypto policy", "https://arxiv.org/abs/2602.11820"),
  link("IBM Quantum Safe", "https://www.ibm.com/quantum/quantum-safe"),
  link("SandboxAQ AQtive Guard", "https://www.aqtiveguard.com/"),
  link("QNu Labs", "https://www.qnulabs.com/"),
  link("Nokia / Telia / QMill", "https://qmill.com/telia-nokia-and-qmill-demonstrate-world-s-first-quantum-powered-encryption-in-a-5g-network"),
  link("Ericsson Technology Review", "https://www.ericsson.com/en/reports-and-papers/ericsson-technology-review/articles/migrating-telecom-to-quantum-resistant-cryptography"),
];

const doc = new Document({
  creator: "G. Rahul Reddy", title: "RAKSHA-NET Clean-Sheet",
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
    { reference: "src", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "[%1]", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 400 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [
      new TextRun({ text: "RAKSHA-NET clean-sheet v1.3  |  page ", size: 16, color: "888888" }),
      new TextRun({ children: [PageNumber.CURRENT], size: 16, color: "888888" })] })] }) },
    children,
  }],
});
Packer.toBuffer(doc).then(b => { fs.writeFileSync(process.argv[2], b); console.log("ok"); });
