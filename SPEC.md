# lightspan — Spec

status: **draft (pending final sign-off)**
version: 0.1
last updated: 2026-07-09

A waterfall trace for Ethereum light-client requests. Instrument a light client's
request lifecycle, emit a typed trace, and render it as a browser-devtools-style
waterfall so you can see **where the time goes** — with round-trip / endpoint
metadata riding along for free.

---

## 1. Why

A single light-client read (`eth_call`, `eth_getBalance`, …) is not one operation.
It fans out into header resolution, one or more `eth_getProof` round-trips to an
untrusted execution RPC, Merkle verification against a verified state root, and
(for `eth_call`) local EVM execution. Today that cost is invisible — you see a
latency number, not *what it was spent on*.

`lightspan` makes the lifecycle legible:

- **Primary — performance:** find the slow phase. Is it network round-trips
  (`fetch_proofs`), signature/Merkle verification (`verify_proofs`), or EVM
  execution (`evm_execute`)? Optimization needs this breakdown.
- **Secondary — privacy (Reads):** the same trace exposes how many round-trips a
  request costs and which endpoints it touches. That is a metadata-leak surface,
  and it falls out of the perf data at no extra cost.
- **Tertiary — education:** one picture of "what a light client actually does."

## 2. Users & primary use case

- **Primary:** engineers optimizing / understanding a light client (starting with
  Helios), including the Reads team.
- **Primary use case:** run a read request through an instrumented Helios, get a
  waterfall showing the per-phase timing breakdown; open it in a browser or in
  Perfetto.

## 3. Goals / Non-goals

**Goals**
- Per-request waterfall with a correct phase breakdown for the 5 target methods.
- Two render targets from one trace: a self-contained HTML report and a Perfetto
  (Chrome Trace) export.
- Capture and render are decoupled: emitter runs where the client runs (a VM);
  the renderer runs anywhere (incl. the 8 GB Air) against a trace file.
- Perf-first, but each span carries enough metadata to derive privacy counters.

**Non-goals (v1)**
- Not a general APM / distributed tracing system.
- Not multi-client on day one (Helios first; schema stays client-agnostic so
  other clients *can* emit it later).
- No live streaming UI — v1 renders a finished trace file, not a live feed.
- No cross-machine clock sync (single-process monotonic clock only).

## 4. Scope

- **Client:** Helios (Rust) first.
- **Methods (v1):** `eth_call`, `eth_getBalance`, `eth_getCode`,
  `eth_getStorageAt`, `eth_getTransactionCount`.
- **Tracks:** `request` (per-RPC lifecycle) and `consensus` (background sync);
  the consensus track is **toggleable** in the renderer.

## 5. Trace model

### 5.1 Span tree (request track)

```
▸ rpc_request  (root)                                     attrs: method, block
   ├─ resolve_head        header already verified? else fetch     kind: net|cpu
   ├─ build_access_list    eth_createAccessList (eth_call only)    kind: net
   ├─ fetch_proofs         N × eth_getProof                        kind: net
   │    ├─ getProof(acct A)                                        kind: net
   │    └─ getProof(acct B) …                                      kind: net
   ├─ verify_proofs        Merkle-verify vs state root             kind: cpu
   └─ evm_execute          revm over verified state (eth_call)     kind: cpu
```

### 5.2 Span tree (consensus track — background)

```
▸ consensus_sync (root)
   ├─ bootstrap        checkpoint → LightClientBootstrap           kind: net+cpu
   ├─ update_fetch     LightClientUpdate                           kind: net
   └─ bls_verify       sync-committee signature verify             kind: cpu
```

### 5.3 lightspan trace schema (v0.1)

```jsonc
{
  "lightspan_version": "0.1",
  "client":      { "name": "helios", "version": "<semver-or-git>" },
  "captured_at": "<ISO-8601, stamped by emitter host>",
  "clock":       "monotonic_ns",
  "tracks": [
    { "id": "request",   "label": "RPC Requests" },
    { "id": "consensus", "label": "Consensus Sync" }
  ],
  "spans": [
    {
      "id":       "s1",
      "parent":   null,
      "track":    "request",
      "name":     "rpc_request",
      "kind":     "root",          // root | net | cpu | wait
      "start_ns": 0,
      "dur_ns":   148000000,
      "attrs":    { "method": "eth_call", "block": "0x..." }
    },
    {
      "id":       "s2",
      "parent":   "s1",
      "track":    "request",
      "name":     "fetch_proofs.getProof",
      "kind":     "net",
      "start_ns": 12000000,
      "dur_ns":   48000000,
      "attrs": {
        "host":       "mainnet.infura.io",
        "rpc_method": "eth_getProof",
        "req_bytes":  312,
        "resp_bytes": 4096,
        "account":    "0x..."
      }
    }
  ]
}
```

- `kind` drives the perf view (net vs cpu time). `net` spans carry `host`,
  `rpc_method`, `req_bytes`, `resp_bytes` → the privacy counters.
