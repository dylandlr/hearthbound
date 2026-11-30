# C14-02 / #323: ordinary worker sensing prerequisite

This prospective continuation follows the six verified method-fixture worlds at
`b9851817`. It tests the actual SableController LivingTick path using a normally
enrolled village worker, without dispatching the C14 crop scheduler.

## Contract boundary and purpose

The current dedicated crop fixture rejects every registered village citizen,
running/draining economy, unresolved lease/work/cargo and overlapping district.
Its START admission is repeated by the crop adapter. These guards remain intact.
Simultaneous enrolled-worker/scheduler integration therefore requires a separately
reviewed custody contract; this experiment does not bypass or complete that gate.

The prerequisite asks whether the ordinary worker's existing sensor learns actual
native crop changes on its normal twenty-entity-tick cadence, and preserves stale
facts when the source is distant and later unloaded. The actor is enrolled and
started with standard commands. Authored selection and bread target zero restrict
available actions to WAIT. WAIT still records outcomes through the normal policy
code; this is not an assertion of empty learner state or learned adaptation.

## Prospective three-world cohort

Register these three fresh worlds at seed 23001 before execution, retaining source,
configuration, attempt, UUID and every failed/unstarted slot:

| Slot | Native operation | Expected observation |
| --- | --- | --- |
| worker-loaded-treatment | Replace wheat at (2048,64,0) and (2048,64,1) with air using a native command after initial observations. | The next applicable ordinary LivingTick sees two missing of four configured crop positions. |
| worker-loaded-sham | Preserve all four mature crops through the same observation stages. | All four remain mature. |
| worker-stale-unloaded | Move the worker far away, replace the same two crops while their chunk is still loaded, release the near ticket, observe genuine source-chunk unload and fact expiry, then return. | Distant/unloaded intervals retain original direct facts; known validity expires; return to loaded/in-range sources refreshes the two changed facts. |

District origin is (2043,64,-9). The four crops are x=2048/2049, z=0/1 at y=64.
The near worker pose is (2056.5,64,0.5), and the far pose is (2304.5,64,0.5).
Native district containers, mill and crafting table satisfy normal configuration.
The worker is stationary apart from the explicit test teleport, with no gravity
and movement disabled. No harvest, cargo transfer or productive work is permitted.

The unloaded arm combines distance and chunk residency. Ordinary entity ticking
also loads nearby chunks, so this does not isolate an in-range/unloaded condition.
It must actually record an absent full source chunk; a released ticket or distant
pose alone cannot count as an unloaded observation. The worker's own chunk receives
an explicit fixture force-tick ticket; reticketing acquires its new chunk before
releasing only the old fixture ticket. Other tickets are not removed.

### Version 2 relocation prerequisite

Protocol `crop-worker-livingtick-v2` preregisters two consecutive, identical vanilla
teleports to the far pose before reticketing. The second teleport clears a native
support-position cache that can survive the first airborne teleport. In installed
Minecraft 1.20.1, TeleportCommand calls setOnGround(true); checkSupportingBlock can
retain the previous supporting position on the first empty result, then assign the
empty result on the second. Native freezing checks can otherwise read the old
support through getBlockStateOnLegacy and renew an UNKNOWN chunk ticket.

This is a fixture relocation correction. It does not clear tickets directly or
change the worker, sensor, observer, custody rules, far coordinates or 70-second
unload deadline. The two success receipts, their order, exact coordinates, far
ticket and subsequent far snapshot must be bound by offline replay. Loaded arms
retain one initial near teleport; the stale arm also retains one near return.
Old version 1 results and diagnostics stay attached to their original source and
are not reclassified by this prospective correction. Native results must be
recorded separately before claiming the revised prerequisite passes.

### Version 3 teardown prerequisite

Protocol `crop-worker-livingtick-v3` retains that relocation strategy and declares
`snapshot-before-ticket-release-v1` for teardown. Stop the village through its
normal command, capture the disabled village and bound live worker while the
probe still owns the near ticket, then stop the probe and verify ticket release.
Export the frozen frames and saved native data afterward. The observer's existing
eligibility condition requires the village to be enabled, so stopping the village
prevents new LivingTick captures before the probe releases its ticket.

The version 2 GitHub stale world reached unload, expiry, return and crop refresh,
but its required stopped snapshot was refused immediately after probe stop had
released the last ticket. The generic identity guard did not identify the failed
predicate. Capturing the stopped village before release avoids requiring a live
entity reference after removal of its ticking support. The guard stays unchanged;
replay must bind the consecutive stopped-village snapshot and ticket-release
receipts, including the same world, actor and frame count. The version 2 failure
remains recorded. Failure cleanup also attempts the snapshot before ticket release.

Replay additionally requires two complete native before/after pairs while the
worker is far, all four sources are unloaded, and all four unchanged crop facts
are already more than 600 ticks old, no later than the unloaded-expired snapshot.
Earlier unloaded pairs alone do not establish this post-expiry dwell. This
strengthens the independent timing oracle without changing the native sensor.

## Native evidence and independent oracle

A gated probe listens at HIGHEST and LOWEST priorities around actual Forge
LivingTickEvent callbacks for the bound worker, on the server thread. It never
calls the production tick, sense, exchange, menu, choose or learn methods. The
callbacks read existing books, memory, outcomes, record deltas, native pose and
already-present chunks. They never move the actor, edit blocks, load chunks or
change production state. Explicit setup commands alone control the test ticket.

Each before/after pair binds world UUID, citizen UUID, game tick, entity tick and
session. A full chunk must be obtained through getChunkNow before reading its
blocks; unloaded positions remain explicit nulls. Records retain contiguous native
sequence numbers and source facts. The verifier reconstructs the ordinary sensor's
update/refresh decisions from before-state, source residency, distance and actual
crop state, then compares after-state and native LOCAL_OBSERVATION records. It also
requires only WAIT decisions/outcomes, no cargo/leases, and no material totals.

Independent native command responses, exact snapshots, frame pagination, world
identity/seed, runtime and measurement hashes, and stopped Anvil crop blocks are
retained. Verify snapshots against contiguous frame evidence rather than accepting
a top-level passed result. The caller supplies the expected source and arm during
offline replay. Synthetic negative tests must reject timing, state, provenance,
residency, missing-frame and unauthorized-work alterations.

## Interpretation and next gates

These are deliberately commanded physical changes in a standalone worker world,
not C14 START receipts, a production crop-failure deployment, full private-plan
noninterference, a harvest comparison or learned recovery. Existing crop fixture
and method-fixture regressions remain required and separate. A pass advances the
worker sensing prerequisite only. Simultaneous custody-safe scheduler integration,
CF-19/20 as a whole, CF-21 observer I/O faults, C03, baseline #227,
QA #348/#353/#354 and specialization #346 remain open. No stacked PR is merged.

## Reference relevance

This applies the existing C14 design mappings: Project Sid v1 sections 2.3/3.2 for
intended versus observed effects, Chan et al. v6 sections 3.1/3.3 for provenance and
access boundaries, and MultiAgentBench sections 3.2/3.3 for separate activity and
outcome evidence. No new paper, Drive or secondary-report reading is claimed.
Event ordering, nonloading reads, bounds and exact replay are engineering choices
to be established by source review and native tests. Authored WAIT is not emergence.
