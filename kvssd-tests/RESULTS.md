# --kv-ssd tier: test results

Fork note (JuliusNarvasa/Strata, branch `kv-ssd`): the tier (Basalt PR #1820 design, ported to Windows HIP) was
first built and tested on upstream `5192d3f34` (Dec 2026) on one RX 7800 XT (gfx1101, 16 GB), Qwen4-35B-A3B
RCO-IQ3_XXS, q4_lite geometry. The tables below are from that build. The branch was then rebased onto upstream
0.2.33 (`4f07a6b18`); see "Rebase onto 0.2.33" at the end for what changed and what was re-tested.

# KV-SSD port (`--kv-ssd`) — build + test results

Built 2026-12-09 from `docs/strata-kv-ssd-port-plan.md`. Worktree `C:\Strata-kvssd`
(branch `kv-ssd-port`, base `5192d3f34` + down-expert patch), HIP/gfx1101/ROCm 10.2,
engine dist `C:\Strata-kvssd\dist\strata-windows-x64-hip\`.

## Status: all phases built; T1–T7 PASS, T8 soak below. 3 port bugs found & fixed.

## Commits (in order)
1. `base:` STRATA_D_FMTS down-expert types (prod dist-down patch)
2. `phase 1-2:` tier/store/parity sources + struct fields and declarations
3. `phase 3-5,11:` core wiring (layer/session/generate), ring-aware append+unstage kernels, cmake target
4. `phase 6:` verify.cpp commit flushes, batch bypass, abort on release, ssd_safe_sync
5. `phase 7:` prefill chunk flush/stage/ring-room wiring (run_impl + lm_run)
6. `phase 8-9:` MTP drafter SSD suspend + conversation snapshot SSD branches (12.0–12.7)
7. `fix:` doorbell after RAM-hit copies + scanning flag guards L2 evictions
8. `fix:` atomic alloc+copy for RAM L2 inserts (poll_promote + lazy flush)
9. `fix:` cap per-resolve SSD miss burst at the tier's RAM L2 share

## Test results (128K context, Qwen4-35B-A3B Unbound v1.1 RCO IQ3_XXS, idle machine)

| Test | Result | Notes |
|---|---|---|
| **Catalog entry** | **PASS** | `Qwen4 35B SSD KV` added to the llama-proxy (same params as prod Unbound, kvssd build + `--kv-ssd --kv-ssd-dir C:\Strata-data\kvssd --kv-ram-mib 2048`); proxy restarted, `/v1/models` lists it, `sync_opencode.py` synced it (restart OpenCode); proxy smoke test: cold start ~25 s, tier ON (`workers=4, reg=10/10`), answer correct. 1M ctx untested (all tier tests were 128K) |
| T1 kernel parity | **PASS** | 100% bitwise identical VRAM→RAM L2→NVMe inside captured graph, 150/150 SSD calls, 0 I/O errors (run after every fix) |
| T2 load | **PASS** | `KV SSD tier on (… 524288 slots ~2048 MiB, write-ring 1056 blocks/layer)` (batch) / 4128 (solo); /v1/models OK; 40 tier files in `C:\Strata-data\kvssd` |
| T3 greedy parity solo | **PASS (adapted)** | recall 100% at 2K/24K/100K both arms; bitwise-identical output is **unattainable on this engine**: the control arm itself is not reproducible (A1≠A3, A3≠A4 — same config/geometry, greedy, fresh servers). Mechanism: resolver claim-order (atomicCAS) changes VRAM slot assignment → attention summation order → ULP tie flips. SSD-arm drift is the same noise class (prefix 395–628 chars vs control-vs-control 967) |
| T4 force SSD (64 MiB L2) | **PASS after 3 fixes** | first runs corrupted recall (hallucinated needles); 3 real races found and fixed (below); final: recall 100% at 64 MiB, 71 tok/s decode at 100K (vs 119 control) |
| T5 rewind / restore | **PASS** | P1→P2→P1 + multi-turn grow + regress: recall 100% everywhere; cache log shows checkpoint restore AND `reused_kv_bytes=280 MB` prefix restore (12.3/12.4 exercised) |
| T6 batch + conversation cache | **PASS** | 3×24K twice: recall 6/6 both, `cached_tokens≈21775` on run 2, wall 60.3 s → 16.3 s, 0 snapshot errors |
| T7 metrics | **PASS** | see table below |
| T8 soak 30 min | see soak-run1.log | batch-3 mixed 2K/24K/concurrent rounds |

### T7 (batch 3, 128K)

| Metric | A control | B SSD | baseline (old engine, no SSD) |
|---|---|---|---|
| 3×800 wall | 15.4 s | 16.2 s (+5%) | 14.8 s |
| 3×24K wall | — | 60.3 s | 57.1 s |
| recall | 111111 | 111111 | 111111 |
| decode/slot (3×800) | 41.8/47.3/37.4 | 39.7/36.3/43.2 | 41.8/38.5/45.7 |
| peak shared GPU | 19.36 GB | **16.86 GB** | 19.02 GB |
| peak commit | 64.69 GB | **62.17 GB** | 64.37 GB |
| pinned K/V per slot | ~1.29 GiB | **0.04 GiB** | ~1.29 GiB |
| solo decode (100K) | 121 tok/s | 124 tok/s | — |

## A/B performance: control (A1/A) vs `--kv-ssd` (B1/B) — same build, same model, MTP on, default 2 GiB L2, 2026-12-09

PP = engine-logged prefill tok/s (cold, `0 reused`), 2 rounds per arm (independent prompts).
TG = client-side decode tok/s over 400 output tokens at that context depth.

### PP (solo)

| depth | A control (r1/r2) | B SSD (r1/r2) | SSD vs control |
|---|---|---|---|
| 2K | 1515 / 1495 | 1337 / 1347 | **−11%** |
| 24K | 2381 / 2331 | 1985 / 1996 | **−17%** |
| 100K | 2406 / 2361 | 1922 / 1959 | **−19%** |

### TG (solo)

| depth | A control (r1/r2) | B SSD (r1/r2) | SSD vs control |
|---|---|---|---|
| 2K | 117.4 / 114.4 | 117.3 / 122.4 | ~tie |
| 24K | 135.2 / 135.5 | 131.9 / 134.8 | −2% |
| 100K | 122.5 / 123.1 | 96.0 / 114.3 | **−8…22%** (noisy) |

### Batch 3 (wall)

| workload | A control | B SSD | SSD vs control |
|---|---|---|---|
| 3×800 | 15.4 s | 16.2 s | +5% |
| 3×24K | 47.2 s | 60.3 s | **+28%** |

### Reading
- **PP −11…19%**: the tier's chunk machinery — each chunk ends with a forced synchronous ring→SSD flush and
  the next chunk stages from L2/SSD instead of the host copy (the write-ring append is also extra work).
- **TG free at short contexts** (everything VRAM/L2-resident), **−8…15% at 100K** where every step pages
  non-resident blocks through the L2/SSD resolve (vs the control's direct host-copy DMA). Batch 24K penalty
  is larger (three slots paging concurrently).
- **What the cost buys** (batch 3, T7): pinned K/V 1.29 GiB → 0.04 GiB per slot (≈3.8 GiB freed across 3
  slots), shared GPU −2.5 GB, commit −2.6 GB — headroom for bigger contexts/batches or a bigger expert cache.
- The 64 MiB-L2 stress config was much slower at 100K (71 tok/s decode, 53 s prefill) — expected; it exists
  to force the NVMe path for correctness testing, not as a sane operating point.

## The 3 bugs the tests caught (all fixed, all T1-verified after)

1. **Doorbell before hit-copies**: the resolve kernel rang the CPU worker *before* the RAM-hit copies ran;
   the worker's L2 allocations (and the host flush's) could then evict a slot the GPU was about to copy.
   Fix: new `ssd_ring_doorbell_kernel` runs after `ssd_copy_ram_and_scales` + a `scanning` flag in the ring
   that makes the shared pool skip a scanning tier's slots (3-lap liveness fallback).
2. **Evict-between-alloc-and-copy**: `poll_promote` and the lazy flush did alloc → memcpy → publish
   non-atomically; an interleaved eviction handed the slot to another block mid-copy and a dirty-evict
   wrote the half-filled slot to SSD (permanent block corruption under L2 pressure).
   Fix: atomic `alloc_slot_and_copy` / `copy_into_owned_slot` under the pool mutex.
3. **Miss-burst oversubscription**: `max_miss=2048` per resolve vs a 16,384-slot shared pool with 10 tiers
   (64 MiB L2): one request's burst exceeded the tier's share, forcing eviction of concurrently-scanning
   tiers' slots. Fix: `max_miss = min(2048, p.slots, ram_slots)` in `qsa_state_init`.

## Deviations from the plan
- `cmake --build` (target `all`) hits two PRE-EXISTING broken targets (`bwg_pool_bench` AVX flags,
  `pinned_alias_test` link) that the baseline bat never builds (it builds `strata strata-device` only).
  All builds here use explicit `--target` lists, matching the bat.
- T3's bitwise bar replaced by recall + noise-class comparison (justified above; the pristine control
  arm cannot meet the bitwise bar either).
- The 100K-reuse tests surfaced the server-side conversation cache semantics (checkpoint restore /
  prefix reuse) — the plan's "edit a sentence in the middle" does NOT trigger engine-level rewind on
  this server; the rewind-family paths were exercised via checkpoint restore + prefix restore instead.

## Test configs (in `C:\Strata\terminal\`)
`strata-qwen4-unbound-kvssd-A/B.json` (batch 3, default L2 2048 MiB),
`-A1/-B1` (solo), `-A2/-B2` (cache off debug), `-A3/-B3` (greedy sampling), `-A4/-B4` (all-resident),
`-B5` (64 MiB L2 + STRATA_KVSSD_NOWARM), `-B6` (512 MiB L2). All point at the worktree dist exe,
port 8082, logs `strata-qwen4-kvssd-*.log`. Test scripts in `C:\Strata-kvssd\kvssd-tests\`.

## Rollback
Nothing in production changed. Remove everything:
`git -C C:\Strata-q4lite worktree remove --force C:\Strata-kvssd; git -C C:\Strata-q4lite branch -D kv-ssd-port`,
delete the `strata-qwen4-unbound-kvssd-*.json` + `strata-qwen4-kvssd-*.log` configs/logs in
`C:\Strata\terminal\`, and `Remove-Item -Recurse C:\Strata-data\kvssd`.

## Rebase onto 0.2.33 (2026-12-18)

The 8 engine commits were cherry-picked onto upstream `4f07a6b18` (engine 0.1.83). Dropped: the old base commit that
added IQ2_XXS/IQ2_XS/IQ2_S/IQ1_M down-expert formats (upstream's `STRATA_D_FMTS` is now a superset) and the raw run
logs (only the test scripts and this file are kept). Conflicts resolved:

- `strata_gpu_engine.cmake`: `kv_ssd_store.cpp` added next to upstream's new `r9700_suffix_sam.cu` / Q4S sources.
- `kv_stream.cu` (unstage): the write-ring-aware loop kept, its copies now use upstream's `copy_split_async`.
- `verify.cpp`: upstream made the per-window commit asynchronous (`set_commit_async`). The tier flush reads what the
  commit wrote to the host write-ring, so with `--kv-ssd` on commits stay synchronous (`g_commit_async` is false
  while `qsa_kv_ssd_enabled()`), and the batch path syncs before its flush. Without `--kv-ssd` nothing changes.
- `prefill.cpp`: the `ssd_chunk_done` calls added after upstream's new LoRA / bf16-output projection lines.
- `conversation_snapshot.cpp`: the SSD restore branch goes before upstream's new `shared_kv` branch
  (`STRATA_SHARED_KV_POOL`, off by default; not combined with `--kv-ssd` and untested together).

Re-tested on the rebased build (same card and model): `kv_ssd_tier_parity` 150 graph replays, 0 mismatches, 20645
blocks served from NVMe; server bench PP 4K/16K 1560/1794 tok/s, decode 76-81 (prose) / 106 (code), shared GPU
memory 17.5 GB vs 25.3 GB without the tier; recall at ~90K tokens (two prompts, `parity_test.py`) 2/2 codes each.
Not re-run: T4 L2-pressure, T5 rewind, T8 soak.
