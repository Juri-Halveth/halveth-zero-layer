#!/usr/bin/env bash
# Run only the existing demo, in a new network and filesystem namespace.
set -euo pipefail
umask 077
if [[ $# != 2 ]]; then
    echo "Usage: bash research/devnet/run.sh TOOL_DIR NEW_OUTPUT_DIR" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/../.." && pwd -P)
tools=$(realpath -e "$1")
mkdir -- "$2"
out=$(realpath -e "$2")
for f in quantus-node publisher reader; do test -x "$tools/$f"; done
for f in verify_update verify_floor verify_revocation examples/{update,floor,revoke}_fixture; do
    test -x "$root/target/release/$f"
done
# No fallback to a host RPC, wallet home or network. The node DB and test
# wallet live in the private tmpfs. Only the new evidence directory persists.
exec bwrap --die-with-parent --unshare-all --new-session --clearenv \
    --setenv PATH /usr/bin:/bin --setenv HOME /tmp/home --setenv LC_ALL C.UTF-8 \
    --setenv QUANTUS_NO_UPDATE_CHECK 1 --setenv RAYON_NUM_THREADS 2 \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt \
    --dev /dev --proc /proc --tmpfs /tmp --dir /app --dir /app/target --dir /opt \
    --ro-bind "$root/pilot" /app/pilot --ro-bind "$root/research" /app/research \
    --ro-bind "$root/target/release" /app/target/release \
    --ro-bind "$tools/quantus-node" /opt/quantus-node \
    --ro-bind "$tools/publisher" /opt/publisher --ro-bind "$tools/reader" /opt/reader \
    --bind "$out" /result --chdir /app \
    /usr/bin/timeout --kill-after=20s 25m /bin/bash -euo pipefail -c '
        mkdir /tmp/home
        python3 -c "import socket; assert [n for i,n in socket.if_nameindex()] == [\"lo\"]"
        /opt/publisher developer create-test-wallets > /tmp/fixtures.log
        /opt/quantus-node --dev --base-path /tmp/dev --rpc-port 9945 --no-telemetry \
            --no-prometheus --no-mdns --state-pruning archive --rpc-methods unsafe \
            > /result/node.log 2>&1 &
        pid=$!
        trap "kill -INT $pid 2>/dev/null || true; wait $pid || true" EXIT
        for i in {1..90}; do
            kill -0 "$pid" || { tail /result/node.log >&2; exit 1; }
            if python3 -c "import socket; socket.create_connection((\"127.0.0.1\",9945),1).close()" 2>/dev/null; then break; fi
            sleep 1
        done
        python3 -B research/devnet/measure.py before /result
        python3 -B research/zl004_devchain_integration.py /result/run /opt/publisher /opt/reader | tee /result/scenario.log
        block=$(python3 -c "import json; print(next(r[\"block\"] for r in json.load(open(\"/result/run/evidence.json\"))[\"records\"] if r[\"event\"] == \"included\"))")
        python3 -B research/capture_devchain_evidence.py /result/run/pc-model "$block" /result/chain-proof.json
        python3 -B research/devnet/measure.py after /result
    '
