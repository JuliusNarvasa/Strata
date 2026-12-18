"""T5 rewind test: three sequential requests on one server:
  1. prompt P1 (~24K tokens, needles A1/A2)
  2. prompt P2 sharing P1's first ~half but diverging in the middle (own needles B1/B2)
  3. prompt P1 again
Saves each full answer. The engine must rewind its KV to the shared prefix between requests.
usage: python t5_rewind_test.py <port> <approx_prompt_tokens> <max_tokens> <outfile_prefix>
"""
import json, random, sys, time, urllib.request

port, ptoks, max_tokens, prefix = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
URL = f"http://127.0.0.1:{port}/v1/chat/completions"
WORDS = ("river stone lamp orchard copper window harbor meadow lantern violet engine quarry signal "
         "garden ladder timber marble falcon cobalt canyon thistle pepper saddle velvet").split()


def filler(rng, n_words):
    return " ".join(rng.choice(WORDS) for _ in range(n_words))


def make(kind):
    rng = random.Random(1000)
    words = int(ptoks * 0.75)
    c1 = f"ALPHA-{rng.randint(10000, 99999)}"
    half = words // 2
    head = f"Secret code one is {c1}. " + filler(rng, half)
    if kind == "P1":
        c2 = f"OMEGA-{rng.randint(10000, 99999)}"
        tail = f" Secret code two is {c2}. " + filler(rng, words - half)
    else:  # P2: the SAME head (same rng stream), then a divergent tail with different needles
        rng2 = random.Random(7000)
        c2 = f"OMEGA-{rng2.randint(10000, 99999)}"
        tail = (f" The second code is {c2}. " + filler(rng2, words - half))
    q = ("\n\nWhat are the two secret codes? Answer with just the two codes, then write a "
         "long Python program implementing a small inventory system with classes and tests.")
    return head + tail + q, c1, c2


def send(body, tag):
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
    with open(f"{prefix}-{tag}.txt", "w", encoding="utf-8") as f:
        f.write(text)
    print(json.dumps(dict(run=tag, ttft=round(ttft or 0, 2), total=round(t1 - t0, 2),
                          prompt_tokens=(usage or {}).get("prompt_tokens"), chars=len(text))))


for kind in ("P1", "P2", "P1"):
    prompt, c1, c2 = make(kind)
    body = {"model": "x", "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0, "stream": True, "chat_template_kwargs": {"enable_thinking": False}}
    send(body, kind)
    # verify needles present in the saved answer
    txt = open(f"{prefix}-{kind}.txt", encoding="utf-8").read()
    print(f"{kind}: needle1={int(c1 in txt)} needle2={int(c2 in txt)} (true: {c1} {c2})")

# T5b: force the REWIND (restore_prefix) path: grow the session (multi-turn, ~26K tokens parked),
# then send the SHORT original P1 again - the checkpoint is longer than the prompt, so the engine
# must restore only the prompt's prefix of the parked KV (Phase 9's conversation_kv_restore_prefix).
prompt_p1, c1, c2 = make("P1")
answer = open(f"{prefix}-P1.txt", encoding="utf-8").read()
multi = {"model": "x", "max_tokens": 64, "temperature": 0, "stream": True,
         "chat_template_kwargs": {"enable_thinking": False},
         "messages": [{"role": "user", "content": prompt_p1},
                      {"role": "assistant", "content": answer},
                      {"role": "user", "content": "Repeat only the two secret codes, nothing else."}]}
send(multi, "MULTI")
multi_txt = open(f"{prefix}-MULTI.txt", encoding="utf-8").read()
print(f"MULTI: needle1={int(c1 in multi_txt)} needle2={int(c2 in multi_txt)}")
send({"model": "x", "messages": [{"role": "user", "content": prompt_p1}], "max_tokens": max_tokens,
      "temperature": 0, "stream": True, "chat_template_kwargs": {"enable_thinking": False}}, "REGRESS")
reg_txt = open(f"{prefix}-REGRESS.txt", encoding="utf-8").read()
print(f"REGRESS: needle1={int(c1 in reg_txt)} needle2={int(c2 in reg_txt)}")
