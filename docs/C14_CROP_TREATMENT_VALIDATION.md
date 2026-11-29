# C14-02 native crop destruction

[Ticket #323](https://github.com/dylandlr/hearthbound/issues/323) requires measured harvest loss and an unchanged paired control. This experiment tests the preceding operation. It compares the crops standing immediately before and after START, at END, and through tick 1261 in real Forge worlds. All seven observation boundaries precede any harvest in this protocol.

## Protocol and sources

The [native adapter](https://github.com/dylandlr/hearthbound/blob/7eacb65e0d2bd48588d27e4ef2c27e58762a307b/src/main/java/dev/hearthbound/world/CropTreatment.java) checks the enrolled instance, game time, scenario, and reservation. It rechecks the crop and its support immediately before each ordered write. Each write replaces mature wheat with air with native drops suppressed. END makes no material change. The independent receiver compares the observed positions to the [pre-existing expected subsets](https://github.com/dylandlr/hearthbound/blob/b2ce3f944264166e8f49c3256dd51798286d68d9/tests/fixtures/crop_context/expected.tsv).

| Case | Expected standing crop or recovery outcome |
| --- | --- |
| Treatment at either seed | Eight mature wheat before START, four after. The coordinates depend on the seed. |
| Sham and no-event at either seed | Eight mature wheat throughout. Sham has START and END receipts. No-event has neither. |
| Stop after zero, one or three writes | Eight, seven or five mature wheat respectively. An independently observed partial START has a FAILED receipt and a retained reservation. |
| Change the next target during its predecessor's neighbor notification | One crop removed, the next immature, six mature. The adapter stops before attempting the changed target. |
| Kill after observing one removal and before the scheduler acknowledgement | The historical observation remains available. The pending START requires recovery and the controller cannot run it a second time. |

The two seeds are 23001 and 23002. Each matches its world's generation seed. The enclosure spans 640 block positions, including eight crop supports, a water source and a single chest containing three stone. The frozen template SHA-256 is `771eb394e1c442d6c7c62e20c286d56d1ba899d8ebe080e714a6add92ab1a0c0`. Before arming, the controller allocates and fsyncs storage for 14 observations. Each raw record binds the full block map, native inventories and entities, eight light readings, world, dimension, run, context, phase, actual tick, hook order, sequence, and previous record hash. Replay also checks the independently saved chunk data and scheduler records.

This follows [the ticket's design and reference mappings](C14_CROP_FAILURE_DESIGN.md#10-relevant-reference-applications-and-limits). Pham's delivery lifecycle motivates keeping a prepared intent, acknowledgement and independently observed effect distinct. The Project Sid and MultiAgentBench mappings motivate separate scores for the intended event, physical change, and later agent outcome. These sources supply evaluation choices. Forge observations supply the material evidence.

## What the local worlds establish

A development world at `e0f81fa6` reached all 14 observations. Four standing crops remained at tick 1261. Its saved chunks contained the same four surviving crops, all eight farmland supports and the original chest. This local pilot is separate from each published cohort. [Pilot record](evidence/civilization100/crop-treatment/local-pilot.json).

Two fresh local worlds at [b2ce3f94](https://github.com/dylandlr/hearthbound/commit/b2ce3f944264166e8f49c3256dd51798286d68d9) lost all eight crops during setup. One was intended to exercise neighbor drift, the other a process kill after START acknowledgement. At tick 1199 both had eight air blocks over moist farmland. Neither reached START. The supplemental world's saved chunks already contained eight empty plots after its initial save. The exact cause of loss in those worlds remains unresolved. [Drift evidence](evidence/civilization100/crop-treatment/local-drift-original.json) · [Post-ACK attempt](evidence/civilization100/crop-treatment/local-post-ack-original.json).

The [setup correction](https://github.com/dylandlr/hearthbound/commit/3f25f9b16905df5b1da9c03c59ee83517092a515) builds the enclosure before the single planting and checks the entire template before publication and after reopening. In the corrected drift world, the eight plots read block light 0 at tick 37 and 11 at tick 40. All eight crops were mature immediately after planting, at tick 61, and on the READY reopen. At START the observer found air at (0,64,1), age-six wheat at (1,64,0), and six mature crops. The server refused an APPLIED acknowledgement, recorded FAILED with no effect tick, and retained the active reservation. All 640 saved blocks and the chest agreed after reopening. All 20 deliberate record corruptions were rejected by the corrected receiver. [Native and saved-world replay](evidence/civilization100/crop-treatment/local-drift-corrected.json) · [Witness challenges](evidence/civilization100/crop-treatment/local-drift-challenges.json).

## The crash after START acknowledgement

The supplemental CF-14 experiment declared two attempts on distinct sources. The first lost its crops in setup as described above. The second used a fresh corrected-source world, `f785f86c-1c09-42bb-9ba8-5dfe2e00f1c1`. With automatic saving disabled and its state verified before arming, the controller received and validated the tick-1200 AFTER row. Four mature crops remained. The controller received the fourth acknowledgement and immediately killed the dedicated JVM.

Six observations reached the durable staging file and four reached external acknowledgement. The journal retained one APPLIED START linked to the verified tick-1200 observation at SHA-256 `fdc958715ffbe10c1717eb19bd09533eabd7482d003d83b34659d0744388b22c`. The four saved guard chunks and `level.dat` were byte-identical to their pre-arm snapshots, with eight mature crops. The cold native read also found eight mature crops, an ACTIVE reservation and no END receipt. The server refused to rearm. This verifies the post-acknowledgement, pre-save interruption and the hold across restart. [Per-world reconstruction](evidence/civilization100/crop-treatment/local-post-ack-corrected.json) · [Both attempts, raw captures, plans and replay](evidence/civilization100/crop-treatment/post-ack-supplemental.zip).

## Published cohorts

| Source | Physical workflow | Change under test |
| --- | --- | --- |
| [7eacb65e](https://github.com/dylandlr/hearthbound/commit/7eacb65e0d2bd48588d27e4ef2c27e58762a307b) | [Eleven slots](https://github.com/dylandlr/hearthbound/actions/runs/46211320201) | Initial native adapter and receiver. |
| [b2ce3f94](https://github.com/dylandlr/hearthbound/commit/b2ce3f944264166e8f49c3256dd51798286d68d9) | [Eleven slots](https://github.com/dylandlr/hearthbound/actions/runs/46211559869) | Reject floating-point chest coordinates. The first receiver accepted an integer written as 5.0. |
| [3f25f9b1](https://github.com/dylandlr/hearthbound/commit/3f25f9b16905df5b1da9c03c59ee83517092a515) | [Eleven slots](https://github.com/dylandlr/hearthbound/actions/runs/46212209453) | Require native lighting and repeated full fixture reads before arming. |

Independent replay accounted for all 33 original slots across the three source revisions. At the first source, all eleven worlds reached a physical outcome. In its one-write crash world, the last live observation showed seven mature crops. Eight were present on disk. START was pending, with an active reservation and no receipt. An adversarial test also demonstrated a verifier defect on that source. It accepted a floating-point chest coordinate where the schema required an integer. The original captured coordinates passed the corrected check.

At the second source, eight worlds reached their physical outcomes. The other three reached the tick-1199 BEFORE observation and stopped before the intervention. One crash fixture had one mature plant, the one-write cutoff fixture had none, and the seed-23002 sham had eight plants with zero block light. None of the three produced a START receipt. [Historical results and individual archive hashes](evidence/civilization100/crop-treatment/historical-cohorts.json) · [Historical replay](evidence/civilization100/crop-treatment/replay_historical.py).

At the corrected source, attempt 1 yielded nine independent physical outcomes and two compilation timeouts. The nine completed worlds contributed 96 verified observations. Replay checked their standing wheat, farmland and chest against the on-disk block data through restart. The two timeouts occurred before the observation step. Their archive IDs and build records remain in the denominator. [Attempt 1 evidence](evidence/civilization100/crop-treatment/attempt-1-replay.json).

| World and registered seed | Standing before START | Standing after START | Standing after clean reopen |
| --- | ---: | ---: | ---: |
| Crop loss, 23001 | 8 | 4 | 4 |
| Sham, 23001 | 8 | 8 | 8 |
| No event, 23001 | 8 | 8 | 8 |
| Crop loss, 23002 | 8 | 4 | 4 |
| Sham, 23002 | 8 | 8 | 8 |
| No event, 23002 | 8 | 8 | 8 |

A targeted second attempt ran only the two missed slots on the same source. Both native outcomes passed independent replay. Stopping after three writes left five mature crops and a FAILED receipt. Killing the server after one write showed seven mature crops live and eight in the reopened save. The pending START had no receipt and retained its ACTIVE reservation. Both worlds refused rearming. Across both attempts the eleven planned slots produced eleven distinct physical worlds and 104 verified observations. The original two compilation timeouts are retained. [Attempt 2 results](evidence/civilization100/crop-treatment/attempt-2-replay.json) · [GitHub run and attempts](https://github.com/dylandlr/hearthbound/actions/runs/46212209453).

The two seeds selected different four-plant subsets. All six worlds retained their eight farmland supports and the chest inventory. They shared the compiled Hearthbound classes, resources, loot, fixture, measurement code and 108 of 109 JAR hashes. The remaining JAR, generated by ForgeGradle for the mapped Forge runtime, had a different raw SHA-256 in each world. The archives do not establish the cause or equivalence of those binaries. The later harvest protocol requires a common pinned build.

To reproduce the corrected-source first attempt, check out `3f25f9b16905df5b1da9c03c59ee83517092a515` in a separate directory. This tracking branch retains all eleven original ZIPs and both retry ZIPs at their GitHub digests. From its `docs/evidence/civilization100/crop-treatment` directory, run the following to reproduce both attempts offline.

```sh
python fetch_attempt.py /tmp/crop-attempt-1
python replay_attempt.py /path/to/exact-checkout /tmp/crop-attempt-1 attempt-1-local.json
python replay_retry.py /path/to/exact-checkout archives/attempt-2 attempt-2-local.json
```

The default exit code checks whether every disposition was accounted for. Adding `--require-all-worlds` also requires a physical result for every original slot, and exits nonzero on the two recorded timeouts.

The final [strict Java 17 workflow](https://github.com/dylandlr/hearthbound/actions/runs/46212213869) passed 20 scheduler groups, 11 scenario groups, the reservation contracts and 70 Python/cross-language tests. A local run had two stdout byte-comparison failures after the JVM printed a performance-counter warning. A separate clean-source run with JVM performance counters disabled passed all groups and tests.

## Two further crashes inside the native START

[Implementation f108b69f](https://github.com/dylandlr/hearthbound/commit/f108b69f55a1ee144b1bb9b1b5eab84145f96ac2) holds the enrolled test world on the server thread, once just before the first crop write and once just after all four selected writes. In each fresh world the controller read the separate full-guard diagnostic and killed that dedicated JVM while its ordinary START observation was incomplete. Automatic saves were disabled for this interval.

| Interruption at tick 1200 | Live mature wheat in the diagnostic | Mature wheat after reopen | Ordinary START AFTER records | Scheduler receipts |
| --- | ---: | ---: | ---: | ---: |
| Before the first write | 8 | 8 | 0 | 0 |
| After the fourth write, before the AFTER observation | 4 | 8 | 0 | 0 |

Both worlds had three normal observations staged through START BEFORE. The external controller copied those three records after killing the process. The separate diagnostic identified zero or four ordered writes and gave an independent read of all 640 guard blocks. The four missing crops in the second world matched the preregistered subset. Offline replay checked the saved chunk bytes against the pre-arm snapshot, decoded the reopened blocks and chest, and reconstructed the single pending START from the journal. Both reservations remained ACTIVE and both cold servers refused another attempt. These outcomes demonstrate why the recovered crop count alone cannot establish whether the event executed. [Native run](https://github.com/dylandlr/hearthbound/actions/runs/46229340106).

All thirteen declared slots passed on their first attempt at the new source. Independent replay covered the two new crash windows and eleven regression worlds, including the neighbor-drift case. It verified 110 scheduled observations, two separate crash diagnostics and 12 scheduler receipts. All thirteen saved-world UUIDs were distinct from one another and from the 38 earlier UUIDs checked. Eight edited crash archives challenged the missing AFTER record, killed process identity, saved block data and journal. All eight were rejected. [Per-world replay and archive identities](evidence/civilization100/crop-treatment/cf14-boundaries/attempt-1-replay.json).

The original two crash archives are retained alongside the [offline replay tool](evidence/civilization100/crop-treatment/cf14-boundaries/replay_workflow.py). From that directory, the following command replays both archived worlds with the source checkout at `f108b69f55a1ee144b1bb9b1b5eab84145f96ac2`.

```sh
python replay_workflow.py /path/to/f108b69f-checkout . boundary-replay.json --boundaries-only
```

The clean source passed all five stages of the local Java 17 contract suite, including 20 delivery groups, 11 scenario groups, the reservation checks, and 77 Python and cross-language tests. A separate local cold build of the previous source was stopped during dependency setup before a world started. The dedicated worlds above ran on GitHub Actions. [Contract logs and input hashes](evidence/civilization100/crop-treatment/f108b69f-contracts.zip).

## Measured harvest in six native worlds

At [9fa541dd on draft #355](https://github.com/dylandlr/hearthbound/commit/9fa541ddebece6d0659e0baee062a00dd9dc419e), both registered seeds lost four harvested wheat relative to each control. The sham and no-event controls had identical wheat yields within both pairs. These are counts from Minecraft item stacks produced by breaking the surviving crops with the native drop path at tick 1260. Seeds were counted separately.

| World seed | Crop loss, wheat / seeds | Sham, wheat / seeds | No event, wheat / seeds |
| --- | ---: | ---: | ---: |
| 23001 | 4 / 11 | 8 / 26 | 8 / 26 |
| 23002 | 4 / 9 | 8 / 21 | 8 / 21 |

One compiled runtime served six fresh world directories with distinct saved UUIDs. Before each event, the setup and observation JVMs matched the first setup's 109 JAR hashes, compiled Hearthbound classes, configurations, datapacks, loot and measurement files. The mapped Forge JAR was present as an open file in each JVM and had SHA-256 `99e75b9b37625b2b308d7a1368646924d0f161aa74304ae8ebe444550a3959e3`. The combined runtime manifest SHA-256 was `19d0e531e78683aed8e3e8a4bc3bef2e99897950b174c8be2a7538fc8326ecd9`.

Independent replay verified all 84 observations, the ordered START and END receipts in the event arms, and the empty no-event journals. The enclosures were free of items through the tick-1260 pre-harvest observation. The immediate post-harvest and both tick-1261 observations agreed on the item quantities. Saved chunks showed eight empty plots, intact farmland and the original chest inventory in every world. Four edited inputs challenged the wheat count, world identity, item location and loaded JAR digest. Replay rejected each change. [Verified results](evidence/civilization100/native-harvest/verified.json) · [Negative checks](evidence/civilization100/native-harvest/challenges.json) · [Completed native workflow](https://github.com/dylandlr/hearthbound/actions/runs/46286522131).

The initial revision `0117a136` compiled on Forge but hit a Python indentation error while importing the saved-chunk verifier. No world started on that revision. Its [original build archive](evidence/civilization100/native-harvest/initial-preworld-build.zip) belongs to the [failed workflow](https://github.com/dylandlr/hearthbound/actions/runs/46286252525). All six worlds on the corrected revision passed on their first attempt. The corrected Java 17 suite passed the delivery, scenario and reservation checks and 79 Python and cross-language tests. Separately, local build attempts encountered a lost Gradle daemon, a stale proxy and a timeout. A warm-cache build passed and a separate seed-23001 treatment world yielded four wheat and eleven seeds, reproduced from its 14 observations and saved chunks. That world is excluded from the six-world comparisons. [Local replay inputs](evidence/civilization100/native-harvest/local-23001-treatment.zip).

To reproduce the six-world result offline, use an exact implementation checkout at `9fa541ddebece6d0659e0baee062a00dd9dc419e`. From this tracking branch's `docs/evidence/civilization100/native-harvest` directory, run the commands below. The original [artifact ZIP](evidence/civilization100/native-harvest/six-world-native-harvest.zip) is retained at the GitHub artifact digest.

```sh
python replay.py /path/to/implementation six-world-native-harvest.zip 2a3cd232115af8ec37be0202583ec1f4246bb17a59e8e8ebe8eef6a5d25be82a 9fa541ddebece6d0659e0baee062a00dd9dc419e 46286522131
python challenges.py /path/to/implementation six-world-native-harvest.zip
```

## Next gate

CF-01/17 now have a measured paired harvest in the two-seed fixture. Resume the separate actor-observation and private-data tests under CF-19/20. Before the event, changing the hidden schedule should leave a citizen's observations unchanged. Afterwards, test whether an in-range citizen can observe the missing crops and an out-of-range citizen retains its prior information. CF-21 observer I/O faults, baseline integration and C03 adaptive recovery remain open. No citizens or learned policies participated in these harvest trials.
