# C14-02 / #323: scheduler and worker ownership contract

Protocol: `crop-ownership-v1`. Reviewed basis: `8f765c4033da35c38aa1d4afaa285dbfbf5cdf1a`.
Prepared 29 November 2026 (America/Chicago).

## Status and gate

This gate specifies and executes a **standalone reference contract** for shared crop-resource
ownership. `experiment/CropOwnership.java` has no native callers, world mutation, file I/O,
Minecraft persistence, or actor observation API. Its tests exercise state transitions and
adversarial inputs. Evidence identifiers supplied to it are trusted caller attestations, not
proof that physical effects or durable writes happened.

The existing exclusive crop fixtures, crop admission, worker controller, sensing, policy,
harvest implementation, and reservation lifecycle remain unchanged. The verified physical,
actor-method, and ordinary-worker cohorts retain their original source revisions and limits.
No native coexistence world is declared or run by this contract gate. Enrolled-worker/scheduler
execution remains disabled by the existing guard until the separate bridge and native gates
below pass. This advances #323's ownership design and testable specification; it does not
complete CF-19/20, CF-21, #230, #323, C03, or integration.

## Problem established by source inspection

At the reviewed basis:

- `VillageEconomyRuntime.choose` (lines 227-242) acquires semantic keys such as
  `crop:<packed-position>` and `wheat:<depot>` in a village-only map after private action selection.
- `VillageWorkActions.farm` (lines 56-74) takes a real seed, removes wheat, obtains native drops,
  replants, and delivers or returns cargo. Its crop writes do not recheck shared ownership.
- `VillageEconomyRuntime.settle` (lines 164-174) refuses outstanding cargo, then removes village
  leases by option UUID. It cannot release a new cross-domain claim on that basis alone.
- Village reload retains leases, disables execution, creates a new session, and holds restored work.
  Native hauling and mill custody also have independent persistent representations.
- `CropReservations` is an exclusive experimental fixture and transition lifecycle record. Its
  enclosing fixture remains reserved after END for independent harvest. It is not a spatial arbiter.
- `CropPreflight` and `inspectCropFixture` reject registered workers, running/draining economies,
  unresolved work/leases/cargo, overlapping districts, and physical villagers in the guard.
  `CropTreatment` additionally rejects an occupied guard.

Removing those admission checks cannot make the two ownership domains cooperate. No current native
class is changed in this gate.

## Decisions and explicit alternatives

### Separate mutation ownership from event lifecycle

An event requests shared mutation ownership **at the declared START boundary**, never when a future
plan is installed. Successful START verification and durable START settlement permit release of
mutation ownership. The scheduler's event lifecycle continues through END. END never restores crops,
reacquires these resources, or releases an uncertain claim.

Holding mutation resources until END was considered and rejected for this new protocol: it would
prevent ordinary recovery for the event duration and add a work embargo to a START-only destruction.
This decision does not change the old fixture's FIXTURE/ACTIVE/ENDED states or harvest ownership.

Consequently, a coexistence witness must allow and separately attribute later authorized worker
changes. It cannot reuse the old fixture's whole-interval block invariance or its uncontested final
harvest assumptions. Sharing a resource does not make the old no-worker measurement valid.

### First owner wins, without preemption or rescheduling

Acquire all requested cells or none. A conflicting incumbent worker remains owner, with its seed,
cargo, job and ordinary leases intact. An event that cannot acquire the complete guard at onset
is refused at that onset. It must not wait for the farmer, move START, shrink/re-rank candidates,
cancel work, acquire a partial set, or substitute a new trial. A later retry is not the same trial.

Disjoint owned work may continue. Exclusive ownership does not reserve read access: ordinary local
sensing may observe a loaded source without asking the arbiter. Ownership checks never cause chunk
loading. Native scheduling remains on the server thread; no off-thread mutation is authorized.

### Physical aliases use one namespace

One resource is a block cell `(dimension, x, y, z)`, covering its block state, block entity and
inventory. A semantic label such as crop, wheat, support, depot or machine never creates a separate
lock at the same physical cell. Different worlds/dimensions cannot share an arbiter binding.

An event always claims the complete independently bound, public candidate-and-one-block-guard
footprint, at most 4096 cells. Treatment and sham use exactly that set, independent of severity,
ranking or selected subset. The native context must verify that the declared guard really is the
complete expansion of its bounded candidate scope; the reference model checks a bounded canonical
set, not native context geometry.

A harvest job claims at least its crop, supporting farmland and depot inventory, atomically, before
seed pickup. `farmResources` maps those cells with checked native packing bounds. A depot touching
only the guard still conflicts. Read-only support is included because it is a precondition for the
owned physical operation. Other productive actions must map every touched inventory/machine/source
and protected precondition into the same namespace before native promotion.

