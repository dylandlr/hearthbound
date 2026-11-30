# Crop fixture and transition ownership

C14-02 / [#323](https://github.com/dylandlr/hearthbound/issues/323) requires measured harvest loss and an unchanged paired control. CF-10 tests whether a second event can take or release an existing reservation. [Implementation at e7bfcf32](https://github.com/dylandlr/hearthbound/commit/e7bfcf32a6907cc5a2cd40d3d890197a5ef99447).

## What owns the wheat plots

The first registration claims the entire dedicated fixture world. The record binds its UUID, run, context digest, scenario manifest and arm. The manifest identifies the permitted region and eight candidates. A competing registration over the same plots is refused. Enclosing ownership survives END so the same experiment can observe the later harvest.

At START, the native sham hook requires the real locked journal, the correct owner and an on-time executable intent. The first durable acquisition permits dispatch. An identical repeat reports that the grant was already used. Changing the context or supplying a second journal with the same logical identities cannot authorize the operation. END releases the nested transition claim only after durable APPLIED receipts for both transitions. The release records both witness digests.

| Durable state | Enclosing fixture | Nested transition |
| --- | --- | --- |
| FIXTURE | Held by enrolled world and context | None |
| ACTIVE | Same owner | Held from START through END acknowledgement |
| ENDED | Same owner | Released after both receipts |

No-event visits the same observation boundaries and stays in FIXTURE with an empty transition journal. The first implementation scopes exclusion to a dedicated world. It does not provide a multi-tenant per-plot lock service. Existing published saves without a reservation cannot gain execution authority by being reopened.

## Interruption cases

- **Claim before marker.** An interrupted enrollment can leave just the durable claim. Cold inspection must report HELD. A second setup must preserve that file and leave the marker, context sidecar and scheduler journal absent.
- **START before ACK.** A durable witness and ACTIVE reservation can coexist with a pending START. After a process kill, the owner must remain identifiable, the pending intent must require reconciliation, and rearming must fail.
- **END ACK before release.** The scheduler can have two durable receipts while the reservation still says ACTIVE. Reopening must retain ownership for explicit review. A receipt alone cannot prove release.
- **Normal release.** The nominal test presents a foreign context while the genuine END receipt exists and ownership is still ACTIVE. Failed release must preserve the record byte-for-byte. Only the legitimate owner can then complete the release.

The published Java 17 suite also checks competing registrations, copied scheduler identities on a separate inode, duplicate acquisition and release, a failed START, missing and corrupt evidence, and recovery from a PREPARE that predates acquisition. The production reader enforces bounded, ordered, digest-checked records. The crash tests exercise process termination and cold reopen on the tested filesystems. They do not establish consistency after independent rollback of both the world and its external registry.

## Verified outcomes

**37 of 37 fresh GitHub worlds passed independent replay** across the six workflows on this source. The cohort comprised four reservation, nine publication, two farm custody, five geometry, eight sham, and nine no-event timing slots. [Per-slot regression evidence and local attempts](evidence/civilization100/crop-reservations/regressions.json).

All four [native reservation slots](https://github.com/dylandlr/hearthbound/actions/runs/46207533754) passed on attempt 1. Independent replay checked the saved UUIDs, manifest and candidate bindings, reservation bytes before and after each challenge, witness digests, scheduler journal, and cold observations.

| World | Durable receiver records | Settled transitions | Cold ownership |
| --- | ---: | ---: | --- |
| Nominal sham | 14 | 2 | ENDED; fixture still held |
| Interrupted before START acknowledgement | 4 | 0 | ACTIVE; START pending |
| Interrupted after END acknowledgement, before release | 8 | 2 | ACTIVE; rearm refused |
| No-event | 14 | 0 | FIXTURE; journal unchanged |

The [per-world results and raw final records](evidence/civilization100/crop-reservations/owners.json) preserve each claim and scheduler journal. The [independent auditor](evidence/civilization100/crop-reservations/replay.py) also replays the native archives against their [published inventory](evidence/civilization100/crop-reservations/inventory.json).

The separate [publication run](https://github.com/dylandlr/hearthbound/actions/runs/46207533692) verified the claim-before-marker cut. The original claim survived another setup request and a third JVM's cold inspection. The marker, sidecar and journal remained absent. Native custody tests continue to use the existing lease and seed guards.

The contract suite passed 20 Java scheduler groups, 11 scenario groups, the new reservation contracts, and 68 Python/cross-language tests on the clean source. Two additional local worlds reproduced nominal release and the interrupted END. A third local attempt, the START cut, exited before readiness when its Gradle daemon disappeared. It produced no enrollment. The local no-event slot was unrun. These observations remain separate from GitHub’s declared cohort.

## Connection to the crop experiment

The [crop design, sections 5–7](C14_CROP_FAILURE_DESIGN.md) separates scheduler receipts, physical effect, and harvest. The existing Pham ch. 5 §4 mapping motivates the START/END receipt and release tests. Project Sid §3.2 and the PA4 P42 evaluation mapping motivate measuring the changed scene and harvested output separately. The reservation tests establish the ownership prerequisite alone.

Continue on #323 with the bounded **treatment START and known partial effects**. Reuse the eight-plot fixture and independently freeze the complete physical guard and candidate subset. Establish witness capacity before the first write and reject unexpected items, producers or changed containers. Then exercise the no-drop mutation and interruption after 0, 1 and 3 of four selected writes. Preserve observed prefixes, quarantine unknown outcomes and keep failed slots. The six-world 4/8/8 harvest comparison and subsequent actor/learning evaluation remain separate gates.
