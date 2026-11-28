# Native crop tick and witness validation

**C00-03 / #230, supporting C14-02 / #323.** All eight predeclared no-event worlds produced the expected dispositions on the first workflow attempt. Independent replay verified all eight archive sizes and SHA-256 digests, their distinct persisted world UUIDs, native responses, retained records and acknowledgements. The nominal world produced 14 durable records at seven absolute game ticks. Across the seven worlds that reached observation, the instrumented order was highest-priority witness, perception/watch handler, communication handler, lowest-priority witness. This order was observed with the current build and configuration.

[Implementation 0bdb060d](https://github.com/dylandlr/hearthbound/commit/0bdb060db754995bb1b23b0fffc2e6cec248e763) · [Eight-slot Forge workflow](https://github.com/dylandlr/hearthbound/actions/runs/46189136053) · [Per-world audit](evidence/civilization100/crop-tick-witness/verified.json)

| Slot | Native disposition | Arm tick | Captured | Durable | Acknowledged |
| --- | --- | ---: | ---: | ---: | ---: |
| nominal | COMPLETE | 70 | 14 | 14 | 14 |
| duplicate | DUPLICATE | 80 | 3 | 3 | 0 |
| backward | BACKWARD | 91 | 3 | 3 | 0 |
| miss-start | MISSED | 22 | 2 | 2 | 0 |
| miss-end | MISSED | 58 | 6 | 6 | 0 |
| late-arm | LATE_ARM | 1005 | 0 | 0 | 0 |
| receiver-failure | RECEIVER_FAILED | 55 | 14 | 2 | 2 |
| lost-ack | AWAITING_ACK | 58 | 14 | 14 | 13 |

The omitted START and END observer callbacks were detected at ticks 1201 and 1241. Duplicate and backward deliveries each retained a partial third record before the coordinator quarantined its observations. Their external receiver archived that prefix for diagnosis. Only the nominal world reached COMPLETE. The failed storage case produced a real ENOSPC result after two durable receipts. In the withheld-receipt case all 14 files survived shutdown, with 13 acknowledgements.

The verifier rejected 12 altered copies of the nominal native evidence, including a changed wheat state, support, item list, chest count, tick, UUID, dimension, phase, order, sequence, previous digest and truncated JSON. These are offline negative cases using the same world. The actual nominal run and all adverse runs retained the original figures. No crop-loss or agent adaptation trial ran.

[Exact durable records in JSON Lines](evidence/civilization100/crop-tick-witness/durable-records.jsonl) · [Archive digests](evidence/civilization100/crop-tick-witness/inventory.json) · [Replay program](evidence/civilization100/crop-tick-witness/replay.py)

To replay, place the eight original ZIPs named by slot, for example `nominal.zip`, and the retained `inventory.json` in one directory. From the documentation checkout run the command below. The first path points to an implementation checkout at the exact revision, the second to the archives. JSON Lines adds a line terminator to each original record for transport. Exclude that terminator when recomputing its wire digest.

```sh
python docs/evidence/civilization100/crop-tick-witness/replay.py "$IMPLEMENTATION" "$ARCHIVES" 0bdb060db754995bb1b23b0fffc2e6cec248e763 46189136053 1 witness-replay.json
```

The existing [CF-07 cold-reopen regression](https://github.com/dylandlr/hearthbound/actions/runs/46189135995) passed all eight slots at this revision. [Forge compilation](https://github.com/dylandlr/hearthbound/actions/runs/46189139761) and the [targeted scheduler suite](https://github.com/dylandlr/hearthbound/actions/runs/46189139663) also passed. A clean local JDK 17 run passed 20 Java delivery groups, 11 Java scenario groups and 68 Python/cross-language tests.

## What was measured

The eight jobs use separate fresh saves with the same world seed (23001) and no-event scenarios. Each independently enrolls its UUID, cold reopens the published READY context and inspects its pristine scheduler journal. The observer records the overworld's absolute game time on its server thread. At 1199, 1200, 1201, 1240, 1241, 1260 and 1261 the HIGHEST level-END listener reads the scene. The LOWEST listener reads it again after the perception/watch and communication handlers have entered or returned at their instrumented points. There is no intervention or measurement harvest in this cohort. Those ticks describe observation boundaries.

Each snapshot contains all eight wheat ages and farmland moisture values, dropped items in the bounded guard, and the contents of the fixture chest. Three stone in chest slot zero provide a nonempty inventory check. Native vanilla commands separately check plots, supports, the chest sentinel and the absence of guard items before and after the observation window. The private records carry the world, dimension, slot, run, context digest, sequence, tick, phase, hook order and previous record digest. The runner checks them against the frozen scene, exclusively creates each external file, flushes the file and directory, and acknowledges the digest through RCON. Readback after server shutdown compares the owner registration, READY marker, sidecar and scenario journal.

The fault injector suppresses delivery to the observer at a designated tick or presents a second/current or previous timestamp to its coordinator. Minecraft continues running normally. The late case waits until the world's real time exceeds the setup cutoff. The capacity case directs the third receiver write to Linux /dev/full and records the resulting ENOSPC. The lost-ack case keeps the last file and withholds its acknowledgement intentionally. These are bounded process and receiver tests. They do not establish power-loss durability, an actual missed callback caused by Forge, or live harvest behavior.

## Remaining contract work

The observer uses an empty no-event journal. Its receipt acknowledges an immutable measurement record. The next step under #230 is to bind the observer to the existing scheduler's actual START and END PREPARE records in the sham arm, check that only a validated durable witness can settle a transition, and interrupt between capture, receipt and scheduler ACK. A previously consumed attempt must stay held on reopen. This addresses the transition-specific requirements of CF-04/11/12/14/21 ahead of #323's bounded crop action. Native bounds, custody and partial-effect checks continue to apply before the six-world harvest. QA #348/#353/#354 and baseline #227 remain separate integration gates.

Pham, supplied textbook ch. 5 §4, physical p. 131, distinguishes scheduling from delivery. The receiver and the tick coordinator therefore expose independent counts. The supplied PA4 P42 reading report, physical p. 185, distinguishes task outcomes and coordination measures. The recorded observations and receipts carry no harvest credit. The existing C14 reference memo records the Project Sid intended-versus-observed mapping. The native hook order, receipt protocol and kernel failure behavior require project-specific evidence.
