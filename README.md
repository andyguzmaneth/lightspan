# lightspan

> ⚠️ **Experimental.** Early prototype under active development. The trace schema,
> APIs, and output may change without notice. Not production-ready — use for
> exploration only.

A waterfall trace for Ethereum light-client requests — see where the time (and the round-trips) go.

A single light-client read (`eth_call`, `eth_getBalance`, …) quietly fans out into
sync-committee verification, header fetches, `eth_getProof` round-trips, Merkle
verification, and local EVM execution. `lightspan` instruments that lifecycle and
renders it as a browser-devtools-style waterfall, so you can see **where latency
lives** and **how many round-trips each request costs** — the latter being a
metadata-leak surface, not just a performance concern.

![status](https://img.shields.io/badge/status-M0%20complete-blue)

## Why

- **Performance (primary):** find the slow phase in a light-client request.
- **Privacy (Reads):** every proof round-trip to a full node is a metadata leak.
  Counting and visualizing them makes the read-path attack surface legible.
- **Education:** make "what a light client actually does" visible in one picture.

## Try it now (no node required)

```
open renderer/index.html          # renders the embedded eth_call trace on load
```

Then drag any file from `fixtures/` onto the page (or use the file picker) to view
the other methods. Toggle the **consensus track** checkbox to show/hide background
sync.

Export a trace to Perfetto:

```
python3 converter/to_perfetto.py fixtures/eth_call.json out.perfetto.json
# then open out.perfetto.json at https://ui.perfetto.dev
```

## Repo layout

```
SPEC.md                    # the design — read this first
schema/lightspan.schema.json   # trace format (JSON Schema, v0.1)
fixtures/                  # realistic sample traces, one per supported method
renderer/index.html        # single-file HTML waterfall (no build, no deps)
converter/to_perfetto.py   # lightspan trace -> Chrome Trace Event Format
```

## Status

**M0 complete** — schema, fixtures, HTML renderer, and Perfetto converter all work
against sample data, entirely offline. Next: **M1** (Helios instrumentation spike),
then M2/M3 (real traces from a live Helios). See [`SPEC.md`](./SPEC.md) §9.

## Supported methods (v1)

`eth_call`, `eth_getBalance`, `eth_getCode`, `eth_getStorageAt`,
`eth_getTransactionCount`.

## License

Dual **MIT OR Apache-2.0** (Rust ecosystem norm; matches Helios).
