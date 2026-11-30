# C14-02 crop admission in Minecraft

[#323](https://github.com/dylandlr/hearthbound/issues/323) requires measured harvest loss and an unchanged paired control. This phase tests the decision to admit a fixture at the scheduled tick. The [crop design](C14_CROP_FAILURE_DESIGN.md) defines the separate harvest experiment.

## Implementation under test

[Draft #355, revision ae33d6b](https://github.com/dylandlr/hearthbound/commit/ae33d6b1731400352d36d60e2c0b3235f34d8582) checks the complete footprint plus its one-block guard. The check runs on the server thread, validates raw native bounds and coordinate round-tripping, and asks for each immediately available full chunk. It reads crops, soil, and live or pending block-entity records from those retained chunks. This avoids a synchronous chunk request and avoids materializing a block entity while inspecting it.

At the shared observation tick of 1200, sham and no-event both run admission. A refusal records its reason before the scheduler can prepare a transition. No-event has no scheduler dispatch. A normal no-event observation can still produce a receiver acknowledgement for a snapshot.

The implementation review used the official Minecraft 1.20.1 server (SHA-1 `84194a2f286ef7c14ed7ce0090dba59902951553`), its [server mappings](https://piston-data.mojang.com/v1/objects/0b4dba049482496c507b2387a73a913230ebbd76/server.txt), and Forge 47.4.10. In this version `ServerChunkCache.hasChunk` checks the holder ticket level. `getChunkNow` tests immediate full-chunk availability. This distinction motivated retaining the returned chunks for every subsequent crop read. Vanilla's `execute if loaded` also checks entity ticking, so the guard-only test pairs vanilla observations with the exact native refusal. The transfer limit is the reviewed server version and level-END/command execution path.

## Final verification

| Source ae33d6b1 | Verified fresh GitHub worlds | Planned |
| --- | ---: | ---: |
| Native geometry | 5 | 5 |
| No-event timing and receiver cases | 9 | 9 |
| Sham preflight and recovery | 8 | 8 |
| Native village custody | 1 | 2 |
| **Total** | **23** | **24** |

The no-event border world held at tick 1200 with two durable tick-1199 records, zero acknowledgements and an unchanged, empty transition journal. The nominal no-event world completed its observation sequence with the same empty transition journal. Four additional local worlds independently exercised the final source. Across all ten source-specific GitHub cohorts, 60 distinct saved worlds were verified out of 62 declared slots, including both retained build timeouts. Repeated cohorts exercise the same controlled seed and protocols. The clean checkout also passed the 20 Java scheduler groups, 11 scenario groups and 68 Python and cross-language tests. [Final timing CI](https://github.com/dylandlr/hearthbound/actions/runs/46202101572).

## Native geometry evidence

The five independently enrolled worlds use seed 23001. The translated edge fixture keeps every crop and support on a readable chunk and puts only the eastern guard over its boundary. Vanilla block reads witness those remote plots. The timing hook's two earlier snapshots observe the origin sentinel. The entirely unvisited fixture occupies a different remote region. Its test inspects the stopped save before and after the trial for terrain, entity and point-of-interest files. The external checks also compare the forced-chunk list and cold scheduler journal.

| Fixture | Expected refusal at tick 1200 |
| --- | --- |
| Virgin remote chunk | Full chunk (200000, 200000) unavailable |
| Guard-only edge with eight readable crops | Full chunk (20003, 20000) unavailable |
| Upper build boundary | Guard reaches Y=320 above a permitted box ending at Y=319 |
| Horizontal world limit | Expanded footprint outside the native level |
| Packed-coordinate alias | X offset of 2²⁶ aliases the original packed X and exceeds native bounds |

The packed-alias trial exercises the end-to-end refusal for an aliasing input. Native world bounds already exclude it. The five slots also check the Nether command path, which refuses the foreign level before inspecting plots.

## Native custody evidence

The farm fixture overlaps a configured district with four enrolled candidates. An authored farmer acquires its ordinary crop and wheat leases and picks up one of two native depot seeds. The driver controls motion and changes one crop's age to reach the return-seed path, then restores its age and stops the job. The preflight is called on either side of independent ownership observations during FARM_SEED, FARM_CROP, FARM_RETURN_SEED and HELD. Measurements cover the actor UUID, option ID, both leases, depot NBT, carried seed, and learning digest. Returning to the depot and settling the job are outside this test.

A second world places a synthetic interrupted HARVESTING state and one seed on a villager without an economy registration. It checks the actor identity, cargo and refusal again after a cold Forge restart. This isolates the orphan-work check. The live farm encounters the lease check first. The synthetic case supplies recovery compatibility evidence for the supplied state. It does not measure a crash inside the actual harvest callback.

## Source-pinned observations

Five geometry worlds passed at `562fbb07`. Both custody worlds passed at `d6878ba7`. On the final native revision `ae33d6b1`, separate local virgin-chunk and guard-edge worlds reproduced both scheduled refusals. A third local world retained the same farmer, option, leases, carried seed and learning digest across all four phases, with `CUSTODY_LEASE` recorded at the scheduled boundary. Cold journals were byte-identical in all three local worlds. [First bounds cohort](https://github.com/dylandlr/hearthbound/actions/runs/46201887031) · [First custody cohort](https://github.com/dylandlr/hearthbound/actions/runs/46201966455).

On GitHub at `ae33d6b1` the orphan slot passed. The farm slot reached its 1,200-second Forge build timeout with HTTP 429 responses in the partial dependency log and produced no native evidence. The local farm world has its own UUID and remains a separate observation. An earlier sham end-ack slot at `0059a05b` also timed out before world creation. [Final custody CI](https://github.com/dylandlr/hearthbound/actions/runs/46202101584) · [Earlier sham CI](https://github.com/dylandlr/hearthbound/actions/runs/46201820048).

The final-source geometry run passed all five worlds. For both unavailable chunks, the independent record pairs the native refusal at tick 1200 with a byte-identical cold journal and an unchanged forced-ticket list. All eight final-source sham cases passed, including the earlier eighth-plot rejection and seven scheduler/restart cases. A fourth local world exercised the no-event border refusal: it kept the two tick-1199 snapshots and the cold journal contained zero receipts. [Final geometry CI](https://github.com/dylandlr/hearthbound/actions/runs/46202101614) · [Final sham CI](https://github.com/dylandlr/hearthbound/actions/runs/46202101566) · [Artifact identities, local witnesses and failures](evidence/civilization100/crop-native-admission.json).

The first local compile attempt encountered an unreachable proxy. A separate Gradle 8.8 and Java 17 build completed with corrected host settings. The four local worlds used the resulting dependency cache and distinct fresh saves. GitHub results are reported against their original declared slots.

## Remaining acceptance gates

Continue #323 with exclusive fixture and transition reservations. Competing registration or acquisition must fail without disturbing the first owner. Verify that interruption preserves ownership, that a foreign release fails and that the no-event control acquires no transition reservation. Then exercise treatment and partial writes with independent witnesses before the two-seed, six-world harvest comparison. The guard and custody tests use controlled fixtures with explicit observations. They do not quantify agent adaptation, harvest loss or behavior in a live colony.
