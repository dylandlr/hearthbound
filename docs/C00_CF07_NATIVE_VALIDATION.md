# CF-07 native publication and cold-reopen results

C00-03 (#230), a dependency of C14-02 (#323), reached its effects-disabled publication milestone. All eight prospective interruption slots passed in [Forge run 46187678107, attempt 1](https://github.com/dylandlr/hearthbound/actions/runs/46187678107) at [implementation commit eae29633](https://github.com/dylandlr/hearthbound/commit/eae29633370937aff0a1f4be71ae0fa201ee5007). Eight fresh worlds had eight distinct persisted UUIDs. Each used world and scenario seed 23001, its own trial ID and the no-event arm. Each isolated CI job carried the same eight-slot declaration with only its own slot enrolled. These eight process-interruption trials contribute zero harvest measurements.

| Planned interruption | Native state after reopening | Expected persisted files in addition to world identity |
| --- | --- | --- |
| Before INCOMPLETE | ABSENT | None |
| After INCOMPLETE or before sidecar (two worlds) | HELD in each | INCOMPLETE marker |
| After sidecar or before journal (two worlds) | HELD in each | INCOMPLETE marker and canonical sidecar |
| After journal or before READY (two worlds) | HELD in each | INCOMPLETE marker, canonical sidecar and pristine journal |
| After READY | READY | READY marker, canonical sidecar and pristine journal |

For each planned interruption the supervisor sent SIGKILL to the RCON server JVM after checking its process identity. For slots that continued past the first marker, the supervisor first stopped the setup server cleanly and inspected persisted INCOMPLETE evidence before the publication JVM continued. For marker boundaries the native kill followed a completed save-all flush. Every slot cold-reopened the same save in another JVM that exposed only the inspection command. Vanilla block queries observed eight mature wheat and eight farmland supports both before interruption and after restart. The owner registry remained unclaimed. The inspected publication files retained identical bytes.

## Independent replay

All eight downloaded ZIPs matched their GitHub artifact sizes and SHA-256 digests. Replay checked the source/run/attempt declarations, slot membership, scenario manifests, external SQLite registrations, compressed world/marker NBT, generated seeds, context bytes and pristine scenario journals. It also checked the individual native block-query responses on either side of cold inspection. The Java admission check accepted the original READY evidence and rejected eight changed copies, preserving each copy including missing files. The eight changes covered missing/changed sidecar, missing/truncated journal, incomplete marker, foreign marker UUID, changed owner digest and foreign dimension. Those are offline negative checks and contribute zero additional Minecraft trials.

[Per-slot UUIDs, archive hashes and replay results](evidence/civilization100/cf07-native/verified.json) · [Changed-copy results](evidence/civilization100/cf07-native/changed-copies.json) · [GitHub artifact inventory](evidence/civilization100/cf07-native/inventory.json)

To reproduce, use a clean checkout of the implementation SHA above. Put the eight original ZIPs in one directory named by slot (for example, `after-ready.zip`) together with the retained `inventory.json`. Run the two audit scripts from this documentation checkout, passing the implementation checkout separately.

```sh
python docs/evidence/civilization100/cf07-native/replay.py "$IMPLEMENTATION" "$ARCHIVES" eae29633370937aff0a1f4be71ae0fa201ee5007 46187678107 1 replay.json
python docs/evidence/civilization100/cf07-native/negative.py "$IMPLEMENTATION" "$ARCHIVES/after-ready.zip" replay.json changed-copies.json
```

Use JDK 17 on PATH for the second command. The clean implementation checkout also passed 20 Java delivery groups, 11 Java scenario groups and 68 Python/cross-language tests locally. The [targeted CI suite](https://github.com/dylandlr/hearthbound/actions/runs/46187682511) and [Forge compilation](https://github.com/dylandlr/hearthbound/actions/runs/46187682602) passed.

## Evidence limits and next gate

These results cover interruption at completed publication boundaries on the tested CI filesystem. Mid-write tears and machine power loss have different failure modes. A READY inspection carries no dispatch authority. The probe uses disposable-world commands enabled only by the fixture launch mode. Native setup uses dedicated fixture crops, without citizen work, actor observations, learning, rewards or harvest. Timing, independent outcome capture, durability through an uncertain effect, nominal harvest and adaptation remain open.

Continue #230 with an effects-disabled coordinator and independent witness probe for CF-11/16/21. Establish the actual server-thread level-END order and absolute ticks, retained before/after measurements, delayed or lost evidence and missed/duplicate handling. Keep the six-world #323 harvest behind those gates. #348, #353 and #354 remain distinct integration investigations. On the preceding implementation SHA, the broad smoke [failed the post-transfer proximity assertion](https://github.com/dylandlr/hearthbound/actions/runs/46184783874/job/141102138024). This CF-07 fixture did not diagnose that failure.

Pham, supplied textbook ch. 5 §4, physical p. 131, separates scheduling and delivery. The supplied PA4 P42 report, physical p. 185, separates task outcome and coordination measures. Here, attempted publication, durable registration, cold readback and measured crop state have separate oracles. Neither reference establishes filesystem behavior. The native interruption and independent evidence checks provide the project-specific observations.
