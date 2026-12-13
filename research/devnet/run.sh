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
# Choose the isolated runner explicitly. Never fall back to the host network.
case "${DEVNET_ISOLATION-bwrap}" in
  bwrap)
    runner=(bwrap --die-with-parent --unshare-all --new-session --clearenv \
    --setenv PATH /usr/bin:/bin --setenv HOME /tmp/home --setenv LC_ALL C.UTF-8 \
    --setenv QUANTUS_NO_UPDATE_CHECK 1 --setenv RAYON_NUM_THREADS 2 \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt \
    --dev /dev --proc /proc --tmpfs /tmp --dir /app --dir /app/target --dir /opt \
    --ro-bind "$root/pilot" /app/pilot --ro-bind "$root/research" /app/research \
    --ro-bind "$root/target/release" /app/target/release \
    --ro-bind "$tools/quantus-node" /opt/quantus-node \
    --ro-bind "$tools/publisher" /opt/publisher --ro-bind "$tools/reader" /opt/reader \
    --bind "$out" /result --chdir /app)
    ;;
  ci-container)
    # Hosted Ubuntu can deny user-namespace loopback setup. Construct a
    # local scratch filesystem with the same /usr and tools, without a pull.
    [[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && $EUID != 0 ]] || exit 2
    layout=$(mktemp -d)
    mkdir -p "$layout"/{usr,etc/ssl/certs,app/target,opt,result,tmp}
    for dir in bin lib lib64; do ln -s "usr/$dir" "$layout/$dir"; done
    image=$(tar -C "$layout" -cf - . | docker image import -)
    [[ $image =~ ^sha256:[0-9a-f]{64}$ ]] || exit 1
    runner=(docker run --rm --pull=never --network=none --cap-drop=ALL
        --security-opt=no-new-privileges --read-only --user "$(id -u):$(id -g)"
        --tmpfs /tmp:rw,nosuid,nodev,mode=1777 --workdir /app
        --env PATH=/usr/bin:/bin --env HOME=/tmp/home --env LC_ALL=C.UTF-8
        --env QUANTUS_NO_UPDATE_CHECK=1 --env RAYON_NUM_THREADS=2
        --mount type=bind,src=/usr,dst=/usr,readonly
        --mount type=bind,src=/etc/ssl/certs/ca-certificates.crt,dst=/etc/ssl/certs/ca-certificates.crt,readonly
        --mount "type=bind,src=$root/pilot,dst=/app/pilot,readonly"
        --mount "type=bind,src=$root/research,dst=/app/research,readonly"
        --mount "type=bind,src=$root/target/release,dst=/app/target/release,readonly"
        --mount "type=bind,src=$tools/quantus-node,dst=/opt/quantus-node,readonly"
        --mount "type=bind,src=$tools/publisher,dst=/opt/publisher,readonly"
        --mount "type=bind,src=$tools/reader,dst=/opt/reader,readonly"
        --mount "type=bind,src=$out,dst=/result" "$image")
    ;;
  *) echo "Unsupported DevNet isolation mode" >&2; exit 2 ;;
esac
exec "${runner[@]}" \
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