Unknown legacy keys, unregistered native claims, and unmappable source/machine/cargo state are not
assumed disjoint. Because their footprint is unknown, they fence the relevant runtime globally
until reviewed. This first model does not implement the legacy-store mapper.

**Exclusion is not write permission.** An event's guard claim prevents competing writes but does not
permit the event to change arbitrary guard cells. Its native adapter must separately enforce the
bound selected wheat subset, supports, no-drop operation, and mode. A worker must separately enforce
its authored skill and material-custody rules. `authorizes` checks ownership only.

## Identities, bounds and caller boundary

The binding contains actual world UUID, canonical dimension identifier, independent context SHA-256
and immutable full guard. Each owner contains domain (WORKER or EVENT), principal UUID, run UUID and
operation UUID. A grant token additionally binds the process epoch, monotonically increasing claim
serial and canonical resource-set digest. Every one of these fields participates in exact equality.

The native bridge must bind the owner run/operation to the actual worker option or scheduler journal
and START transition. UUID fields in the model are local stable identities; they do not replace
scenario-v1 run IDs, scheduler-v2 transition IDs or their canonical formulas. Their association
must be recorded in the new native context and verified at the boundary.

Model limits are 4096 cells per claim and 128 total history entries, including released claims and
event-conflict refusal tombstones. Coordinate
bounds match packed native block coordinates; supporting-cell subtraction is checked. Exceeding
capacity refuses further acquisition without deleting history or evicting an incumbent. This bounded
prototype is not a general unbounded colony lease service.

The native bridge must provide exactly one authoritative arbiter per world/dimension. Independent
model instances do not coordinate. Creating a second context/instance, rebinding a context or replacing
the instance cannot bypass existing claims or tombstones. Process epochs must be freshly generated
and never deliberately reused; the model can reject epochs retained in its snapshot, not arbitrary
discarded history.

Event acquisition checks the supplied due/current ticks. The reference model has no Minecraft clock
and does not bind later beginExecution/authorizes calls to that tick. The native bridge must repeat
the live scheduler-intent and current-level-tick check immediately before event execution and every
write. Claim ownership alone never authorizes late dispatch.

One constructing thread owns each model instance. Mutation and inspection from another thread fail.
The future bridge must additionally check the authoritative server thread and real level identity;
constructing an instance on an arbitrary background thread would not satisfy that requirement.

Tokens and evidence hashes are consistency identities in trusted server code, not cryptographic
capabilities. Code that fabricates matching values is outside the model's threat boundary. In
particular, a 64-hex string does not establish a valid native witness, a journal receipt, cargo
clearance, or fsync. The bridge must verify those sources independently before supplying attestations.

## State machine

All nonterminal states retain the complete resource set.

| State | Excludes rivals | Authorizes a native write | Permitted next normal step |
| --- | --- | --- | --- |
| PREPARED | Yes | No | Acknowledge durable, bound acquisition; or cancel before execution |
| OWNED | Yes | No | Begin the owned execution; or cancel before execution |
| EXECUTING | Yes | Only exact current token and a nonempty subset of owned cells | Independently verify and settle the whole owned operation |
| RELEASE_PENDING | Yes | No | Acknowledge durable, bound release |
| RELEASED | No; tombstone remains | No | None |
| QUARANTINED | Yes | No | None in this version |

`activate` accepts the acquisition evidence attestation. `beginExecution` is required before
any physical operation; each write must then check `authorizes` again. An issued token,
PREPARED claim, OWNED claim or release intent alone cannot authorize a write.

`prepareRelease` requires an exact-token settlement, three nonempty SHA-256 attestations
(physical state, custody state, durable settlement), and explicit cargo/custody clearance.
Only the following dispositions exist:

- EVENT_START_APPLIED: an executing EVENT with successful verified START and durable matching START
  settlement. Sham follows the same evidence lifecycle without crop writes.
- WORK_SETTLED: an executing WORKER whose real output was delivered or unused seed returned, with
  ordinary work settlement and no remaining cargo/native custody.
- CANCELLED_UNSTARTED: a PREPARED or OWNED claim before execution, independently verified to have
  made no physical pickup/write. Merely not seeing a crop effect does not qualify.

A FAILED, partial, unknown or interrupted operation has no success-release disposition. No END-only
receipt releases a mutation claim. A failure after execution begins is quarantined, even if the
caller suspects zero writes. `acknowledgeRelease` requires the durable release attestation; it
never clears actor cargo, removes unrelated village leases, awards harvest credit or learns an outcome.

The model records terminal operations and on-time event-conflict refusals, and refuses their reuse.
Releasing an incumbent during the same tick cannot turn a refused event into an admitted retry.
Foreign or stale tokens,
changed resource digests, subsets/supersets substituted for the original grant, duplicate release
after successor acquisition, and old process tokens cannot release a current owner. There is no
timeout, expiry, force-unlock, automatic takeover, or quarantine-reconciliation API in this version.

