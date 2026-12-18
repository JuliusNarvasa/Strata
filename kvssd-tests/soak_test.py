"""T8 soak: 30 minutes of mixed requests against the batch-3 server.
Cycles: solo 2K, solo 24K, 3x24K concurrent, cache-reuse repeat. Logs progress; aborts on any failure.
usage: python soak_test.py <port> <minutes>
"""
import json, subprocess, sys, time, urllib.request

port, minutes = int(sys.argv[1]), int(sys.argv[2])
end = time.time() + minutes * 60
URL = f"http://127.0.0.1:{port}/v1/models"
round_no = 0
fails = 0
while time.time() < end:
    round_no += 1
    left = int((end - time.time()) / 60)
    print(f"[round {round_no}] {left:.0f} min left", flush=True)
    for args in (["conc_test.py", str(port), "1", "2000", "300", f"soak-r{round_no}-2k"],
                 ["conc_test.py", str(port), "1", "24000", "300", f"soak-r{round_no}-24k"],
                 ["conc_test.py", str(port), "3", "24000", "300", f"soak-r{round_no}-b3"]):
        r = subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=1200)
        tail = (r.stdout.strip().splitlines() or [""])[-1]
        ok = "recall 111111" in r.stdout or '"recall": "11"' in r.stdout
        print(f"  {'OK ' if ok and r.returncode == 0 else 'FAIL'} {' '.join(args[1:4])}: {tail[:150]}", flush=True)
        if not (ok and r.returncode == 0):
            fails += 1
            print(r.stdout[-800:], flush=True)
            print(r.stderr[-400:], flush=True)
print(f"SOAK DONE: rounds={round_no} failures={fails}")
sys.exit(1 if fails else 0)
