#!/usr/bin/env bash
# Build the developer tools separately from the network-isolated test run.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo "Usage: bash research/devnet/prepare.sh NEW_TOOL_DIR [LOCAL_ARCHIVE_DIR]" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/../.." && pwd -P)
mkdir -- "$1"
tools=$(realpath -e "$1")
cache=${2:+$(realpath -e "$2")}
cd "$tools"
get_archive() {
    local file=$1 digest=$2 url=$3
    if [[ -n "$cache" ]]; then
        cp -- "$cache/$file" "$file"
    else
        curl --fail --location --proto '=https' --proto-redir '=https' --retry 2 -o "$file" "$url"
    fi
    printf '%s  %s\n' "$digest" "$file" | sha256sum --check -
}
node=quantus-node-v1.0.10-x86_64-unknown-linux-gnu.tar.gz
cli=quantus-cli-v2.3.0-x86_64-unknown-linux-gnu
src=quantus-cli-v2.3.0-source.tar.gz
org=https://github.com/Quantus-Network
get_archive "$node" a54fdf7701c4e39e94c59fb14145bb2b50b42e662a1b2b516ec65d79a678ec8f \
    "$org/chain/releases/download/v1.0.10/$node"
get_archive "$cli.tar.gz" 165f0700af6d45823b97a09e743ea6e7856bad0942c018f3a3870283ed69d377 \
    "$org/quantus-cli/releases/download/v2.3.0/$cli.tar.gz"
get_archive "$src" d588c4f4e37b007d4aae090c2a1f0143b83153ef3ce5fbd6383677858f6ca2cf \
    "$org/quantus-cli/archive/refs/tags/v2.3.0.tar.gz"
tar -xzf "$node" quantus-node
tar -xzf "$cli.tar.gz" "$cli/quantus"
cp "$cli/quantus" reader
tar -xzf "$src"
(
    cd quantus-cli-2.3.0
    patch --batch --fuzz=0 -p1 < "$root/research/quantus-cli-remark-with-event.patch"
    patch --batch --fuzz=0 -p1 < "$root/research/devnet/cli-lock.patch"
    echo 'c545ca51979edd57e181d60f5efa1724d94c55a1728262c58b6e0267b55ff6ce  Cargo.lock' | sha256sum -c -
    cargo +1.93.0 build --release --locked --no-default-features --bin quantus
)
cp quantus-cli-2.3.0/target/release/quantus publisher
chmod u+x quantus-node reader publisher
sha256sum quantus-node reader publisher | tee tools.sha256