## Restart and durability obligations

The model's immutable snapshot is a semantic test fixture, **not a persistence format or journal**.
Restore requires the independent expected binding and a different process epoch; it validates
identity, bounds, claim sequence, resource digests, operation uniqueness, state/evidence shape and
non-overlap of all live claims. Every unresolved claim becomes QUARANTINED, preserving its original
owner/token and scope. Released operations remain tombstones. No restored snapshot enables writes.

The later bridge must define and test an actual durable protocol before changing admission:

1. Fence execution while independently validating the expected context, world, scheduler journal,
   shared ledger, village leases, loaded/unloaded actor memory, hauling/mill stores and save checkpoint.
2. Before pickup/write, retain a durable bound acquisition intent and prove the native ownership
   representations agree. A dirty SavedData flag or in-memory map is not that proof.
3. Revalidate the exact live grant immediately before every physical mutation, including after
   native callbacks that may run during a previous write. Validate custody separately.
4. Capture actual effects and cargo, obtain the appropriate ordinary worker settlement or scheduler
   START receipt, and bind these to a verified world/save checkpoint before preparing release.
5. Keep excluding competitors through uncertain release publication. Free resources only after
   the complete durable release and cross-store consistency checks succeed.
6. On reopen, retain every uncertain owner. Missing files, malformed records, save rollback, a
   missing/foreign/unloaded actor, or disagreement involving even a RELEASED tombstone fences
   execution. A valid ledger alone cannot prove that the saved world did not roll back.

The model can falsify illegal transitions and corrupt snapshots; it cannot establish atomicity
across Minecraft saves, native entities and files. A native bridge proposal must specify byte
encoding, flush ordering, failure prefixes, evidence capacity, single-writer ownership, corruption
handling and checkpoint/replay validation. Existing scheduler-v2 semantics remain unchanged.

## Actor access and control interpretation

The actor proposes work from its existing private observations. Ownership arbitration occurs
**after selection and before physical execution**, returning only a generic unavailable result.
Do not filter menus or scores by event claims. Do not expose claim inventory, owner domain, event/run
identity, onset, duration, severity, future plans, ranked targets or detailed refusal reasons through
books, communication, rewards or learner state. Diagnostics are evaluator-only.

A generic denial is still an observable execution outcome. This contract does not prove behavioral
neutrality or full scheduler-to-actor noninterference. No claim exists before onset, and the full
guard does not encode the secret subset, but denial timing and duration may still carry information.
CF-19/20 must test native actor surfaces and ordinary outcomes under undispatched private plans and
matched active controls. Failed arms with retained locks cannot be called equivalent.

Treatment and sham acquire the same set at the same onset and follow the same verification/release
protocol. A true NO_EVENT arm has no event claim, transition or effect receipt; attempting its event
acquisition is refused without mutating the ownership model. An artificial no-event hold was considered
and rejected because it changes the empty control's behavior. Treatment versus sham can address
physical treatment under matched arbitration; no-event also measures the total intervention and
arbitration difference. None is automatically a causal estimate.

Worker conflicts are endogenous to work. Record every prospective slot, admission/refusal, failure,
timeout and unstarted world. Report admission and physical/worker outcomes separately. Results
conditioned on successful admission are selected results, not the unconditional treatment effect.
Do not replace refused worlds, change onset, or report only worlds that happened to have idle farmers.

## Contract verification and next native matrix

The executable Java tests exercise atomic conflict in both orders, physical aliases, disjoint work,
write/release state boundaries, exact owner/epoch/token scope, replay/tombstones, capacity, immutable
snapshots, malformed restoration, cross-thread rejection, and treatment/sham/no-event behavior.
These are model tests; fake evidence hashes are deliberately not represented as native evidence.

The next gate is the separately versioned native bridge and durability protocol, followed by
preregistered fresh Forge worlds. The matrix below is prospective: **all native slots NOT RUN**.

