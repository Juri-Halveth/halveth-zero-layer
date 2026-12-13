"""Synthetic ZL-004 decision model, not a Quantus verifier.

This program deliberately has no RPC client, keys, or signature verification.
The booleans in Observation and FloorEvent stand for facts a future, separate
implementation would have to prove from an authenticated and complete chain
view. Setting them to True in a fixture does not establish those facts.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


DOMAIN = "HALVETH-ZERO-LAYER-FLOOR-v1"


class Decision(str, Enum):
    ACCEPT = "ACCEPT_SYNTHETIC"
    REJECT_OLD = "REJECT_OLD_SYNTHETIC"
    HOLD = "HOLD_SYNTHETIC"


@dataclass(frozen=True)
class Policy:
    genesis: str
    issuer: str
    target: str
    package_policy: str
    bootstrap_sequence: int = 0
    bootstrap_floor: int = 0
    bootstrap_record_id: str = "GENESIS"


@dataclass(frozen=True)
class Observation:
    genesis: str
    finalized_height: int
    authenticated_chain: bool
    complete_since_bootstrap: bool
    fresh_enough: bool


@dataclass(frozen=True)
class FloorEvent:
    block_height: int
    event_index: int
    domain: str
    sender: str
    target: str
    package_policy: str
    sequence: int
    min_version: int
    previous_record_id: str
    record_id: str
    event_hash_matches_record: bool


@dataclass(frozen=True)
class Result:
    decision: Decision
    floor: int | None
    reason: str


def decide(
    policy: Policy,
    observation: Observation,
    events: tuple[FloorEvent, ...],
    proposed_version: int,
) -> Result:
    """Apply a local floor rule to prevalidated *synthetic* chain facts."""
    if proposed_version < 0:
        return Result(Decision.HOLD, None, "invalid package version")
    if observation.genesis != policy.genesis:
        return Result(Decision.HOLD, None, "wrong chain genesis")
    if observation.finalized_height < 0:
        return Result(Decision.HOLD, None, "invalid finalized height")
    if not observation.authenticated_chain:
        return Result(Decision.HOLD, None, "chain observation untrusted")
    if not observation.complete_since_bootstrap:
        return Result(Decision.HOLD, None, "floor history incomplete")
    if not observation.fresh_enough:
        return Result(Decision.HOLD, None, "checkpoint stale or offline")

    sequence = policy.bootstrap_sequence
    floor = policy.bootstrap_floor
    predecessor = policy.bootstrap_record_id
    relevant = sorted(
        (
            event
            for event in events
            if event.block_height <= observation.finalized_height
            and event.domain == DOMAIN
            and event.sender == policy.issuer
            and event.target == policy.target
            and event.package_policy == policy.package_policy
        ),
        key=lambda event: (event.block_height, event.event_index),
    )
    for event in relevant:
        if not event.event_hash_matches_record:
            return Result(Decision.HOLD, None, "remark event hash mismatch")
        if event.sequence != sequence + 1:
            return Result(Decision.HOLD, None, "missing, duplicate, or reordered floor")
        if event.previous_record_id != predecessor:
            return Result(Decision.HOLD, None, "floor predecessor mismatch")
        if event.min_version < floor:
            return Result(Decision.HOLD, None, "floor decreases")
        sequence = event.sequence
        floor = event.min_version
        predecessor = event.record_id

    if proposed_version < floor:
        return Result(Decision.REJECT_OLD, floor, "package below finalized floor")
    return Result(Decision.ACCEPT, floor, "package meets synthetic floor rule")


if __name__ == "__main__":
    import unittest

    class ModelTests(unittest.TestCase):
        def setUp(self) -> None:
            self.policy = Policy("quantus-genesis-test", "issuer-A", "target-X", "policy-P")
            self.observation = Observation("quantus-genesis-test", 10, True, True, True)
            self.floor_one = FloorEvent(
                8, 0, DOMAIN, "issuer-A", "target-X", "policy-P",
                1, 2, "GENESIS", "record-1", True,
            )

        def test_valid_floor_rejects_old_package(self) -> None:
            result = decide(self.policy, self.observation, (self.floor_one,), 1)
            self.assertEqual((result.decision, result.floor), (Decision.REJECT_OLD, 2))

        def test_valid_floor_accepts_equal_version(self) -> None:
            result = decide(self.policy, self.observation, (self.floor_one,), 2)
            self.assertEqual((result.decision, result.floor), (Decision.ACCEPT, 2))

        def test_other_issuer_has_no_authority(self) -> None:
            from dataclasses import replace
            other = replace(self.floor_one, sender="issuer-B")
            self.assertEqual(decide(self.policy, self.observation, (other,), 1).floor, 0)

        def test_other_scope_has_no_authority(self) -> None:
            from dataclasses import replace
            other = replace(self.floor_one, target="target-Y", package_policy="policy-Q")
            self.assertEqual(decide(self.policy, self.observation, (other,), 1).floor, 0)

        def test_missing_sequence_holds(self) -> None:
            from dataclasses import replace
            gap = replace(self.floor_one, sequence=2)
            self.assertEqual(decide(self.policy, self.observation, (gap,), 2).decision, Decision.HOLD)

        def test_unfinalized_event_does_not_raise_floor(self) -> None:
            from dataclasses import replace
            candidate = replace(self.floor_one, block_height=11)
            self.assertEqual(decide(self.policy, self.observation, (candidate,), 1).floor, 0)

        def test_stale_checkpoint_holds(self) -> None:
            from dataclasses import replace
            stale = replace(self.observation, fresh_enough=False)
            self.assertEqual(decide(self.policy, stale, (self.floor_one,), 2).decision, Decision.HOLD)

        def test_incomplete_scan_holds(self) -> None:
            from dataclasses import replace
            incomplete = replace(self.observation, complete_since_bootstrap=False)
            self.assertEqual(decide(self.policy, incomplete, (), 2).decision, Decision.HOLD)

        def test_untrusted_chain_holds(self) -> None:
            from dataclasses import replace
            untrusted = replace(self.observation, authenticated_chain=False)
            self.assertEqual(decide(self.policy, untrusted, (), 2).decision, Decision.HOLD)

        def test_wrong_genesis_holds(self) -> None:
            from dataclasses import replace
            wrong = replace(self.observation, genesis="different-chain")
            self.assertEqual(decide(self.policy, wrong, (), 2).decision, Decision.HOLD)

        def test_event_hash_mismatch_holds(self) -> None:
            from dataclasses import replace
            tampered = replace(self.floor_one, event_hash_matches_record=False)
            self.assertEqual(decide(self.policy, self.observation, (tampered,), 2).decision, Decision.HOLD)

        def test_conflicting_sequence_holds(self) -> None:
            from dataclasses import replace
            another = replace(self.floor_one, event_index=1, record_id="different-record")
            self.assertEqual(
                decide(self.policy, self.observation, (self.floor_one, another), 2).decision,
                Decision.HOLD,
            )

        def test_decreasing_floor_holds(self) -> None:
            another = FloorEvent(
                9, 0, DOMAIN, "issuer-A", "target-X", "policy-P",
                2, 1, "record-1", "record-2", True,
            )
            self.assertEqual(
                decide(self.policy, self.observation, (self.floor_one, another), 2).decision,
                Decision.HOLD,
            )

    unittest.main(verbosity=2)
