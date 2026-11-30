# C14-02 / #323: actor-method validation

## Current disposition — 29 November 2026

The isolated native actor-method fixture is implemented on draft PR #355 at
`b98518175eba2aa2ac99d9f589b6e215ffb2ccf5`. Its corrected native cohort is **pending**.
The 26 local Linux tests pass. No completed native actor comparison is claimed yet.
This is separate from the already verified six-world harvest at `9fa541dd`.

The [protocol](https://github.com/dylandlr/hearthbound/blob/b98518175eba2aa2ac99d9f589b6e215ffb2ccf5/docs/C14_CROP_ACTOR_BOUNDARY.md)
uses three real native villagers outside the crop guard and ephemeral economy data.
Existing sensing, contact exchange, known-fact expiry and menu/score methods run only
through explicit fixture commands. Production enrollment, LivingTick work dispatch,
custody rules and learning stay outside the claim.

## Source and attempt accounting

| Source | Native workflow | Planned slots | Current disposition |
| --- | --- | ---: | --- |
| `0b123117` | [46339821865](https://github.com/dylandlr/hearthbound/actions/runs/46339821865) | 3 | All three compiled; all three failed the pre-START raw-snapshot comparison. |
| `220421db` | [46340319042](https://github.com/dylandlr/hearthbound/actions/runs/46340319042) | 3 | Verifier-only continuation; pending, with the same known producer defect. Retain its eventual disposition separately. |
| `b9851817` | [46340671147](https://github.com/dylandlr/hearthbound/actions/runs/46340671147) | 3 | Corrected serializer; pending. |
| `b9851817` local WSL | Separate preregistered cohort | 3 | Cold build in progress; no world started at this record. |

Only the first row has completed native dispositions at this update: **0/3 complete,
3/3 failed**. A later pass must not replace these worlds. All cohorts use seed 23001
and treatment/sham/no-event, but distinct world identities. This small fixture does
not establish uncertainty over policy seeds, general adaptation or emergence.

## Diagnosed native failure

At native ticks 1081–1083, the eight private-plan comparisons had equal raw hashes.
However, the outer `Gson.toJson(result)` response omitted explicit
`known[*].value:null` fields present in the `JsonObject.toString()` bytes used for
hashing and Base64. The independent verifier rejected that disagreement before
START. Inspection found exactly 21 null-vs-missing differences in the no-event
world: five near, five distant and eleven recipient fields. Raw baseline/restored
bytes and their digest agreed; the outer representation did not.

The fix uses `JsonObject.toString()` for the outer response as well. The verifier
still requires exact raw bytes; it does not strip nulls or reinterpret the failed
records as successful. A regression reproduces the omission and requires rejection.

| Arm | Native world UUID | Artifact | SHA-256 |
| --- | --- | --- | --- |
| No event | `4bbe738f-2172-4260-b4c7-752de62abad1` | [15342440524](https://github.com/dylandlr/hearthbound/actions/runs/46339821865/artifacts/15342440524) | `c311dfe6306a888b33a6cdac3a7b38de4c8ac6bb734a6bc40c5ec2f1ea393152` |
| Sham | `3d48728d-e6a3-4364-8ebb-c66c3a207408` | [15341427225](https://github.com/dylandlr/hearthbound/actions/runs/46339821865/artifacts/15341427225) | `0881c9b07cc2c666ea91f4b0e262cec52237835f7b50be85f8889d53b171ff6e` |
| Treatment | `d4774846-8e38-4fcb-b3a7-81a0f63e3f64` | [15342490607](https://github.com/dylandlr/hearthbound/actions/runs/46339821865/artifacts/15342490607) | `84a7e6df930b3100703b68ec58149d31009afd80b8df94776c2577f5bc8c4956` |

All three archive digests were verified after download. Original ZIPs, extracted
logs, snapshots and result files are retained in the continuation workspace under
`c14-evidence/0b123117`. [Machine-readable failed-world records](evidence/civilization100/crop-actor/failed-0b123117.json).
No post-event actor result is inferred from these pre-START failures.

## Contract and verifier evidence

At `0b123117`, the [Java 17 contract run](https://github.com/dylandlr/hearthbound/actions/runs/46339828981)
passed 20 delivery groups, 11 scenario groups, reservation checks and 79
Python/cross-language tests. Archive 15341094940 has SHA-256
`96339ba98b6de2d63e66c9120edd5c928004ac82988866cbe46350ca8e69b41b`;
the downloaded archive and all 46 recorded source/fixture hashes matched.

The final local Linux suite passes 26 tests. Independent review added checks for
observer geometry, duplicate positions, native fact provenance, packet acceptance,
expiry, known/menu consistency, policy-score-only changes and substitution of an
empty or foreign actor phase into an otherwise self-consistent private comparison.
Synthetic test snapshots are not native evidence. The lexical architecture guard
is not a whole-program dataflow proof.

## Next gate and limits

Complete and replay the corrected native cohort against its independently supplied
source SHA, context/registry/resources, full guard observations, stopped Anvil blocks,
actual actor surfaces and private-comparison bytes. Record every failed or unstarted
slot on the intervening revision and the separate local cohort.

Even a passing method fixture leaves ordinary enrolled-worker LivingTick timing,
unloaded actor sensing, full production scheduler-to-actor isolation, CF-21 observer
I/O faults and C03 learning open. Baseline #227, QA #348/#353/#354 and specialization
tracker #346 remain separate. No draft PR is merged by this work.