| ID | Native condition | Required independent result |
| --- | --- | --- |
| OW-N01 | Enrolled idle observer, treatment | Bound on-time START succeeds; ordinary sensing sees physical loss; observer grants no ownership |
| OW-N02 | Matched sham | Identical guard/lifecycle; no physical loss |
| OW-N03 | Matched no-event | Empty scheduler, zero event claims/receipts; ordinary worker observations retained |
| OW-N04 | Farmer owns crop before seed pickup | START refused, farmer ownership and job unchanged, no partial event claim |
| OW-N05 | Farmer owns seed cargo | START refused; real seed/cargo conserved and original farmer completes or remains held |
| OW-N06 | Event owns guard before worker execution | Generic worker refusal before pickup; no owner/plan details in actor surfaces |
| OW-N07 | Productive work wholly outside guard | Ordinary work continues with unchanged material accounting |
| OW-N08 | Depot/source/machine touches only guard | Physical alias conflict; unknown mapping fails closed |
| OW-N09 | Guard contains a foreign/unregistered entity | Native physical admission refuses; no custody bypass |
| OW-N10 | Successful START release, event not yet at END | Ordinary newly owned farming can proceed; later changes attributed to its actual owner |
| OW-N11 | Failure before first write | Reserved scope retained; no cargo or block mutation inferred without witness |
| OW-N12 | Failure after one/three crop writes | Exact prefix recorded; full scope quarantined, no automatic rollback/retry |
| OW-N13 | Process loss after claim/activation | Reopen fences incumbent and denies new overlapping writes |
| OW-N14 | Process loss during worker cargo custody | Worker/ledger/native stores remain held; no duplicated material or settlement |
| OW-N15 | Process loss during release publication | Rival cannot acquire from an ambiguous release; terminal/save mismatch fences |
| OW-N16 | Foreign/stale token and END-only release | Incumbent unchanged; no forged reward or successful release |
| OW-N17 | Reentrant native callback | A write after ownership drift is refused before mutation |
| OW-N18 | Missing/corrupt ledger, orphan or rolled-back save | Runtime held; no empty-ledger reconstruction or silent migration |
| OW-N19 | Refused START followed by incumbent release in the same tick | Original START stays refused; no retry, arm switch or new operation identity for that transition |

Freeze context, seeds, attempt/source/runtime hashes, expected ownership order, physical operations,
measurement and stop conditions before execution. Use raw native command responses, ownership
records, actor/cargo/lease snapshots, physical guard/source inventory, scheduler receipts and saved
world/ledger records. Independent replay must reconstruct the claims and physical outcomes rather
than trust a top-level success flag. Build/readiness failures remain in the declared ledger.

No existing occupied-guard rule is waived by this proposal. The initial observer stays outside the
guard. Supporting productive occupants or alternate native controllers needs explicit admission
and observer design. Source/machine/cargo mapping and cross-store restart are blocking requirements,
not optional cleanup after enabling coexistence.

## Research traceability and limits

Primary sources were directly reread for this gate; the configured Drive refs folder and its
m8-monitoring Chan PDF readable text were inspected. Raw Drive PDF byte identity was not re-established.

| Source and reviewed location | Finding, decision and test | Transfer limit |
| --- | --- | --- |
| Altera.AL, Project Sid, arXiv 2411.00114v1 (31 October 2024), sections 2.3/3.2; [primary text](https://arxiv.org/html/2411.00114v1#S2.SS3) | Separate intention, action awareness and observed outcomes; distinguish proposed work, ownership grant, execution and verified settlement. Test unexecuted grants, partial effects and missing proof. | No lock algorithm, off-thread authorization or Hearthbound recovery result follows from the paper. |
| Zhu et al., MultiAgentBench, ACL 2025, sections 3.2/3.3, printed pp. 8583-8585 (PDF 4-6); [paper](https://aclanthology.org/2025.acl-long.421.pdf) | Separate milestones, outcomes and coordination; report claims/refusals separately from crop loss, harvest and recovery. Retain all declared-world dispositions. | Authored roles and benchmark detectors are not emergent occupations or our native physical oracle. |
| Chan et al., Visibility into AI Agents, arXiv 2401.13138v6 (17 May 2024), sections 3.1/3.3/3.4; [primary text](https://arxiv.org/html/2401.13138v6#S3.SS1), [Drive PDF](https://drive.google.com/file/d/1m7qqxJNFsoWmIaMXwzPhNBxum6HQjjUF/view) | Persistent identities/logs and separately scoped access motivate exact owner/epoch binding and evaluator-only diagnostics. Test stale/foreign release and later actor-surface isolation. | Identifiers and logs do not authenticate effects, provide atomic persistence, or make generic denial neutral. |

MARBLE's README and head `eae9f15e5b9f1e808f8ff61800b129d5538c1b47` (16 November 2026)
were inspected for provenance. It is MultiAgentBench's accompanying implementation, not an independent
replication; no engine code was adopted or executed. Project Sid's repository was inspected at
`757ea101c476a012085e5645393dc501ffed5ea4`; it contains the report and assets.

Pham's textbook and PA4 P06/P42 were not freshly reread; their earlier mappings remain in
[C14_EVENT_SCHEDULER_REFERENCES.md](C14_EVENT_SCHEDULER_REFERENCES.md). Canonical resource keys,
all-or-none acquisition, state transitions, flush ordering, tombstones and epoch fencing are
engineering choices validated by direct tests and later native evidence, not by paper citations.

C03, baseline #227, parallel QA #348/#353/#354 and specialization #346 remain open. No stacked PR
is merged by this gate.

