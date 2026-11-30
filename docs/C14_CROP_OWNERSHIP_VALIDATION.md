# C14-02 / #323: ownership contract validation

Verified 29 November 2026 (America/Chicago). Code:
[`8157949a384bfb3a48d1104a791e34c814f58d07`](https://github.com/dylandlr/hearthbound/commit/8157949a384bfb3a48d1104a791e34c814f58d07),
tree `fd5111c39d651ac523c5414f7b59c35d4c48950a`, on draft [PR #355](https://github.com/dylandlr/hearthbound/pull/355).
Reviewed basis: `8f765c40`, the prior ordinary-worker sensing gate.

## Result and limits

The scheduler/worker **ownership contract and executable standalone reference model** passed
independent review, Java 17 contract validation, existing crop regressions, and actual Forge
compilation. This completes this bounded specification/model gate. **Native coexistence remains
disabled**: all existing native world classes are byte-identical to the basis and the new model has
no native caller. There are **zero declared/executed native coexistence worlds** in this gate;
all 19 prospective native cases remain NOT RUN.

The [contract](https://github.com/dylandlr/hearthbound/blob/8157949a384bfb3a48d1104a791e34c814f58d07/docs/C14_CROP_OWNERSHIP_CONTRACT.md)
specifies shared physical resource identities, acquisition, mutation permission, release, failure,
restart, actor access, control interpretation, and native promotion requirements.
[`CropOwnership.java`](https://github.com/dylandlr/hearthbound/blob/8157949a384bfb3a48d1104a791e34c814f58d07/src/main/java/dev/hearthbound/experiment/CropOwnership.java)
is a semantic reference model. It performs no world mutation or durable ownership I/O. Caller-supplied
evidence hashes and custody-clear flags are attestations, not authenticated physical or persistence
proof. Immutable snapshots are not a save format or journal.

## Reviewed ownership decisions

- All-or-none acquisition in one physical cell namespace: block, block entity and inventory aliases
  at the same position conflict. Event claims cover the full public candidate/guard footprint;
  harvest claims include crop, supporting farmland and depot.
- Treatment and sham request identical full guards only at due START. No-event creates no event
  claim or receipt. No future plan reserves worker resources.
- An incumbent worker wins. Conflict preserves its seed, cargo, job and claim, and retains event
  refusal. There is no preemption, partial grant, changed onset, reranking or delayed retry.
- Mutation ownership releases after independently verified successful START and durable START
  settlement. Event bookkeeping continues through END. Holding through END was rejected because it
  would impose a recovery embargo on START-only crop destruction.
- PREPARED and RELEASE_PENDING still exclude rivals but permit no writes. Only an exact current
  EXECUTING token authorizes owned cells; write authority and intended subset checks remain separate.
- Worker ownership lasts through delivery or seed return and verified custody-free ordinary
  settlement. Failures, partial effects and uncertainty quarantine the full claim. END, timeouts,
  missing actors and restart cannot automatically release it.
- World/dimension/context, process epoch, owner domain/principal/run/operation, serial and resource
  digest bind identity. Terminal claims and event refusals are retained. Restoration fences all
  unresolved claims and grants no writes.

The contract explicitly rejects scheduler-aware menu filtering. Arbitration follows private action
selection and returns generic unavailable; detailed plans and ownership records remain evaluator-only.
A generic denial may still carry information. Full information-flow isolation and behavioral
neutrality have not been established. No-event intentionally lacks arbitration overhead, and
admission-conditioned results would be selected results rather than unconditional treatment effects.

## Independent review and corrections

Separate implementation, worker/test, and reference/contract reviewers inspected the source. The
review found two concrete cases and the final source includes their fixes:

1. **Same-tick event retry after refusal.** Initial acquisition did not remember a conflicting
   event attempt. The same event could succeed after its incumbent released in the same tick.
   Final on-time conflict appends a bounded refusal tombstone. It consumes the operation and serial,
   survives restart and forbids later retries or arm/domain substitutions.
2. **Foreign refusal transplantation.** A refusal initially inherited context only from its outer
   snapshot. Final refusals also bind the full independent world/dimension/context/guard, so copying
   one from another context is rejected.

The contract also records the limits that remain native responsibilities: one authoritative arbiter
per world/dimension, full legacy custody mapping, independent full-guard geometry, real onset checks
at execution/write boundaries, durable checkpoint consistency, and correct physical evidence.
Unknown or unmappable legacy custody must fence the runtime instead of being assumed disjoint.

Direct primary-source rereading and Drive reference inspection are recorded in the contract.
Project Sid, MultiAgentBench/MARBLE and Chan inform outcome/provenance/access distinctions; they
are not evidence for this lock algorithm, persistence guarantees, recovery or learned emergence.

## Verified contract and regression results

| Check | Result |
| --- | --- |
| New ownership contracts | **37 groups pass** |
| Independent bounded acquisition/release/quarantine oracle | **6,561 four-step three-worker sequences pass** |
| Strict standalone compilation | Java 17 `--release 17 -Xlint:all -Werror`, success |
| Existing crop actor/worker tests | **107 tests pass**, clean final-source local clone |
| Existing scheduler contracts | **20 groups pass** |
| Existing seeded scenarios | **11 groups pass** |
| Existing Python/cross-language scheduler tests | **79 tests pass** |
| Existing crop reservation contracts | Pass |
| Complete contract runner | **6 stages**, all exit 0 locally and in both CI runs |
| Input identity | **49 hashes** independently checked against committed blobs: 31 source/docs, 18 fixtures |
| Source boundary | Exactly five changed paths; native world directory unchanged; no native model caller |

Coverage includes physical aliases, both acquisition orders, nonoverlapping work, complete write
footprints, fixed digest oracle, strict bounds, release proof substitution, uncleared custody,
unstarted cancellation, restart from every unresolved state, immutable copies, exact token fields,
cross-thread refusal, mixed claim/refusal history, full capacity and malformed restoration.
The exhaustive oracle uses only independent occupancy/tombstone state rather than reimplementing
the full production state machine. These are bounded model sequences, not independent Minecraft worlds.

The initial local development run used a modified tree based on `8f765c40` and passed 35 groups plus
the existing suites before the final review additions. Its logs remain in
`c14-evidence/ownership-local-development`; it is not represented as a clean final-source result.
Final local validation used a clean isolated clone at `8157949a`, passed all 37 groups and 107 crop
tests, and retained unchanged-input evidence. No failed test or native coexistence trial was dropped.

## CI artifacts and Forge compilation

Both contract workflows passed on attempt 1:

| Run | Artifact | ZIP bytes | Independently verified ZIP SHA-256 |
| --- | ---: | ---: | --- |
| [Push 46356063815](https://github.com/dylandlr/hearthbound/actions/runs/46356063815) | 15348197881 | 8961 | `245cc64960798e3f3941628dbb6b3528c122ed1dadc20e96682dfbb66f66ff68` |
| [PR 46356069186](https://github.com/dylandlr/hearthbound/actions/runs/46356069186) | 15347977801 | 8962 | `dd31df75c0e8bb70de622f361ed19fca8d8f1a1fe1b6857a89cab8a57594b26c` |

Independent audit checked ZIP bytes/hash/CRC, exact source, clean/stable manifests, complete input
inventory, every input against the Git commit, all stage exits, and stage logs against separately
fetched raw job logs. This is artifact verification, not a second CI execution.
[CI audit](evidence/civilization100/c14-ownership/independent-ci-audit.json).

[Forge compilation run 46356069224](https://github.com/dylandlr/hearthbound/actions/runs/46356069224)
also passed attempt 1, job `141640332539`, using `gradle --no-daemon compileJava`.
The checkout was merge-test commit `aebea6e1ed24ae7a8a796a451aa5fc303c518573`; its tree is
`fd5111c39d651ac523c5414f7b59c35d4c48950a`, exactly equal to the published code head.
The raw fetched log records successful compilation and is retained locally with SHA-256
`6fc833603fbf9fc2f3787c7f13834509c31220b77e7a45380b1528c5a0bf7cd7`.
[Compile audit](evidence/civilization100/c14-ownership/forge-compile-audit.json).
Compilation proves source compatibility, not native ownership behavior.

Other automatically triggered PR workflows are not used as coexistence acceptance evidence here.
The earlier physical and worker cohorts keep their own exact-source results, failures and limits.

## Retained evidence and reproduction

Published machine records:

- [Source review](evidence/civilization100/c14-ownership/source-review.json)
- [Final local audit](evidence/civilization100/c14-ownership/local-audit.json)
- [Final local contract manifest](evidence/civilization100/c14-ownership/local-contract-manifest.json)
- [Final ownership test log](evidence/civilization100/c14-ownership/local-ownership.log)
- [Final crop regression log](evidence/civilization100/c14-ownership/local-crop-regressions.log)
- [Push manifest](evidence/civilization100/c14-ownership/ci-push-manifest.json)
- [PR manifest](evidence/civilization100/c14-ownership/ci-pr-manifest.json)

Full ZIPs, six-stage logs, raw job logs, API metadata and the independent CI verification script are
retained in workspace `c14-evidence/ownership-8157949a-ci`. The CI audit SHA-256 is
`4e3156a69abd6b1db30dcd786b44074bbc3b4f438ca4ce807c0e07900dd324da`.
Final local evidence is in `c14-evidence/ownership-8157949a-local`. These workspace paths are not
GitHub-hosted ZIP links. Both raw CI artifacts remain associated with their runs.

At exact code commit `8157949a`, with Java 17 and Python available:

```sh
python3 scripts/test-event-scheduler-contracts.py --evidence-dir /new/empty/ownership-contract-evidence
python3 -m unittest discover -s scripts -p 'test_crop_*.py' -v
mkdir /new/empty/ownership-classes
javac --release 17 -Xlint:all -Werror -d /new/empty/ownership-classes \
  src/main/java/dev/hearthbound/experiment/CropOwnership.java \
  src/test/java/dev/hearthbound/experiment/CropOwnershipTest.java
java -ea -cp /new/empty/ownership-classes dev.hearthbound.experiment.CropOwnershipTest
```

Use a fresh evidence directory and preserve failed attempts. These commands do not start Forge or
create a coexistence world.

## Next gate

Implement and review a **separately versioned native bridge and durable custody protocol** before
altering crop admission. It must map village leases, actor jobs/cargo, hauling and mill ownership into
one authority; validate real scope/tick/write permissions; fence save/ledger disagreement; and retain
unknown ownership. Then preregister and execute OW-N01 through OW-N19 with independent raw/saved
evidence, including both acquisition orders, owned seed cargo, disjoint productive work, successful
START release, partial effects, reentrant callbacks and restart/release interruptions.

After native ownership passes, production scheduler-to-actor isolation and CF-21 observer I/O faults
remain. C03, baseline #227, QA #348/#353/#354 and specialization #346 stay open. PR #355 remains draft;
no stacked PR was merged, and no ticket acceptance checkbox is certified by this reference model.
