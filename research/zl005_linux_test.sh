#!/bin/sh
set -eu

case "${1:-targeted}" in
  targeted) script=/lab/pilot/test_revocation.py ;;
  baseline) script=/lab/pilot/test_node_update.py ;;
  *) printf 'usage: %s [targeted|baseline]\n' "$0" >&2; exit 2 ;;
esac

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
test -x "$root/target/x86_64-unknown-linux-musl/release/verify_update"
test -x "$root/target/x86_64-unknown-linux-musl/release/verify_revocation"

exec bwrap --die-with-parent --unshare-all --new-session --clearenv \
  --setenv PATH /usr/bin:/bin --setenv HOME /tmp --setenv LC_ALL C.UTF-8 \
  --setenv PYTHONDONTWRITEBYTECODE 1 \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --proc /proc --tmpfs /tmp \
  --ro-bind "$root/pilot" /lab/pilot \
  --ro-bind "$root/target/x86_64-unknown-linux-musl/release" /lab/target/release \
  --chdir /tmp python3 -B "$script"
