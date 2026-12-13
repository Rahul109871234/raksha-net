#!/usr/bin/env python3
import subprocess, threading, re, time, json, pathlib, os

# Path where the collector will write the latest MCS and bitrate
OUTPUT = pathlib.Path('/tmp/ue_dl_mcs.json')

# Regular expression for the srsUE console line (example):
# "DL MCS: 24  UL MCS: 20  DL BRATE: 38.7M"
MCS_PATTERN = re.compile(r"DL MCS:\s*(\d+).*DL BRATE:\s*([0-9.]+)M", re.IGNORECASE)


def launch_srsue():
    # Launch srsue inside the ue1 netns, keep stdout pipe
    cmd = ["sudo", "ip", "netns", "exec", "ue1", "./srsRAN_4G/build/srsue/src/srsue", "configs/ue1.conf"]
    proc = subprocess.Popen(
        cmd,
        cwd=str(pathlib.Path(__file__).resolve().parents[2] / 'raksha-net' / 'emulator' / 'ue1'),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return proc


def monitor_output(proc):
    for line in proc.stdout:
        m = MCS_PATTERN.search(line)
        if m:
            dl_mcs = float(m.group(1))
            dl_brate = float(m.group(2))  # Mbps (since the line ends with "M")
            OUTPUT.write_text(json.dumps({"dl_mcs": dl_mcs, "dl_brate_mbps": dl_brate}))
    # Process ended – write zeros so the controller knows it stopped
    OUTPUT.write_text(json.dumps({"dl_mcs": 0.0, "dl_brate_mbps": 0.0}))


def main():
    # Ensure the output file exists initially
    OUTPUT.write_text(json.dumps({"dl_mcs": 0.0, "dl_brate_mbps": 0.0}))
    proc = launch_srsue()
    t = threading.Thread(target=monitor_output, args=(proc,), daemon=True)
    t.start()
    # Keep the script alive while the UE runs
    try:
        while proc.poll() is None:
            time.sleep(1)
    finally:
        proc.terminate()
        proc.wait()
        OUTPUT.write_text(json.dumps({"dl_mcs": 0.0, "dl_brate_mbps": 0.0}))

if __name__ == "__main__":
    main()
