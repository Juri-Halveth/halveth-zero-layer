#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  exec python3 -B pilot/quantus_release_demo.py "$@"
fi
exec python -B pilot/quantus_release_demo.py "$@"
