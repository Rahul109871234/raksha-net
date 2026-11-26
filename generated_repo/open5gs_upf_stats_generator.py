import time, json, requests, pathlib

# Target file for the JSON stats
OUTPUT = pathlib.Path('/tmp/open5gs_upf_stats.json')

def fetch_gtp_in():
    try:
        resp = requests.get('http://127.0.0.1:9090/metrics', timeout=2)
        for line in resp.text.splitlines():
            if line.startswith('upf_gtp_in_total'):
                # Prometheus format: metric value
                parts = line.split()
                if len(parts) == 2:
                    return float(parts[1])
    except Exception:
        return None
    return None

def write_stats():
    gtp_in = fetch_gtp_in()
    if gtp_in is None:
        gtp_in = 0.0
    OUTPUT.write_text(json.dumps({"n3_gtp_in": gtp_in}))

if __name__ == '__main__':
    while True:
        write_stats()
        time.sleep(5)  # update every 5 seconds
