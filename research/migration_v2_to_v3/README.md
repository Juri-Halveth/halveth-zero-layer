# Zero-Layer v2 station migration experiment

This directory contains a local, executable **candidate** for copying one offline
storage-revision-2 station into a new storage-revision-3 station. It targets the
existing v2 signing protocol. The older installer source is pinned by the test to
SHA-256 `3ad2ec6ce152aeaf67e2fb74983f2cb906eb984b3eab7968ccc383987e831243`.
The newer installer source is pinned to
`d3d18df20d31a5c3a70118402b31c008bcd6d4228d74ed76ded5e3b69f309820`
at local commit `4534d371e924108c3a9d0b52d368598ab062790e`.

Storage revision 3 is an intermediate format. The integrated station uses
revision 4. Follow the [second migration](../migration_v3_to_v4/README.md)
for a separate copy. Run [the full suite](../ci.py) from a full checkout
to obtain the pinned historical inputs automatically.

## Migration contract

The caller supplies an operator-controlled, **quiescent** v2 source directory,
an absent sibling destination, the inspected old and new installer modules, and
both already built Rust verifier executables. `confirmed_offline=True` is an
operator assertion. The prototype cannot stop the legacy software from writing
to the source while it works. Source fingerprints are compared twice, which
detects changes between those snapshots but does not detect every possible
intermediate mutation and restoration. Source and destination ancestors must
remain under the same operator's control.

Before writing a target, the code checks the legacy database version and
schema, SQLite integrity, single policy, bounded job count and byte budget,
unique row versions, row-to-manifest identity and policy fields, every stored
signature with **both real Rust verifiers**, all full SHA-512 and SHA3-512
digests, and the complete package-folder inventory. Unclassified files, links,
reparse points, missing files and inconsistent pending bytes stop the copy.
The default budgets are 10,000 jobs, 256 MiB of database file bytes, and
256 MiB of combined installed and pending image bytes. The database file is
size-checked before reading, the opened file descriptor is compared with the
path before and after the bounded read, and a SQL aggregate limits stored
image bytes before job rows are materialized. At most `max_jobs + 1` rows are
fetched. Every installed file is checked against the remaining aggregate
budget before it is read or retained. Callers can bind different finite
budgets.

Each previously installed row receives its own `req-` filename, even when
several rows previously shared one digest-derived file. The six SQLite job
fields are copied byte for byte. A single `accepted` or `installing` row stays
pending with its stored image bytes and without a v3 package file. The tool
does not call `recover` or make a revocation decision. The old station and its
older package names are left untouched.

A randomly named sibling station is filled first. The code checks every new
installed file, rereads all rows, compares the active ID and pending count,
and reads the old source a second time before publishing the new station name.
Files and SQLite transactions are synchronized, followed by directory syncs
on POSIX. The final rename refuses an existing destination. No work is done
to a productive node or wallet.

## Interruption and cutover boundaries

An interruption **before** the final rename leaves the named destination
absent and the original source present. A private, incomplete staging directory
can remain and needs operator inspection. The tool never sweeps it. An
interruption **after** rename leaves a candidate target that should be
reopened and verified before use. If the parent-directory sync failed or was
not reached, physical crash durability is unresolved. Windows has no matching
directory-sync step in this prototype, so power-loss durability is not claimed
there. The injected `os._exit` tests establish process-interruption behavior
on the local filesystem only. Specifically, after `after_publish` and before
the parent-directory sync, the destination may be visible although its
persistence after a power loss has not been established.

The new station is **prepared**, not made authoritative for any consumer.
Cutover needs a separate operator decision, a single trusted station selector,
and a plan to prevent the legacy process from writing or being selected after
the change. Merely keeping the old station available permits state divergence
and downgrade. Historical receipts referring to hash-based filenames remain
historical receipts. New v3 receipts use request-based filenames. The
`migration.json` marker inside the new station records hashes and counts but
is not an independently authenticated trust anchor. ZL-004 and ZL-005 remain
separate decisions.

The code is a prototype. It does not claim a complete physical power-loss
proof, protection against a malicious same-user process, resistance to
rollback of the whole source directory, or universal support for unusual
SQLite journal modes and legacy folder contents. Its source scan expects the
original `DELETE` journal mode and an exact known schema. A blocked source
that already has an authorized pending image can be copied without activating
that image. Later `recover` was exercised only in a disposable test station.

## Reproduction

On Windows, run `test_migration.py` with the original v2 project at commit
`3325efdc250de862c7e9958a0554aa5e38c82a0e` as `--old`, the historical v3
checkout at `4534d371e924108c3a9d0b52d368598ab062790e` as `--new`, and its separately built candidate `verify_update.exe`
as `--new-verifier`. The test uses synthetic images and public test keys. It
creates private temporary stations and cleans them up. Under WSL/Ubuntu,
`linux.sh` takes the absolute paths to those two checkouts as arguments. The
shell script uses a network-isolated `bwrap` namespace and read-only project
bindings. Both paths must already contain the corresponding genuine Rust
verifier executable. The test checks the exact new installer hash.

The recorded [Windows](Windows.json) and [WSL](WSL.json) runs passed. They
cover a deduplicated historical image copied to two request paths, preservation
of an open job, rejection of an occupied destination, five injected failures
before publication, one injected failure after publication, two actual child
process exits, mutation of the old source between scans, and migration of a
previously blocked pending request. All signatures in these tests were
produced and checked with the real v2 Rust programs.
The JSON receipts report source storage version 2 and target storage version 3
on both Windows and WSL. They also record pre-read database rejection, the
row cap, the stored-image SQL cap, and the installed-image aggregate cap.
