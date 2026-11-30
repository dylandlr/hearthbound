# C00-03 / #230 — Crop fixture publication and recovery, v1 proposal

**Phase.** Technical and test design for the C14-02 dependency, plus an executable experiment-owner registry. The native publisher, cold-reopen fixture, hook-order trace and independent harvest witness still need implementation and review. [Architecture issue #230](https://github.com/dylandlr/hearthbound/issues/230) · [C14-02 #323 and CF-01–CF-22](https://github.com/dylandlr/hearthbound/blob/f633b7217e1d60f845dc7385903f11735c7b1720/docs/C14_CROP_FAILURE_DESIGN.md).

## Trust and ownership

The prospective cohort declaration fixes run order, manifests, resources and trial IDs. Its owner controls a single external registry path on a local filesystem outside the server/save restore domain. Use the frozen cohort digest and canonical manifests when declaring every planned slot, including controls. The registry retains trial, cohort and scenario-derived run digests before world creation. Enrollment adds the world UUID from independent setup and the expected context computed from frozen resources. Readback compares to these retained fields. Supplying a digest obtained from the observed sidecar would make the check circular. Record setup failures even if the slot never receives a world UUID.

The POSIX experiment runner can use `scripts/crop_fixture_registry.py` as follows. The server and actors have no write access to this owner database.

| Operation | Inputs | Durable change |
| --- | --- | --- |
| `declare` | database path, cohort SHA-256, one canonical scenario manifest file per slot | Exclusive file creation followed by one transaction containing all slots. Refuses an existing path, including an interrupted initialization. |
| `enroll` | database, trial, cohort, run, world UUID, expected context SHA-256 | Sets a previously empty binding once. One world can belong to only one slot in this cohort. |
| `inspect` | database, trial | Returns the current binding and attempt flag in read-only mode. An absent database stays absent. |
| `begin-attempt` | same fields as enrollment | Consumes the first-dispatch opportunity using a conditional update. An exact duplicate also fails. Native hooks still require the checks below. |

The registration transactions use SQLite's rollback journal with synchronous=EXTRA on a newly created database. A successful creation also syncs the directory. The host must honor locking and flushes. The fixed schema has version 1. An unknown version blocks access. A missing, truncated, restored or unavailable owner store invalidates the attempt history. Never substitute a new registry at a new path, restore it with the save, or infer ownership from its contents alone. Operator path custody and independent retention are deployment obligations. The tests exercise process exit and contention, not disk power loss or replacement of all evidence. Attempted=1 means that the opportunity was consumed. It says nothing about whether a block changed.

## Publication and restart decisions

Run publication under one fixture owner with dispatch disabled. Keep the save, journal and sidecar on storage with explicit flush support. Preserve errors and partial files under the original slot. The externally retained attempt history remains authoritative across save restores.

| Last boundary reached | Required observation or disposition |
| --- | --- |
| Enrollment only | The original uninterrupted publisher can start setup. Recovery after an unexplained stop preserves the slot for inspection. |
| INCOMPLETE marker | Write the world/run/context identity and INCOMPLETE status on the server thread. Request save with flush, stop the server, and read the persisted marker and real UUID from disk before continuing. A missing or mismatched record holds the slot. |
| Sidecar | Exclusively create the canonical context file, finish writes, force the file and its parent directory. Recheck exact enrolled bytes. An existing or torn file after interruption remains evidence. |
| Scenario journal | Use the existing wrapper's exclusive creation. Require a pristine journal bound to the enrolled world and run before advancing READY. |
| READY | Persist READY through the same save/stop barrier. Reopen in a fresh JVM with effects disabled. Check existing UUID via HearthboundWorldIdentity.peek, actual dimension, exact sidecar, marker, external binding and pristine journal. Archive the stopped-save bytes independently as well. |
| Before arming | Keep the same exclusive fixture ownership across cold inspection, journal acquisition and setup/clock checks. Revalidate under that ownership. Only after the checks succeed can the owner consume begin-attempt. A lost reply or owner exit terminates automatic execution. A newly opened owner never treats an earlier inspection as a lease. |
| PREPARE or any later point | Initial admission cannot be used again, even if an old save, journal and sidecar agree. Pending intent remains held. Reconcile through the existing scheduler only from historical evidence identifying this world, event, phase and tick. Keep partial effects and any divergent current save quarantined. |

Each cold boundary is a planned native fault-injection point. Terminate before and after publication of each component in separate adverse slots, reopen the same save, compare marker/sidecar/journal bytes and verify zero crop actions. The native runner must prove the claimed flush/ordering behavior on its tested filesystem. A timeout, unknown flush result, failure to retain the external record, or restored READY world after a consumed attempt cannot silently become another execution. Treat deliberate clean stops in a supervised publication as predeclared steps and any unexpected stop as a retained failure.

## Time, effects and witnesses

Use a single coordinator on the server thread at the enrolled dimension's Forge LevelTickEvent.END. Read the native absolute getGameTime once. Keep one callback per world/dimension/tick and verify its order against the existing Hearthbound END handlers in an actual trace. Unexpected ordering, duplicate callbacks, wrong thread or backward time invalidate the fixture. A skipped event goes through the scheduler's MISSED path. No retroactive mutation occurs.

| Native time | Ordering and evidence |
| --- | --- |
| ≤1000 and 1199 | Complete admission by 1000. At 1199 record an independent snapshot of all plots, supports, guard, entities, and custody. |
| 1200 and 1240 | At the matched boundary obtain PREPARE for a due transition, capture native before state, perform all-target preflight and the allowed bounded action, then capture native after state in the same callback. END only releases a settled transition reservation. The no-event observer samples without a synthetic transition. |
| 1201 and 1241 | Capture the same state independently. Detect synchronous side effects and later drift. Retain disagreement and halt scoring. |
| 1260 and 1261 | Capture the empty collection volume, do one real native harvest of surviving crops at 1260, capture item stacks immediately and at 1261. Count actual wheat units and seeds separately, check the enclosing guard and custody. |

Use distinct paths for adapter intent, native observations and the external evidence receiver. Reserve bounded evidence capacity before any operation. Freeze the witness schema and serializer version in the measurement digest. Each immutable raw record identifies the cohort, trial, world, dimension, context, run, transition (or control observation), phase, actual tick, sequence, previous digest and source build. Store raw responses, including partial/error observations. The external receiver persists the record exclusively, flushes file and directory, and returns its content digest only after durable storage. Finish the physical action and acquire the immediate observation on the scheduled tick. Settlement can wait for durable evidence while later dispatch is blocked. An ACK refers to the original observed effect tick. If waiting prevents required later captures, retain the missing boundaries and invalidate the trial.

Before a fully observed effect, a proved unchanged preflight failure may settle FAILED. A confirmed partial write records the changed prefix, settles FAILED only with sufficient historical evidence, and quarantines the slot. After an uncertain effect, witness failure or lost ACK, hold the slot and preserve PREPARE or any existing receipt for reconciliation. After ACK but before world save, disagreement between the current save and historical evidence also quarantines the slot. No receipt, final block arrangement, restart or END authorizes reapplying an effect. The harvest itself consumes a one-time measurement opportunity and uses the same pre-attempt and witness discipline. Native per-transition and harvest attempt journaling remains a separate implementation gate from the registry's one whole-trial claim.

## Evidence and handoff

The registry tests cover declared but unstarted slots, empty-control identity substitutions, unique world enrollment, foreign or incomplete databases, competing processes, and owner exit immediately after commit. Run them through `python scripts/test-event-scheduler-contracts.py --evidence-dir <new-directory>`. These are external owner tests toward CF-05/06/07/12/14/22. Physical rollback, interrupted SavedData publication, native timing, independent raw witness capture and all six real harvests remain open.

**Next on #230:** implement the effects-disabled native INCOMPLETE/READY publisher and independent cold-reopen reader, then execute CF-07 interruption cases under declared adverse slots. Continue to #323's bounded effect and harvest only after native publication, timing and witness reviews and tests. #348, #353 and #354 remain parallel QA gates.

**Reference trace.** Pham, ch. 5 §4, supplied textbook physical p. 131, distinguishes scheduling from transport and receipt. This informs separate PREPARE, observed action and evidence-storage steps in CF-11/14/21. The supplied PA4 P42 report, physical p. 185, separates outcome from coordination measures. CF-01/22 therefore record harvested wheat and attempt counts independently. Neither source establishes a storage guarantee. The choice of SQLite and barrier ordering are project engineering decisions to test. The [existing source record](C14_EVENT_SCHEDULER_REFERENCES.md) documents the Project Sid, Drive monitoring and MultiAgentBench mappings and their limits.
