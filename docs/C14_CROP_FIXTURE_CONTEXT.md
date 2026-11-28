# C14-02 crop fixture identity, version 1

This is the executable, pre-dispatch subset of the [crop failure design](https://github.com/dylandlr/hearthbound/blob/f633b7217e1d60f845dc7385903f11735c7b1720/docs/C14_CROP_FAILURE_DESIGN.md). It covers the immutable binding dependency in #230 and part of CF-02 through CF-07 for #323. It supplies no Minecraft callbacks. A pass says that supplied enrollment, marker, sidecar, identity and scheduler journal are consistent at inspection time. It cannot establish that a server actually observed them or that any crop changed.

## Who owns the inputs

| Input | Meaning and origin required for a native trial |
| --- | --- |
| Scenario | Existing validated scenario-v1 generator or canonical manifest reader. It binds mode, trial, seed, pair, scope, explicit candidates, onset, duration, severity, event IDs and schedule, including empty schedules. |
| Cohort | Digest of a frozen prospective declaration listing slots, order, seeds, protocol and expected environment. Exclude resulting context digests and later world UUID assignments to avoid a circular hash. |
| Fixture | Digest of the exact fixture specification, including target/support/guard geometry, expected block properties and preconditions. |
| Environment | Digest of the frozen server/mod versions, configuration, dimensions, gamerules and observation settings. |
| Loot | Digest of the effective datapack/loot resource inventory and ordering. |
| Measurement | Digest of the observer and harvest protocol, including tick boundaries, instrumentation versions, capture and custody rules. |
| Enrolled world and digest | An independent experiment owner enrolls the actual fresh world into a predeclared slot and retains its UUID, run and resulting expected context digest outside the save and sidecar before arming. It must prevent re-enrollment and be independently retrievable. |
| Observed world and marker | Native reader must use the server thread, existing overworld identity via HearthboundWorldIdentity.peek, actual level dimension and persistent marker keyed by world and run. Creating an identity while inspecting a save invalidates this check. |

Each resource digest commits to exact artifact bytes. The five resource bundles need a pinned manifest of filenames, individual hashes and versions before a native trial. The test digests and UUIDs in the repository are synthetic. They must never be promoted to a live registration.

## Bytes and subset

CropFixtureContext serializes fixed-order ASCII tag/value rows, tab separators, canonical decimal coordinates, lower-case canonical UUID and SHA-256 hex, LF terminators including the last row. The header is hearthbound:crop-fixture-context:v1. The Java writer and independent Python oracle spell out the complete grammar. Input fields cannot introduce tabs or newlines. Any encoding or operation change requires a new context version and a new enrollment. No migration occurs on open.

There is exactly one latent crop choice with 1–32 explicit candidates. The scope must fit 16 blocks per axis and 512 total, with a representable one-block guard of at most 4096 blocks. All candidate supports must be inside the permitted scope. This is logical validation. Live build height, border, chunk loading and custody still require authoritative inspection.

Rank candidates by SHA-256 over the crop-subset-v1 domain, pair ID, scope digest, target digest and canonical position as specified in the linked design. Select floor(N × intended ppm / 1,000,000) and order the selected coordinates numerically. The intended set stays visible to private experiment instrumentation even for sham and no-event. The no-event scheduler still contains zero events. Nothing in this code mutates those selected coordinates.

## Inspection and interruption

1. Derive the expected context from enrolled inputs. Compare its digest to the separately retained enrollment for this slot.
2. Compare independently supplied live UUID and dimension, complete READY marker and exact sidecar bytes. Absence, INCOMPLETE and disagreement all fail before a journal open.
3. Open the existing journal through the scenario wrapper and acquire its normal exclusive lock. Replay validates world, run, schedule, checksum chain and chronology. Require initial clock, zero cursor and no pending transition. Release the lock without appending a record. An absent journal remains absent.
4. Report the result as a point-in-time inspection. Never use this result as a lease, effect receipt or restart permission. Unknown prior effects, a previously armed external enrollment, or rollback can require a hold even when all these bytes match.

For the native publisher the intended sequence is independent enrollment, durable INCOMPLETE, exclusive sidecar publication, scenario journal creation, then durable READY with cold readback. Each stop or error must be retained under the same slot. A sidecar and marker that agree after a save rollback can still be stale. The independently stored history of arming/attempts, server-save flush barriers and exclusion from concurrent dispatch must be implemented and tested before enabling world mutation. A dirty SavedData flag or an in-process marker object cannot supply that evidence. This inspection deliberately has no create, retry or repair branch.

## Evidence and next native gate

Run `python scripts/test-event-scheduler-contracts.py --evidence-dir <empty-directory>` with a JDK 17. The suite checks the two design seeds in all three modes, fixed context hashes and ordered plot sets, severity boundaries, geometry admission, independently changed fields, empty-control replacements, and foreign, advanced, missing or damaged journals. The journals are real scheduler files. The world inputs are stand-ins. The six vectors represent zero physical trials.

The next native fixture should first cold-reopen an enrolled world and compare the external enrollment, read-only world identity, sidecar, marker and initial journal. Interrupt publication after each boundary and retain every attempted slot. After that, establish level-END hook ordering and independent before/after block, item and custody observations before authorizing the six-world harvest experiment. Expected harvests per seed remain four wheat for treatment and eight for each control.

## Design sources

Pham, *Software Agents for Internet-Based Systems*, ch. 5 §4, printed pp. 113–114, separates scheduling, message delivery and the recipient. This motivates distinct enrollment and readback owners. It supplies no storage durability protocol. Project Sid §3.2 compares expected and observed outcomes. That distinction is why admission cannot certify harvested wheat. The PA4 P42 report, physical p. 185, and MultiAgentBench §§3.2–3.3 distinguish task outcomes from intermediate milestones. The fixed-vector tests report preparation separately from a future physical cohort. Ranking, encoding and the journal checks are project engineering choices.

[Project Sid](https://arxiv.org/html/2411.00114v1) · [MultiAgentBench](https://aclanthology.org/2025.acl-long.421/) · [Existing C14 source record](C14_EVENT_SCHEDULER_REFERENCES.md)

The [C00-03 publication and recovery proposal](C00_03_CROP_RECOVERY.md) adds an external enrollment and one-attempt registry and defines the next cold-reopen fixture. Its process-level tests precede physical execution.
