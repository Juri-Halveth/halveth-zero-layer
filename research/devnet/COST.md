# Cost of the full Quantus history scan

At 600,000 blocks, three successful observations require **at least
7,200,024 direct JSON-RPC requests** at a fixed height. The large-height
experiment counted calls in memory. The actual DevNet measurements below
sample heights between 1 and 350. The current adapter remains limited to DevNet.

[Machine-readable samples](samples.json) · [Run the DevNet demo](README.md)
· [Observer source](../../pilot/quantus_floor.py)

## Derivation for 45fd171

Let N be the best block number captured after observing progress and P the
number of subsequent best-header polls after the initial header read. A
successful scan has P ≥ 1. The adapter starts at block 1 on every call.

| Operation | Direct HTTP calls |
| --- | ---: |
| Chain name, health, genesis and first best header | 4 |
| Poll until the best height increases | P |
| Finalized head and its header | 2 |
| Block hash, header, runtime version and event storage for each height | 4N |
| Recheck canonical hash at the observed finalized height | 1 |
| **Total per successful observation** | **4N + 7 + P** |

A new successful [installation](../../pilot/node_update.py) invokes the
gate once in `accept` and twice in `finish`. Its three observed heights can
differ. The exact direct count is therefore
`4 × (N1 + N2 + N3) + 21 + P1 + P2 + P3`. At constant N and one poll per
gate the lower bound is `12N + 24`. Early rejection can terminate sooner.

The direct count excludes any WebSocket requests from the CLI, RPC calls by the
publisher or the independent evidence collector, and local Rust processes.
The observer also verifies each catalog certificate once per observation and
may launch the CLI for every block whose event bytes contain the issuer.
Response lengths, event frequency and catalog size affect time independently
of N. A three-gate path with a single catalog entry runs the floor signature
verifier three times. The current station catalog accepts up to 1,024 entries.
Each complete certificate is 34,639 bytes and must be available locally.

## Live loopback measurements

On 12 December 2026 [measure.py](measure.py) wrapped `Rpc.call` and ran the
unchanged observer three times before publication and three times after
finalization. The test used WSL2 Linux x86-64, Python 3.14.4, one local
Quantus DevNet v1.0.10 node and a shared host with other build work.
The issuer event appeared in block 12. The post-publication catalog held one
real dual-signed certificate. The six samples are separate observations.

| Phase | N | P | Direct HTTP calls | Scan window, ms | Full observation, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before | 1 | 5 | 16 | 2.8 | 2,611.2 |
| Before | 2 | 2 | 17 | 34.0 | 1,047.1 |
| Before | 3 | 1 | 20 | 35.3 | 544.4 |
| After | 312 | 2 | 1,257 | 715.9 | 1,744.3 |
| After | 314 | 2 | 1,265 | 977.7 | 2,000.2 |
| After | 317 | 1 | 1,276 | 827.1 | 1,344.8 |

The scan window runs from the first block hash request through the return
of the last event storage read. It includes any intervening CLI work.
The total uses `time.perf_counter_ns()` around `observe`, including polling,
verification and the final check. Counter and timing overhead are included.
The three later observations took **5.089 s combined** and sent **3,798**
direct HTTP calls. These timings omit installation, package I/O and SQLite.
The first sample illustrates why a longer wait for a new block can dominate
a short scan.

A second run started a new node and used a clean build of the patched
publisher. Its issuer event appeared in block 16. The same observer and
meter produced the following six samples, stored under
`rebuilt_publisher_run` in the same JSON file.

| Phase | N | P | Direct HTTP calls | Scan window, ms | Full observation, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before | 3 | 2 | 21 | 23.6 | 1,041.1 |
| Before | 4 | 3 | 26 | 23.4 | 1,531.3 |
| Before | 5 | 1 | 28 | 24.0 | 528.2 |
| After | 347 | 2 | 1,397 | 661.8 | 1,684.4 |
| After | 348 | 4 | 1,403 | 746.5 | 2,766.3 |
| After | 350 | 5 | 1,412 | 624.0 | 3,141.4 |

These last three observations total **4,212** direct HTTP calls and
**7.592 s**. The different poll counts and concurrent host workloads
preclude attributing the timing difference to the publisher build.
All twelve live samples matched the direct count formula. They do not
establish production latency.

## Controlled count at larger heights

Run `python3 -B research/devnet/count_scan.py` from the repository root.
It executes the existing observer with synthetic indexed headers, an empty
event vector, an empty catalog and a single progress poll. It has no network
access or signing step. Three runs at each height check the actual method
counts and exercise the Python loop. Times include in-process response
construction. The sum column counts those three runs.

| Blocks | Calls per run | Calls across three runs | Median in-process time, ms |
| ---: | ---: | ---: | ---: |
| 100 | 408 | 1,224 | 0.387 |
| 1,000 | 4,008 | 12,024 | 3.220 |
| 10,000 | 40,008 | 120,024 | 26.754 |
| 100,000 | 400,008 | 1,200,024 | 267.164 |
| 600,000 | 2,400,008 | 7,200,024 | 1,611.831 |

This establishes linear call growth. A mainnet duration cannot be inferred
from the in-process times. As a sensitivity calculation only, a mean service
time of 1 ms per sequential HTTP call would consume about two hours for
7,200,024 calls before additional work. No mainnet RPC was contacted.

## Operating boundary

Each observation needs historical runtime and event state back to genesis.
The demo starts an archive node. Loss of required state, a stalled best head,
an unknown issuer publication or an unverified certificate can block
installation. The best head can advance while the scan runs. The final
canonicality check at the captured height does not bound how far the world
has moved on. A single operator-controlled node cannot establish distributed
freshness. The current implementation has no incremental checkpoint or
automatic distribution of certificates. No mainnet use was evaluated.
