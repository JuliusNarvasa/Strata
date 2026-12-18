"""PP/TG A/B bench: one arm = start server (given config), run 2K/24K/100K requests (400 out tokens),
collect per-depth ttft/decode-tps + the engine's logged prefill tok/s, stop server.
usage: python bench_arm.py <config_name_without_json> <prompt_index> <round_tag>
"""
import json, re, subprocess, sys, time, urllib.request

cfg, idx, tag = sys.argv[1], sys.argv[2], sys.argv[3]
PORT = 8082
LOG = rf"C:\Strata\terminal\strata-qwen4-kvssd-{cfg}.log"

srv = subprocess.Popen([r"C:\Strata\terminal\.venv\Scripts\python.exe",
                        r"C:\Strata-kvssd\terminal\serve\server.py", "--engine", "strata",
                        "--config", rf"C:\Strata\terminal\strata-qwen4-unbound-kvssd-{cfg}.json",
                        "--port", str(PORT)], cwd=r"C:\Strata-kvssd\terminal",
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
deadline = time.time() + 300
ready = False
while time.time() < deadline:
    time.sleep(5)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/v1/models", timeout=3)
        ready = True
        break
    except Exception:
        pass
if not ready:
    print(json.dumps({"arm": tag, "error": "server not ready"}))
    srv.kill(); sys.exit(1)

results = []
for depth in (2000, 24000, 100000):
    r = subprocess.run([sys.executable, "parity_test.py", str(PORT), str(depth), "400",
                        f"bench-{tag}-{depth}", idx], capture_output=True, text=True, timeout=1200)
    line = (r.stdout.strip().splitlines() or ["{}"])[-1]
    d = json.loads(line)
    results.append({"depth": depth, **d})

time.sleep(2)
# engine-logged prefill lines (the exact PP number)
prefill = []
try:
    with open(LOG, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.search(r"prompt ([\d,]+) tokens = (\d+) reused \+ ([\d,]+) read in ([\d.]+) ms \(([\d.]+) tok/s\)", line)
            if m:
                prefill.append({"prompt_tokens": int(m.group(1).replace(",", "")), "reused": int(m.group(2)),
                                "read_ms": float(m.group(4)), "pp_tok_s": float(m.group(5))})
except FileNotFoundError:
    pass
subprocess.run(["taskkill", "/PID", str(srv.pid), "/T", "/F"], capture_output=True)
time.sleep(4)
print(json.dumps({"arm": tag, "results": results, "engine_prefill": prefill}))
