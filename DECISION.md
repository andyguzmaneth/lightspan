# M1 — Helios instrumentation spike: DECISION

date: 2026-07-09
helios pinned rev: `43a8c9f3cdda41a6f383c4db41d9a83f102638b1` (2026-06-22, "chore: disable unused jsonrpsee client transports #804")
method: read-only source review of `github.com/a16z/helios` @ pinned rev

---

## Question (from SPEC §7)

Can we emit `lightspan.json` from a **pure `tracing` subscriber Layer** consuming
Helios's *existing* spans (no Helios edits), or do we need a fork/patch?

## Decision

**Minimal patch-set on a pinned Helios rev.** Layer-only is not viable; a thin,
localized patch (~3 files) is. Rationale below is evidence-based.

## Evidence

| Finding | Location | Implication |
|---|---|---|
| `tracing` is a dependency (+ `tracing-subscriber` env-filter) | `core/Cargo.toml:32`, workspace `Cargo.toml` | The subscriber/Layer plumbing exists; we can attach a custom Layer. |
| **Zero `#[instrument]` attributes** in the whole repo; only ~27 sparse `info!/debug!/warn!` events | repo-wide grep | No spans at our phase boundaries. **Layer-only cannot produce the waterfall** — there are no spans to consume. |
| Helios **does** use `eth_createAccessList` | `execution/providers/rpc.rs:436`, `client/node.rs:238` | `build_access_list` span in SPEC §5.1 is correct. ✅ |
| `get_proof(address, slots)` is the proof-fetch site | `execution/providers/rpc.rs:219` | Clean boundary for the `fetch_proofs` / `getProof` spans. |
| Proofs fetched **concurrently in batches** (`chunks(PARALLEL_QUERY_BATCH_SIZE)` + `join_all`) | `execution/providers/rpc.rs:468,475` | Confirms SPEC §10 risk: sibling `getProof` spans **overlap**; renderer must lane them (already does — one row per span). ✅ |
| Proof verification is pure CPU fns | `execution/proof.rs` (`verify_account_proof`, `verify_storage_proof`, `verify_code_hash_proof`) | Clean boundary for `verify_proofs` spans. |
| Transport = alloy RPC client with a **stacked layer**: `ClientBuilder::default().layer(RetryBackoffLayer::new(..)).http(url)` | `execution/providers/rpc.rs:78,96` | We can add `.layer(LightspanLayer::new(..))` right beside the retry layer — **the clean hook for host / rpc_method / req_bytes / resp_bytes / net timing**. |
| Two execution architectures exist: direct RPC (`providers/rpc.rs`) and `verifiable_api.rs` | `execution/providers/` | **v1 targets the direct RPC provider.** Verifiable-API mode is out of scope for v1. |

## The patch (what we actually change)

Three localized edits, behind a `lightspan` cargo feature:

1. **Net metadata — alloy transport layer.** Add `LightspanLayer`, a `tower`-style
   alloy transport layer, inserted next to `RetryBackoffLayer` at
   `execution/providers/rpc.rs:78` and `:96`. It records per-request: `host`,
   `rpc_method`, `req_bytes`, `resp_bytes`, start/dur. This is where the privacy
   counters come from — unavailable any other way.

2. **Logical phase spans.** Add spans (via `tracing::info_span!` or `#[instrument]`)
   at:
   - `create_access_list` → `build_access_list` (rpc.rs)
   - `get_proof` batch loop → `fetch_proofs` (parent) + one child per `getProof`
     (rpc.rs:219/468)
   - `verify_*` fns → `verify_proofs` (proof.rs)
   - revm execution in `node.rs` create/call path → `evm_execute`
   - request entry in `client/node.rs` → `rpc_request` (root, carries `method`)

3. **Emitter — tracing Layer.** A `tracing_subscriber::Layer` that consumes the
   spans from (2), correlates the transport events from (1) by span id, and writes
   `lightspan.json` (schema v0.1). Consensus-track spans come from the consensus
   client sync path (bootstrap/update/bls_verify) — same mechanism, `track:
   "consensus"`.

Consensus track spans map to the consensus sync module (bootstrap / LightClientUpdate
/ sync-committee BLS verify).

## Why not layer-only, restated

The whole premise of layer-only is "Helios already emits usable spans." It does
not — no `#[instrument]`, no span! at any phase boundary, and the sparse log events
carry no timing/bytes. So (1) and (2) are unavoidable to hit the SPEC's "full net
metadata" bar. The good news: the alloy transport already stacks layers, so (1) is
~2 lines at 2 call sites, and (2) is attribute macros. The patch stays thin.

## Impact on SPEC

- §5.1 phase model validated against real code (access-list + parallel proofs +
  verify + evm all present).
- §10 "async/concurrent proof fetches overlap" **confirmed** (`chunks` + `join_all`).
  Renderer's one-row-per-span layout already handles it.
- §7 outcome resolves to the **patch-set** branch, not the Layer-only branch.

## Next (M2) — blocked on a node

Implement the patch on the pinned rev, build with `--features lightspan`, point a
live Helios at an RPC endpoint, capture a real `eth_call` trace, and diff its shape
against `fixtures/eth_call.json`. Requires running Helios (a VM, not the 8GB Air).
