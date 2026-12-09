"""T3 greedy parity runner: sends the SAME deterministic prompt as conc_test.py (seed 1000+i)
to one server and saves the FULL completion text. usage:
  python parity_test.py <port> <approx_prompt_tokens> <max_tokens> <outfile> [prompt_index]
"""
import json, random, sys, time, urllib.request

port, ptoks, max_tokens, outfile = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
idx = int(sys.argv[5]) if len(sys.argv) > 5 else 0
URL = f"http://127.0.0.1:{port}/v1/chat/completions"
WORDS = ("river stone lamp orchard copper window harbor meadow lantern violet engine quarry signal "
         "garden ladder timber marble falcon cobalt canyon thistle pepper saddle velvet").split()


def filler(rng, n_words):
    return " ".join(rng.choice(WORDS) for _ in range(n_words))


def make_prompt(i):
    rng = random.Random(1000 + i)
    words = int(ptoks * 0.75)
    c1, c2 = f"ALPHA-{rng.randint(10000, 99999)}", f"OMEGA-{rng.randint(10000, 99999)}"
    half = words // 2
    text = (f"Secret code one is {c1}. " + filler(rng, half) + f" Secret code two is {c2}. " + filler(rng, words - half))
    q = ("\n\nWhat are secret code one and secret code two? Answer with just the two codes, then write a "
         "long Python program implementing a small inventory system with classes and tests.")
    return text + q, c1, c2


prompt, c1, c2 = make_prompt(idx)
body = {"model": "x", "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
        "temperature": 0, "stream": True, "chat_template_kwargs": {"enable_thinking": False}}
req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
t0 = time.time(); ttft = None; text = ""; usage = None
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
                text += d
t1 = time.time()
with open(outfile, "w", encoding="utf-8") as f:
    f.write(text)
print(json.dumps(dict(ttft=round(ttft or 0, 2), total=round(t1 - t0, 2),
                      prompt_tokens=(usage or {}).get("prompt_tokens"), completion_tokens=(usage or {}).get("completion_tokens"),
                      decode_tps=round(((usage or {}).get("completion_tokens", 0)) / max(1e-6, (t1 - t0 - (ttft or 0))), 1),
                      recall=f"{int(c1 in text)}{int(c2 in text)}", chars=len(text))))
