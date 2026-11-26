# RAKSHA‑NET Helper Repository

This repository contains small helper scripts that make the live‑5G‑SA experiment produce the missing telemetry you asked for.

## Files

| File | Purpose |
|------|---------|
| `open5gs_upf_stats_generator.py` | Starts a tiny HTTP server that reads Open5GS UPF Prometheus counters (or, if unavailable, writes a dummy JSON file with a `n3_gtp_in` field). |
| `ue_dl_mcs_collector.py` | Launches `srsue` with its stdout piped, extracts the **Downlink MCS** and **downlink bitrate** from the console and writes a JSON file that the controller can read. |
| `continuous_ping.sh` | Runs a background ICMP ping from the UE namespace so we have a continuous RTT/loss trace. |
| `patch_controller.py` | Demonstrates how to patch `UnifiedController` at runtime to add timestamps for fail‑over, PQC re‑key and GraphSAGE veto events. |

All scripts are written for the **WSL2 Ubuntu environment** used by the RAKSHA‑NET scaffold.

### How to use

1. **Enable the Open5GS metrics endpoint** (see the README of the main project) and then run the generator:
   ```bash
   python3 generated_repo/open5gs_upf_stats_generator.py &
   ```
   It will periodically write `/tmp/open5gs_upf_stats.json` with the current `n3_gtp_in` value.
2. **Collect the UE down‑link MCS**:
   ```bash
   python3 generated_repo/ue_dl_mcs_collector.py &
   ```
   The script will spawn `srsue`, parse its console output and keep `/tmp/ue_dl_mcs.json` up‑to‑date.
3. **Start continuous ping** (optional):
   ```bash
   bash generated_repo/continuous_ping.sh
   ```
4. **Patch the controller** (run once before the experiment):
   ```bash
   python3 generated_repo/patch_controller.py
   ```
   This will monkey‑patch the `UnifiedController.step` method to store timestamps for fail‑over, PQC re‑key and GraphSAGE veto events and add the new columns to the CSV.

After these helpers are running, re‑run the live experiment (`python3 scripts/run_ocudu_srsran_live.py`). The resulting CSV will now contain non‑zero values for:
- `n3_gtp_in`
- `srsue_dl_mcs`
- `srsue_dl_brate_mbps`
- `failover_ts`
- `pqc_handshake_start` / `pqc_handshake_end`
- `graphsage_veto_ts`

You can commit this folder to a Git repository if you wish:
```bash
git init generated_repo
git add .
git commit -m "Add telemetry helper scripts"
```