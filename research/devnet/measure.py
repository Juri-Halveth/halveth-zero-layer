"""Count the adapter's direct JSON-RPC calls on the isolated demonstration node."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import zl004_devchain_integration as scenario
from zl004_devchain_integration import demo, q, station


class Meter(q.Rpc):
    def __init__(self):
        super().__init__("http://127.0.0.1:9945")
        self.calls = Counter()
        self.start_scan = self.end_scan = None
        self.prefixes = {}

    def call(self, method, params=()):
        # The unchanged observer begins its scan at block 1. Its final
        # canonicality check is a further getBlockHash outside the scan.
        if method == "chain_getBlockHash" and params == [1] and self.start_scan is None:
            self.start_scan = time.perf_counter_ns()
        self.calls[method] += 1
        value = super().call(method, params)
        if method == "state_getStorage":
            self.end_scan = time.perf_counter_ns()
            n = self.calls[method]
            if n & (n - 1) == 0:
                self.prefixes[n] = self.end_scan - self.start_scan
        return value


def main(phase, output):
    if phase == "before":
        keys, _ = demo.signed()
        catalog = []
        expected = (0, 0, 0)
    elif phase == "after":
        catalog = station._catalog(output / "run/certificates")
        keys, _ = demo.signed()
        expected = (1, 0, 1)
    else:
        raise ValueError("expected before or after")
    with (output / f"timing-{phase}.jsonl").open("x", encoding="utf-8") as log:
        for index in range(3):
            meter = Meter()
            stamp = datetime.now(timezone.utc).isoformat()
            start = time.perf_counter_ns()
            view = q.observe(meter, Path("/opt/reader"), "ws://127.0.0.1:9945",
                             genesis=scenario.GENESIS, issuer=scenario.ISSUER,
                             group=scenario.GROUP, target=demo.TARGET, policy=demo.POLICY,
                             keys=keys, catalog=catalog)
            total = time.perf_counter_ns() - start
            n = view["best"]
            calls = sum(meter.calls.values())
            polls = meter.calls["chain_getHeader"] - n - 2
            if (n < 1 or view["minimum"] != expected or view["sequence"] != len(catalog)
                    or polls < 1 or calls != 4 * n + 7 + polls
                    or meter.calls["state_getStorage"] != n
                    or meter.calls["state_getRuntimeVersion"] != n
                    or meter.calls["chain_getBlockHash"] != n + 2):
                raise AssertionError("unexpected view or direct RPC accounting")
            row = dict(schema="halveth-observe-timing-v1", phase=phase, index=index,
                       utc=stamp, best=n, finalized=view["finalized"], sequence=view["sequence"],
                       minimum=view["minimum"], calls=meter.calls, direct_http=calls, polls=polls,
                       total_ns=total, scan_to_last_storage_ns=meter.end_scan - meter.start_scan,
                       prefix_ns=meter.prefixes)
            print(json.dumps(row, sort_keys=True), file=log, flush=True)
            print(f"{phase} best={n} http={calls} elapsed={total / 1e9:.3f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
