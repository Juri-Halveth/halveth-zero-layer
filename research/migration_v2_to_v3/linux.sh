#!/bin/sh
set -eu

if [ "$#" -ne 2 ]; then
  printf 'usage: %s OLD_V2_CHECKOUT NEW_V3_CHECKOUT\n' "$0" >&2
  exit 2
fi

lab=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
old=$1
new=$2
test -r "$old/pilot/node_update.py"
test -x "$old/target/x86_64-unknown-linux-musl/release/verify_update"
test -r "$new/pilot/node_update.py"
test -x "$new/target/x86_64-unknown-linux-musl/release/verify_update"

exec bwrap --die-with-parent --unshare-all --new-session --clearenv \
  --setenv PATH /usr/bin:/bin --setenv HOME /tmp --setenv LC_ALL C.UTF-8 \
  --setenv PYTHONDONTWRITEBYTECODE 1 \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --proc /proc --tmpfs /tmp \
  --ro-bind "$old/pilot" /old/pilot \
  --ro-bind "$old/target/x86_64-unknown-linux-musl/release" /old/target/release \
  --ro-bind "$new/pilot" /new/pilot \
  --ro-bind "$new/target/x86_64-unknown-linux-musl/release" /new/target/release \
  --ro-bind "$lab" /lab --chdir /tmp \
  python3 -I -B /lab/test_migration.py --old /old --new /new \
    --new-verifier /new/target/release/verify_update
