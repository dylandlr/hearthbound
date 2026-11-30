# C00-03 native crop ownership and durability protocol

This is the native implementation phase of #323 on draft PR #355, following the
standalone contract at `8157949a384bfb3a48d1104a791e34c814f58d07`. The acceptance
matrix in [the ownership contract](C14_CROP_OWNERSHIP_CONTRACT.md) remains binding.
Implementation, model tests, Forge compilation and actual native acceptance are
separate claims. Native results belong in a separately dated validation report.

## Admission and execution

The explicitly enabled bridge admits ordinary HARVEST_REPLANT, WAIT and OBSERVE.
The worker chooses from its existing private observations before arbitration;
rejected material work receives the existing generic RESOURCE_RESERVED outcome.
The bridge adds no event or owner metadata to menus, observations or learning
records. Generic refusal still produces the existing unsuccessful outcome and
can therefore affect subsequent learning and scores. Other material skills
are refused before pickup in this bounded mode. Existing behavior remains the
default in worlds without an ownership enrollment or the explicit flag.

A grant binds world UUID, dimension, prospective context SHA-256, process epoch,
owner domain/principal/run/operation, serial and exact resource digest. Workers
own crop, supporting soil and depot; events own all 48 preregistered guard cells.
Existing village leases and active jobs must map exactly to current grants.
Unmapped hauling/mill custody, malformed stores, missing actors or inconsistent
sessions fence execution. Native hauling/mill acquisition is disabled in this
initial mode; admitting those motors needs their own per-write protocol.

Every inventory extraction/insertion and crop removal/replant validates its exact
live grant. Evidence capture can invoke native callbacks, so grant, custody,
container identity, slot state and crop/support state are checked again afterward.
Actual extracted material and actual crop drops remain in custody on failure.
The journal and probe contain full evaluator diagnostics; these are not worker
observation or memory inputs. Later actor-surface comparisons remain required.

The event requires the exact enrolled scheduler handle and locked journal,
world/run/schedule binding, live executable START and current due tick. It cannot
acquire early, retry a recorded conflict, execute at END or transfer ownership by
presenting another principal's token. Treatment and sham reserve the same guard;
no-event creates no event claim or transition receipt.

## Persistence and failure prefixes

`CropOwnershipJournal` supports a local Linux filesystem with POSIX locks, file
fsync and directory fsync. It exclusively creates a new enrollment directory,
world sentinel and journal; it never adopts an empty orphan directory. Its ASCII
tab-delimited records have monotonic sequence numbers, canonical fields and a
SHA-256 predecessor chain. The header binds the complete guard and epoch.
Bounds are 2,048 records, 262,144 bytes per line and 32 MiB per journal.

An OS file lock plus a process-local inode registry excludes competing writers
and hard-link aliases. Every successful mutation forces its full record before
returning. Partial append, uncertain force, malformed replay, identity mismatch
or changed file metadata fences the handle. No repair truncation is automatic.

Acquisition is durable before native legacy leases or physical pickup. Activation
requires a native capture and save checkpoint. Each physical write has an immutable
fsynced evidence file and a durable WITNESS record. Release requires actual clear
cargo/leases and ordinary WORK_SETTLED, or the verified matching APPLIED START.
The bridge captures effects, saves the world, reads back and forces its independently
saved ownership marker, prepares release, checkpoints again, rechecks custody and
settlement after callbacks, then forces the release acknowledgement. Uncertainty
retains exclusion; END alone never releases a claim.

Minecraft chunk/entity stores and the sidecar are **not one atomic transaction**.
`saveEverything` plus marker readback does not prove every store reached disk as
one generation. Therefore every cold reopen is globally held, including a ledger
containing only released tombstones. Unresolved grants become quarantined; old
epochs cannot execute. Missing/corrupt files are preserved and never reconstructed
as empty state. There is no automatic resume, takeover, expiry or reconciliation
API. The offline native oracle reads actual stopped NBT and Anvil files separately.

## Prospective native cohort

`crop_ownership_protocol.py` declares 24 fresh worlds covering the 19 contract
cases. OW-N12 has one/three-write cuts; OW-N13 has prepared/activated cuts;
OW-N18 has missing/corrupt/orphan/rollback variants. Each world uses seed 23001,
an authored enrolled citizen, the declared fixed geometry and a SHA-256-bound plan.
The enrolled citizen uses normal Minecraft gravity and navigation. The separate
stationary foreign-entity fault fixture disables gravity only for that idle entity.
The onset is tick 1200, END is 40 ticks later and the horizon is 400 ticks later.
Only OW-N19 uses a preregistered 1200–1219 cadence alignment computed from enrollment
time, so the ordinary worker can settle in the exact refused-START tick.

The probe pauses selected ordinary worker boundaries to establish the declared
ownership order. It never directly selects or invokes a farming skill. OW-N07
holds disjoint seed custody through START. OW-N16 explicitly records a zero-effect
FAILED START, quarantines its claim, obtains a genuine END receipt, and challenges
release; foreign/stale release is separately challenged at onset. These are fault
tests, not successful treatments. The measurement horizon freezes worker execution
without clearing custody so terminal snapshots and stopped files can be compared.

Process-loss cases publish an atomic boundary marker, then an external watchdog
validates and SIGKILLs the owned Java process. Restart is a real second JVM.
Cold loading does not depend on vanilla force-load tickets surviving the first
process. The prospective plan declares the two exact chunk-ticket commands for
the original district and event guard. After authenticated RCON readiness, the
runner records the unique Java PID, process start time and exact fixture working
directory from `/proc`, plus a read-only `list` response. It then reasserts only
those declared tickets while ownership execution remains globally fenced. The
runner then checks every distinct chunk containing an observed fixture cell and
the original enrolled entity UUID within a shared 30-second readiness deadline.
All successful read-only readiness responses are retained before inspection. The
native cold inspection must identify that same new PID/world, and an external
identity readback must retain the same process start time. This loading operation
does not enable workers or change blocks, inventories, claims or journal history.
File-fault cases retain original bytes before changing the exact stopped fixture
file. Crash evidence permits only independently verified save-prefix differences;
normal completion requires matching terminal physical and saved custody state.

Plans are declared before build/boot. Source, runtime, measurements, loot, geometry,
raw commands, frame pages, all claim records, immutable evidence, saved files,
failed readiness and failed attempts remain in the denominator. Python replay
reconstructs the ownership and scheduler journals independently and verifies
physical effects and ordinary worker witnesses. A top-level probe status is not
an acceptance result. Corrected attempts need new source/attempt declarations.

## Research relevance and limits

This phase implements the already reviewed decisions and source mappings in the
[ownership contract](C14_CROP_OWNERSHIP_CONTRACT.md#research-traceability-and-limits):
Project Sid v1 sections 2.3/3.2 for action awareness, MultiAgentBench sections 3.2/3.3
for separate participation/outcome measures, and Chan et al. v6 sections 3.1/3.3/3.4
for identity and scoped visibility. Those sources do not establish filesystem
atomicity or Hearthbound outcomes. Byte encoding, locking and fsync ordering are
engineering decisions validated by direct failure tests, not research claims.

This gate establishes bounded experimental coexistence only. Broader skills,
occupied-guard admission, automatic crash reconciliation, CF-19/20 actor-surface
comparisons, the six-world learned harvest comparison, C03, and specialization
#346 remain distinct pending work. No emergence or learned advantage follows from
ownership acceptance, and no stacked draft PR is merged by it.
