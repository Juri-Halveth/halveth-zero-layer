"""Exercise the unmodified scan loop at large heights without network traffic.

This is a cost model. It has no publications, cryptographic operations,
station or install decision. No view from this harness leaves the process.
"""
from collections import Counter
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zl004_devchain_integration import GENESIS, ISSUER, GROUP, demo, q


class EmptyHistory:
    """Indexed, synthetic headers with an empty event vector at every height."""
    def __init__(self, height):
        self.height = height
        self.calls = Counter()
        self.head_reads = 0

    @staticmethod
    def block(n):
        return "0x" + (format(n, "064x") if n else GENESIS.hex())

    def call(self, method, params=()):
        self.calls[method] += 1
        if method == "chain_getBlockHash":
            return self.block(params[0])
        if method == "chain_getHeader":
            if params:
                n = int(params[0], 16)
                return {"number": hex(n), "parentHash": self.block(n - 1)}
            self.head_reads += 1
            return {"number": hex(self.height - (self.head_reads == 1))}
        if method == "state_getRuntimeVersion":
            return {"specVersion": 153, "transactionVersion": 6}
        if method == "state_getStorage":
            return "0x00"
        if method == "system_chain":
            return "Quantus DevNet"
        if method == "system_health":
            return {"peers": 0, "isSyncing": False, "shouldHavePeers": False}
        if method == "chain_getFinalizedHead":
            return self.block(self.height)
        raise AssertionError(method)


def measure(height):
    transport = EmptyHistory(height)
    start = time.perf_counter_ns()
    view = q.observe(transport, None, None, genesis=GENESIS, issuer=ISSUER,
                     group=GROUP, target=demo.TARGET, policy=demo.POLICY,
                     keys=b"", catalog=[], progress_wait=0)
    duration = time.perf_counter_ns() - start
    count = sum(transport.calls.values())
    if (view["best"] != height or count != 4 * height + 8
            or transport.calls["state_getStorage"] != height or view["seen"]):
        raise AssertionError("unexpected full scan count")
    return dict(blocks=height, method_counts=transport.calls, calls=count, elapsed_ns=duration)


if __name__ == "__main__":
    print(json.dumps({"schema": "halveth-observe-count-v1",
                      "transport": "in-process empty journal", "network_calls": 0,
                      "samples": [measure(n) for n in (100, 1000, 10000, 100000, 600000)
                                  for _ in range(3)]}, indent=2))
