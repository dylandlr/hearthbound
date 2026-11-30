# C14-02 / #323: actor-method validation

## Current disposition — 29 November 2026

The isolated native actor-method fixture passed **3/3 GitHub worlds** and a separate
**3/3 local WSL worlds** at `b98518175eba2aa2ac99d9f589b6e215ffb2ccf5` on draft
PR #355. All six completed evidence sets passed independent downloaded/copied-artifact
replay against the externally supplied source SHA. The two earlier three-world
cohorts remain **six failed worlds**, not replaced by these passes: twelve declared
worlds, twelve distinct saved UUIDs, six failed and six passed, in four separate cohorts.

This advances the explicit sensing/contact/expiry fixture for CF-19/20. It does
**not** close ordinary enrolled-worker integration, production information-flow
isolation, CF-19/20 as a whole, C03 learning or #323 acceptance. The already verified
six-world harvest at `9fa541dd` is a separate experiment.

The [prospective protocol](https://github.com/dylandlr/hearthbound/blob/b98518175eba2aa2ac99d9f589b6e215ffb2ccf5/docs/C14_CROP_ACTOR_BOUNDARY.md)
uses three native villagers outside the crop guard and ephemeral economy data.
Existing sensing, contact exchange, known-fact expiry and menu/score methods run
through explicit fixture commands. Production enrollment, LivingTick work dispatch
and learning remain outside the claim; the farm-custody admission gate is unchanged.

## Native observations

| Cohort | Arm | Saved world UUID | Missing among four configured crop positions | Sense / expiry tick |
| --- | --- | --- | ---: | --- |
| GitHub | treatment | `c89c3507-76ff-49b4-aa85-d6522934aced` | 2 / 4 | 1201 / 1803 |
| GitHub | sham | `71b0687e-8b9f-4c9e-b626-548dc5707fec` | 0 / 4 | 1201 / 1802 |
| GitHub | no_event | `b651955d-72ac-435f-8831-d529f1ddfffd` | 0 / 4 | 1201 / 1805 |
| Local WSL | treatment | `3ac741d4-3784-4c82-a8b2-680335fe542c` | 2 / 4 | 1202 / 1803 |
| Local WSL | sham | `fb48c796-567c-4308-894a-b1a6b8f37f3d` | 0 / 4 | 1201 / 1804 |
| Local WSL | no_event | `3aa5f957-ecee-479b-b487-b276a4f46bea` | 0 / 4 | 1201 / 1806 |

Every world retained seven actor snapshots and fourteen independent physical
observations. Replay checked all 640 guard blocks in the physical evidence and
stopped Anvil chunks, context/resource/registry identities, exact scheduler receipts,
actor identities/geometry, private books, menus/features/scores, packet provenance,
raw private-comparison bytes and freshness. Each archive's ten recorded measurement
script hashes matched the corrected source checkout.

The physical treatment removed four of eight mature crops. The nearby actor's
public four-position subset contained two of those removals. Before explicit sensing,
its books, messages, memory, cargo and outcomes remained unchanged despite the
physical event; only the expected passage of time affected offer age. After sensing,
it reported two missing crops in treatment and none in either control. The distant
actor retained its old direct facts. The recipient learned through the existing
contact exchange with sender, fact ID, packet and hop provenance. Historical facts
remained stored after expiry, while known() and harvest offers could no longer use
them. No harvest, offer execution, work lease or learner outcome occurred.

Within one unchanged game tick per world, all eight valid **undispatched probe
plans** produced identical raw-surface SHA-256 hashes; baseline and restored bytes
matched exactly. Individual per-plan raw bytes were not separately archived. Seed, mode, timing,
severity, identifiers and selected target sets varied. The registered physical event
was not replaced. This establishes only the isolated probe comparison; it is not
a causal test of all production scheduler inputs or a whole-program dataflow proof.

## Corrected artifacts and build comparability

The [GitHub cohort](https://github.com/dylandlr/hearthbound/actions/runs/46340671147)
completed all three slots on attempt 1. Each Forge preflight passed on its first
build attempt without retry. The downloaded ZIP SHA-256 values matched GitHub:

| Arm | Artifact | ZIP SHA-256 |
| --- | --- | --- |
| treatment | [15341614844](https://github.com/dylandlr/hearthbound/actions/runs/46340671147/artifacts/15341614844) | `1d09589c1113b9025818e953cea3a58c3ec66ed88703b708b094740f0ccb7ec5` |
| sham | [15342129923](https://github.com/dylandlr/hearthbound/actions/runs/46340671147/artifacts/15342129923) | `59ebf677eb22d2e57f746199f5e99111461545f9ac85431398f19c16dba8a742` |
| no_event | [15342149880](https://github.com/dylandlr/hearthbound/actions/runs/46340671147/artifacts/15342149880) | `f79e3ae372eeb80c6997127dbe303556e069996c5c01471e0c4e91a7d9248e7d` |

The GitHub jobs share 108 of 109 runtime JAR hashes. The generated
`forge-1.20.1-47.4.10_mapped_official_1.20.1.jar` hash differs across all three
jobs. The evidence does not establish why those bytes differ or that the differences
are semantically irrelevant; byte-identical CI runtimes are **not** claimed.

The separate local cohort used the same complete 109-JAR hash list across all three
arms, digest `5547ecddc8a15b097029cc994d321912d46f5cb944a5dfd67571e9015fdeabd6`
for canonical sorted-key compact JSON of that list. It used one clean, empty-cache
Forge build with Temurin 17.0.21.1+2 and Gradle 8.8, one build attempt and no retries.
The final checkout remained clean and all JVMs stopped.

The immutable local preregistration was recorded before the first world
(SHA-256 `baabd733bb696b451cd86cc8a3c7a00c5c950eb8564e604629a48d0ea4bf3466`).
The retained local ZIP is 1,370,446 bytes, SHA-256
`4b5bf96fe43d4b3ff6592c98bfaaa4eb1a2557e39dde8ba9232e376c9458f2d9`.
It includes plan/build evidence, all three stopped evidence sets and console/replay
logs. The continuation workspace retains it under `c14-evidence/local-b9851817.zip`;
raw stopped worlds remain under `/tmp/hearthbound-actor-b9851817-local/world-physical-23001-{treatment,sham,noevent}`
in WSL. Local and GitHub cohorts are not pooled into a policy-seed or emergence claim.

[Machine-readable corrected evidence](evidence/civilization100/crop-actor/verified-b9851817.json)
records world identities, archive digests, per-file hashes, observation ticks and
private-surface hashes. Local archive availability depends on the continuation
workspace; GitHub artifacts have their recorded retention expiry.

## Earlier failed cohorts remain retained

| Source | Native workflow | Declared slots | Disposition |
| --- | --- | ---: | --- |
| `0b1231170d37623dc44fafa72810ebb4601e7c15` | [46339821865](https://github.com/dylandlr/hearthbound/actions/runs/46339821865) | 3 | Three compiled; three failed the pre-START raw-snapshot comparison. |
| `220421dbafd029511f1c87b708d9ddf83b9f11de` | [46340319042](https://github.com/dylandlr/hearthbound/actions/runs/46340319042) | 3 | Verifier-only continuation; three compiled and failed the same producer defect. |
| `b98518175eba2aa2ac99d9f589b6e215ffb2ccf5` | [46340671147](https://github.com/dylandlr/hearthbound/actions/runs/46340671147) | 3 | Three passed and independently replayed. |
| `b98518175eba2aa2ac99d9f589b6e215ffb2ccf5` | Local WSL, separate preregistration | 3 | Three passed and independently replayed. |

At native ticks 1081–1083, earlier private comparisons had equal raw hashes.
However, the outer Gson.toJson(result) response omitted explicit
`known[*].value:null` fields present in the JsonObject.toString() bytes used for
hashing and Base64. The independent verifier rejected that disagreement before
START. Inspection of the initial no-event world found exactly 21 null-vs-missing
differences: five near, five distant and eleven recipient fields. Raw baseline and
restored bytes agreed; the outer representation did not.

The fix uses JsonObject.toString() for the outer response too. The verifier still
requires exact bytes; it does not strip nulls or reinterpret failed records as passes.
A negative regression reproduces the omission and requires rejection.

All six failed archive digests were verified after download. Original ZIPs, logs,
snapshots and outcomes remain under `c14-evidence/0b123117` and
`c14-evidence/220421db` in the continuation workspace.
[Initial failed-world records](evidence/civilization100/crop-actor/failed-0b123117.json)
and [intermediate failed-world records](evidence/civilization100/crop-actor/failed-220421db.json)
retain identities, run/slot/source and artifact hashes. No post-event actor outcome
is inferred from these failures.

## Contract, verifier and review evidence

The corrected source passed 26 local Linux actor-boundary/replay tests and each
corrected GitHub job's architecture/import step. Independent review challenged
observer geometry, duplicate positions, native provenance, packet acceptance,
expiry, known/menu consistency, policy-score-only changes, empty/foreign phase
substitution, raw hashes and explicit-null serialization. Synthetic snapshots are
negative-oracle tests, not native trial evidence. The lexical architecture guard
does not establish whole-program information flow.

The exact-source [Java 17 contract run](https://github.com/dylandlr/hearthbound/actions/runs/46340677504)
passed 20 delivery groups, 11 scenario groups, reservation checks and 79
Python/cross-language tests. All five stages exited zero. Downloaded artifact
15342082564 has SHA-256
`88378b1ec2e39fc4a0b4f0375d9715c6f7e74e9047cdbe7becf05609455aba36`;
all 46 recorded source/fixture hashes matched the checkout. The prior `0b123117`
contract evidence remains recorded in the machine-readable report.

At the post-actor CI snapshot, 12 of 18 corrected-source workflows had succeeded,
one harvest workflow was running and five broader workflows were queued. This
report does not claim all CI completed or certify those pending regressions.

## Reproduction and next gate

Use a checkout at the exact corrected SHA and downloaded/extracted artifact:

```sh
python3 -B scripts/run_crop_actor_probe.py physical-23001-treatment \
  /path/to/actor-evidence --replay \
  --source b98518175eba2aa2ac99d9f589b6e215ffb2ccf5
```

Supply the expected arm independently; repeat for sham and noevent artifacts.
The separate continuation audit additionally compared measurement script hashes
against this checkout and retained per-file digests.

Resume #323 with a prospective ordinary-worker fixture that preserves farm custody:
verify real LivingTick ordering before/after the intervention and unloaded actor
sensing, then production scheduler-to-actor isolation. Keep this method fixture as
a regression. CF-21 observer I/O faults, C03 learning, baseline #227,
QA #348/#353/#354 and specialization #346 remain open. No draft PR was merged.
