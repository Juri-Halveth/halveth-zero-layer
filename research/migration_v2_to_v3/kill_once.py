"""One disposable migration process with a deliberate os._exit checkpoint."""

import argparse
import importlib.util
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from migrate_v2_storage import migrate


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parser = argparse.ArgumentParser()
for name in ("old", "new", "new_verifier", "source", "destination", "boundary"):
    parser.add_argument("--" + name.replace("_", "-"), required=True)
args = parser.parse_args()
old = load(Path(args.old) / "pilot/node_update.py", "old_migration_runtime")
new = load(Path(args.new) / "pilot/node_update.py", "new_migration_runtime")
new.VERIFY = Path(args.new_verifier)


def interrupt(label):
    if label == args.boundary:
        os._exit(79)


migrate(args.source, args.destination, old, new, allow_test_keys=True,
        confirmed_offline=True, checkpoint=interrupt)
raise RuntimeError("stop boundary not reached")
