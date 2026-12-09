"""Concurrency test against a Strata server: N unique long prompts at once, needle recall + timings.
usage: python conc_test.py <port> <n_requests> <approx_prompt_tokens> <max_tokens> [tag]
"""
import json, random, sys, threading, time, urllib.request, subprocess

port, n, ptoks, max_tokens = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
tag = sys.argv[5] if len(sys.argv) > 5 else "run"
URL = f"http://127.0.0.1:{port}/v1/chat/completions"
WORDS = ("river stone lamp orchard copper window harbor meadow lantern violet engine quarry signal "
         "garden ladder timber marble falcon cobalt canyon thistle pepper saddle velvet").split()


def filler(rng, n_words):
    return " ".join(rng.choice(WORDS) for _ in range(n_words))


def make_prompt(i):
    rng = random.Random(1000 + i)
    words = int(ptoks * 0.75)  # ~1.33 tokens per word for this vocabulary
    c1, c2 = f"ALPHA-{rng.randint(10000, 99999)}", f"OMEGA-{rng.randint(10000, 99999)}"
    half = words // 2
    text = (f"Secret code one is {c1}. " + filler(rng, half) + f" Secret code two is {c2}. " + filler(rng, words - half))
    q = ("\n\nWhat are secret code one and secret code two? Answer with just the two codes, then write a "
         "long Python program implementing a small inventory system with classes and tests.")
    return text + q, c1, c2


def gpu_mem():
    ps = ("$d=(Get-Counter '\\GPU Adapter Memory(*)\\Dedicated Usage').CounterSamples|Measure CookedValue -Max;"
          "$s=(Get-Counter '\\GPU Adapter Memory(*)\\Shared Usage').CounterSamples|Measure CookedValue -Max;"
          "$c=Get-CimInstance Win32_OperatingSystem;"
          "'{0:N2} {1:N2} {2:N2} {3:N2}' -f ($d.Maximum/1GB),($s.Maximum/1GB),(($c.TotalVisibleMemorySize-$c.FreePhysicalMemory)/1MB),(($c.TotalVirtualMemorySize-$c.FreeVirtualMemory)/1MB)")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
    return out  # dedicated GB, shared GB, RAM used GB, commit used GB


results = [None] * n


def worker(i):
    prompt, c1, c2 = make_prompt(i)
    body = {"model": "x", "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0, "stream": True, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time(); ttft = None; text = ""; usage = None; ntok = 0
    try:
        with urllib.request.urlopen(req, timeout=3600) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                ev = json.loads(line[5:])
                if ev.get("usage"):
                    usage = ev["usage"]
                for ch in ev.get("choices", []):
                    d = ch.get("delta", {}).get("content") or ""
                    if d:
                        if ttft is None:
                            ttft = time.time() - t0
                        text += d; ntok += 1
        t1 = time.time()
        results[i] = dict(slot=i, ttft=ttft, total=t1 - t0, chunks=ntok, usage=usage,
                          decode_tps=(usage or {}).get("completion_tokens", ntok) / max(1e-6, (t1 - t0 - (ttft or 0))),
                          recall=f"{int(c1 in text)}{int(c2 in text)}", head=text[:80].replace("\n", " "))
    except Exception as e:
        results[i] = dict(slot=i, error=repr(e))


print(f"[{tag}] before: dedGB sharedGB ramGB commitGB = {gpu_mem()}", flush=True)
mon_stop = False; peaks = []


def monitor():
    while not mon_stop:
        peaks.append(gpu_mem()); time.sleep(5)


m = threading.Thread(target=monitor, daemon=True); m.start()
T0 = time.time()
ths = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
for t in ths: t.start()
for t in ths: t.join()
wall = time.time() - T0
mon_stop = True
for r in results:
    print(json.dumps(r), flush=True)
pk = [list(map(float, p.replace(",", "").split())) for p in peaks if p]
if pk:
    print(f"[{tag}] peak dedGB {max(p[0] for p in pk):.2f} sharedGB {max(p[1] for p in pk):.2f} "
          f"ramGB {max(p[2] for p in pk):.2f} commitGB {max(p[3] for p in pk):.2f}")
comp = sum((r.get("usage") or {}).get("completion_tokens", 0) for r in results if r)
prm = sum((r.get("usage") or {}).get("prompt_tokens", 0) for r in results if r)
print(f"[{tag}] wall {wall:.1f}s prompt_tokens {prm} completion_tokens {comp} "
      f"recall {''.join(r.get('recall', 'xx') for r in results)}")