- `start_ns` is relative to trace start (t=0). Clock is a single-process
  monotonic source; no wall-clock correlation across machines.

### 5.4 Derived metrics (computed by the renderer, not stored)

- `total_dur`, and time split by `kind` (network vs CPU).
- `round_trips` = count of `net` spans (or of `getProof` spans).
- `distinct_endpoints` = unique `host` across `net` spans.
- `bytes_in` / `bytes_out` = sum of resp/req bytes.

## 6. Architecture

```
┌────────────── on a VM (runs Helios) ──────────────┐    ┌── anywhere (incl. Air) ──┐
│  Helios + lightspan instrumentation                │    │  renderer                 │
│     └─ emits  lightspan.json  ─────────────────────┼────┼─▶ render (single-file HTML)│
│                                                     │    │  converter                │
│                                                     │    │     lightspan.json        │
│                                                     │    │        └─▶ Perfetto JSON  │
└─────────────────────────────────────────────────── ┘    └───────────────────────────┘
```

Three components:

1. **Emitter** (Rust) — produces `lightspan.json` from a running Helios. See §7.
2. **Renderer** (single-file HTML + vanilla JS/SVG, no build) — reads
   `lightspan.json`, draws the waterfall, shows derived metrics, toggles the
   consensus track.
3. **Converter** (small script) — `lightspan.json` → Chrome Trace Event Format
   for Perfetto / `chrome://tracing`.

## 7. Delivery / instrumentation approach

**Resolved by M1 spike (see [`DECISION.md`](./DECISION.md)): minimal patch-set.**
Layer-only was ruled out — Helios ships `tracing` as a dependency but has **no
`#[instrument]` spans** at any phase boundary, so there is nothing for a Layer to
consume. The patch stays thin because alloy's transport already stacks layers (net
metadata via a `LightspanLayer` beside `RetryBackoffLayer`) and phases are added as
attribute macros. Original reasoning retained below for context.

**Original plan: try a pure `tracing` Layer first; fork only if too coarse.**

1. **Spike (do first):** read Helios source. Determine (a) which spans/events it
   already emits via the `tracing` crate, and (b) whether they sit at our phase
   boundaries and carry (or can carry) net metadata (host, bytes).
2. **If existing spans suffice:** ship `lightspan-layer`, a standalone `tracing`
   subscriber Layer that consumes Helios's spans and writes `lightspan.json`.
   Zero Helios edits.
3. **If too coarse (expected for `req_bytes`/`resp_bytes`/per-proof host):** fall
   back to a **minimal patch-set** on a pinned Helios rev, adding spans only at
   the proof-fetch / HTTP-client boundary. Keep the patch thin and documented.

**Known tension:** full net metadata (host + bytes) likely can't come from
Helios's existing spans, so the fork/patch fallback is the probable outcome for a
complete v1. The spike decides how much patching is needed and is the first task.

## 8. Rendering

- **HTML report:** one `report.html`, no npm/build. SVG bars, hover for span
  attrs, a metrics header (total, net vs cpu, round-trips, endpoints, bytes), and
  a checkbox to show/hide the consensus track.
- **Perfetto:** converter emits Chrome Trace JSON; open in
  [ui.perfetto.dev](https://ui.perfetto.dev). Privacy attrs ride in `args`.

## 9. Milestones

**v1 — "it works" (target):** all 5 methods traced, **both** renderers (HTML +
Perfetto), consensus track toggle.

Ordered to de-risk the format before the node wiring:

- **M0 — schema + fixtures (no node; buildable on the Air). ✅ DONE.** Schema v0.1
  locked (`schema/`), realistic fixture per method (`fixtures/`), single-file HTML
  renderer (`renderer/index.html`) + Perfetto converter (`converter/`), all
  working offline.
- **M1 — Helios spike. ✅ DONE.** Source reviewed at pinned rev; outcome resolved
  to the **patch-set** branch (Helios has `tracing` as a dep but zero
  `#[instrument]` spans, so Layer-only can't produce the waterfall). Phase model
  in §5.1 validated against real code. See [`DECISION.md`](./DECISION.md).
- **M2 — emitter.** Implement the chosen path; produce real `lightspan.json` from
  a live Helios on a VM for `eth_call`. **Blocked: needs a node.**
- **M3 — all 5 methods + consensus track.** Extend emitter; verify renderer
  toggle against real traces. **Blocked: needs a node.**
- **v1 = M0–M3 complete.**

## 10. Open risks / to confirm during spike

- Does Helios's `tracing` output expose per-`getProof` boundaries and net bytes?
  (Drives §7 outcome.)
- Does Helios use `eth_createAccessList`, or discover touched state another way?
  Adjust the `build_access_list` span accordingly.
- Alloy vs ethers HTTP layer — where to hook for `req_bytes`/`resp_bytes`.
- Async/concurrent proof fetches: spans may overlap; renderer must lay out
  overlapping siblings correctly (lanes), not assume strict sequencing.

## 11. License

Dual **MIT OR Apache-2.0** (Rust ecosystem norm; matches Helios).
