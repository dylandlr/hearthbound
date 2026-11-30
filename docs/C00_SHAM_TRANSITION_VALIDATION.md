# Native sham transition recovery

C00-03 / #230, supporting C14-02 / #323. The initial cohort retained seven receiver failures. Each rejected the first native START witness because the receiver compared the planning ID to the scheduler's world- and run-bound ID. The correction preserved the identity checks and reused the original slot definitions in seven fresh worlds. The original raw START records verify under the corrected comparison. They remain failed trials in the original cohort.

[Initial run](https://github.com/dylandlr/hearthbound/actions/runs/46195020935) · [Initial failures](evidence/civilization100/sham-transitions/initial-failures.json) · [Corrected source](https://github.com/dylandlr/hearthbound/commit/455923ec38b6e0d0b0ddadcd94a526651951395e) · [Corrected native cohort](https://github.com/dylandlr/hearthbound/actions/runs/46195642797)

| Corrected slot | Durable snapshots | Settled transitions before recovery | Settled after cold reopen | Pending after reopen |
| --- | ---: | ---: | ---: | --- |
| sham-nominal | 14 | 2 | 2 | False |
| sham-start-capture | 3 | 0 | 0 | True |
| sham-start-receipt | 4 | 0 | 1 | False |
| sham-start-ack | 4 | 1 | 1 | False |
| sham-end-capture | 7 | 1 | 1 | True |
| sham-end-receipt | 8 | 1 | 2 | False |
| sham-end-ack | 8 | 2 | 2 | False |

All seven corrected worlds passed on the first attempt for this revision. Replay checked archive size and digest, distinct world UUIDs, actual native RCON captures, bound journal receipts, cold custody observations and rejection of renewed arming. Eight altered nominal-witness copies (transition phase identity, prior digest, tick and inventory at each boundary) were rejected. The existing local suite passed 20 Java delivery groups, 11 Java scenario groups and 68 Python/cross-language tests on JDK 17.

[Per-world results](evidence/civilization100/sham-transitions/verified.json) · [Interrupted and final journal bytes](evidence/civilization100/sham-transitions/journals.json) · [Replay script](evidence/civilization100/sham-transitions/replay.py)

Run the replay with the implementation checkout, a directory holding the seven ZIPs named by slot and the retained inventory.json, the implementation SHA, workflow ID, attempt number and output JSON path.

## What the test establishes

These are effects-disabled sham trials on seed 23001. Each job enrolls a fresh save in a prospective slot, persists the READY marker and canonical sidecar, then reopens the world in a new JVM. On the server thread the level-END witness polls the scenario-bound scheduler at absolute ticks 1200 and 1240. PREPARE reaches the actual journal before the before/after snapshots for that transition. The receipt binds the world UUID, run, schedule, event and phase through the complete transition ID. The after snapshot also chains the preceding witness digest. The external receiver checks the native scene and identity, creates the record exclusively and flushes the file and directory before sending its digest back. A live ACK credits the declared sham no-op at the observed tick.

For each of START and END the supervisor kills the actual Forge JVM after capture alone, after the durable receiver write, or after scheduler acknowledgement. The stopped-save journal is archived before recovery. For the receipt-only case the experiment owner replays the durable prefix, then explicitly calls the existing scheduler reconciliation API. Repeating that exact settlement must be idempotent. For capture-only interruption the owner retains the pending transition. An uncertain START never advances automatically to END. Subsequent Forge cold startup refuses to arm an advanced or pending journal. Separate vanilla reads check the eight mature crops, farmland moisture, three-stone chest sentinel and empty item guard after restart.

These process-level tests cover one controlled configuration with an external recovery owner. They do not exercise partial crop destruction, competing citizen custody, recovery after machine power loss, harvested output or learned adaptation. Independent receiver files are trusted experiment evidence, under the same deployment assumptions as the prior #230 fixture.

## Research trace

Pham, supplied textbook ch. 5 §4, physical p. 131, distinguishes scheduling from message delivery. That motivates the separate capture, receipt and ACK cut points. The supplied PA4 P42 reading report, physical p. 185, distinguishes task outcomes and coordination measures. Settling a sham transition therefore carries no harvest credit. The native results establish the behavior of this implementation and configuration.

## Handoff

Proceed on #323 with the effects-disabled native admission and preflight cases CF-08/09/10/18. Verify actual level bounds, loaded guard chunks, every prospective crop and its support, fixture ownership and existing citizen seed/cargo/lease custody. A failed precondition must preserve the whole fixture. Follow with the bounded treatment and partial-write/restart cases before measuring the six fresh harvest worlds. This result supplies one scoped #230 dependency. Broader architecture, actor information isolation, C03 learning, baseline #227 and parallel QA #348/#353/#354 remain open.
