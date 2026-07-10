# lightspan

A waterfall trace for Ethereum light-client requests — see where the time (and the round-trips) go.

A single light-client read (`eth_call`, `eth_getBalance`, …) quietly fans out into
sync-committee verification, header fetches, `eth_getProof` round-trips, Merkle
verification, and local EVM execution. `lightspan` instruments that lifecycle and
renders it as a browser-devtools-style waterfall, so you can see **where latency
lives** and **how many round-trips each request costs** — the latter being a
metadata-leak surface, not just a performance concern.

> Status: **spec phase.** See [`SPEC.md`](./SPEC.md). Nothing is built yet.

## Why

- **Performance:** find the slow phase in a light-client request.
- **Privacy (Reads):** every proof round-trip to a full node is a metadata leak.
  Counting and visualizing them makes the read-path attack surface legible.
- **Education:** make "what a light client actually does" visible in one picture.

## License

Dual **MIT OR Apache-2.0** (Rust ecosystem norm; matches Helios).
