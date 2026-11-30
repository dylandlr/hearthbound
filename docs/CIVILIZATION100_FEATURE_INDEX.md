# Civilization-100 feature and milestone index

**116 of 116 original feature IDs now have GitHub issues:** 110 newly published and six existing
issues preserved. Publication-time API readback found no missing or duplicate feature IDs. The 110
new bodies matched the original ticket and same-ID engineering worksheet, including their acceptance
clauses and ten initially unchecked engineering phases. Later evidence-based issue updates are tracked
separately. This is complete ticket publication, not completed feature development.

## Standing mission and working rule

Preserve the 100-generalist Minecraft/Forge/Create civilization mission, deep-learning-first development,
emergent occupations, and experimental disruptions. LLM controllers remain deferred. Authored fixtures,
RLS cost learning, scripted actions, green CI and inferred labels are not evidence of deep MARL or
civilization emergence by themselves.

For each ticket, consult only references that materially affect its design, implementation or evaluation.
Record source/version/page or section, finding, decision, test and transfer limits; distinguish primary
sources from reading reports and prior summaries. Routine mechanics may have justified research-not-
applicable entries. The source rule is committed in
[AGENTS.md at 7cf3730e](https://github.com/dylandlr/hearthbound/blob/7cf3730e64433849c56952f88780284f8f98b2a0/AGENTS.md),
with broader policy integration tracked by [PR #228](https://github.com/dylandlr/hearthbound/pull/228).

All new issues follow requirements, technical design, test design, implementation, code review, QA,
AI validation, Minecraft validation, integration and acceptance. Applicability must be explained;
creating a worksheet never certifies a phase complete. Refine epic dependencies into ticket-level
prerequisites and assign an owner before implementation.

## Standalone job-specialization milestone

[C04 — Job specialization, tracking issue #346](https://github.com/dylandlr/hearthbound/issues/346)
links all eight C04 children. It retains the 100-generalist starting condition, no assigned occupations,
quotas or role locks, inferred unknown/mixed occupations, voluntary work and career mobility, and the
original C04-08 gate: task entropy, mutual information, persistence and interdependence with metrics and
controls across **20 held-out seeds**, without fixed quotas. This is a milestone tracking issue; it does
not claim that a native GitHub milestone object was created or that specialization has been achieved.

## Epic coverage

| Epic | Scope | Feature tickets |
| --- | --- | ---: |
| C00 | Research and architecture | 5 |
| C01 | Cognition and identity | 7 |
| C02 | Embodied Minecraft actions | 8 |
| C03 | Multiagent learning | 9 |
| C04 | Job specialization | 8 |
| C05 | Construction | 8 |
| C06 | Technology discovery | 8 |
| C07 | Economy and industry | 7 |
| C08 | Personality and social life | 6 |
| C09 | Families and generations | 5 |
| C10 | Politics and institutions | 7 |
| C11 | Culture | 4 |
| C12 | Regions and settlements | 5 |
| C13 | Player interaction | 5 |
| C14 | Experimental disruptions and events | 15 |
| C15 | Validation and release | 9 |

## Active handoff — 28 November 2026

**Current ticket C14-02 / [#323](https://github.com/dylandlr/hearthbound/issues/323), ownership contract review and QA; updated 29 November 2026.** The separately reviewed `crop-ownership-v1` specification and standalone executable model are verified at `8157949a` on draft #355. All 37 ownership groups, 6,561 bounded action sequences, 107 crop regressions, and the full six-stage contract suite pass. Both exact-source CI runs passed with all 49 input hashes independently verified. Actual Forge compilation passed on a merge-test commit with the identical tree. [Ownership validation and exact evidence](C14_CROP_OWNERSHIP_VALIDATION.md) · [Contract and 19 prospective native cases](https://github.com/dylandlr/hearthbound/blob/8157949a384bfb3a48d1104a791e34c814f58d07/docs/C14_CROP_OWNERSHIP_CONTRACT.md).

The contract defines atomic full-guard acquisition at START, first-owner refusal without preemption, mutation release after verified successful durable START, exact ownership at every write, retained refusal/release history and quarantine on uncertainty or restart. Same-tick refusal retry and foreign-context refusal mixing were corrected during review. Evidence attestations are trusted model inputs; no durable ownership I/O or native coexistence was executed. All native world classes remain unchanged and existing crop admission still rejects enrolled workers.

**Resume #323 with the versioned native ownership bridge and durability protocol.** Map all village/actor/haul/mill custody into one authoritative arbiter, specify acquisition/release/save-checkpoint ordering and global fences for unknown ownership, then preregister and run OW-N01–OW-N19 before enabling coexistence. All 19 native cases are NOT RUN. Production scheduler-to-actor isolation and CF-21 observer I/O faults follow this gate. CF-19/20 as a whole, C03, baseline #227, QA #348/#353/#354 and specialization #346 remain open; stacked draft PRs remain unmerged.

**Prior ordinary-worker sensing gate.** The ordinary-worker sensing prerequisite is verified at `8f765c40`: all three [GitHub worlds](https://github.com/dylandlr/hearthbound/actions/runs/46351392476) and all three separately preregistered local worlds passed native execution and independent replay. Treatment observed two missing crops, sham zero, and each stale world captured 31 unloaded LivingTick pairs, including two complete pairs after all four facts expired, before refreshing on return. The final snapshot precedes ticket release while strict actor identity remains checkable. All 107 crop tests and exact-source contracts pass. [Full report, archives and original failures](C14_CROP_WORKER_VALIDATION.md).

Across all worker versions, 24 qualifying worlds started: 19 passes and 5 retained failures; three diagnostics remain separate. The final local worlds share 109/109 JAR hashes, final CI 108/109, and combined CI/local 104/109; semantic equivalence of differing generated artifacts is unestablished. These are one-worker, seed 23001, authored WAIT fixtures; no learned adaptation or simultaneous scheduler/worker integration is claimed.

**Earlier physical milestones on #323.** At `3f25f9b1`, independent replay now covers all eleven planned physical slots in distinct Forge worlds. Attempt 1 verified nine and had two builds time out before world startup. Attempt 2 ran those two slots. One verified a three-write partial failure. The other recorded one crop gone at START, all eight back on disk after a kill, and a pending transition that refused to run again. Neither seed's sham or no-event control lost a standing crop. The separate post-acknowledgement world retained an APPLIED receipt while its saved crops reverted. [Validation, original failures and reproduction](C14_CROP_TREATMENT_VALIDATION.md).

At [f108b69f on draft #355](https://github.com/dylandlr/hearthbound/commit/f108b69f55a1ee144b1bb9b1b5eab84145f96ac2), two fresh native worlds verified the remaining CF-14 interruption windows. The pre-write diagnostic showed eight mature crops and zero writes. After the fourth write the diagnostic showed four mature crops. Both worlds reopened with eight mature crops, no ordinary AFTER record, no receipt, an active reservation and the original pending START. Both refused rearming. All thirteen declared worlds on this source passed the first attempt and independent replay, including the eleven physical regressions. [Interruption results and reproduction](C14_CROP_TREATMENT_VALIDATION.md#two-further-crashes-inside-the-native-start).

**C14-02 native harvest verified, 29 November 2026.** The [corrected native run](https://github.com/dylandlr/hearthbound/actions/runs/46286522131) at `9fa541dd` passed six fresh worlds using the same 109 runtime JAR hashes. At seeds 23001 and 23002 respectively the treatment produced 4 wheat / 11 seeds and 4 wheat / 9 seeds. Sham and no-event each produced 8 wheat / 26 seeds at 23001 and 8 wheat / 21 seeds at 23002. All 84 scheduled observations, saved blocks and reported comparisons passed offline replay. A separate local treatment world produced 4 wheat / 11 seeds. The earlier verifier import failure remains recorded separately. [Report, raw archives and reproduction](C14_CROP_TREATMENT_VALIDATION.md#measured-harvest-in-six-native-worlds).

**CF-19/20 isolated method fixture verified at `b9851817`, 29 November 2026.** All three [corrected GitHub worlds](https://github.com/dylandlr/hearthbound/actions/runs/46340671147) and three separately preregistered local worlds passed native execution and independent artifact replay. Treatment actors learned two missing crops among four configured crop positions only after sensing; sham/no-event observed none. Distant facts, contact provenance, expiry and exact surfaces under eight undispatched private plans passed. These are explicit method calls with ephemeral data, not ordinary enrolled-worker behavior. All six prior pre-START serialization failures remain recorded. The local arms share all 109 runtime JAR hashes; CI shares 108/109 with an unexplained generated mapped-Forge hash difference. [Actor validation, artifacts, failures and scope](C14_CROP_ACTOR_VALIDATION.md).

### Prior reservations

CF-10 exclusive fixture and transition ownership passed in all four declared Forge worlds at `e7bfcf32` on [draft #355](https://github.com/dylandlr/hearthbound/pull/355). The six related CI workflows verified 37 of 37 distinct worlds, including a separate claim-before-marker interruption. Competing contexts could not acquire or release the incumbent claim. A cold reopen retained ACTIVE after both a pending START and an acknowledged END interrupted before release. No-event retained only the enclosing fixture. [Reservation validation](C14_CROP_RESERVATIONS.md).

### Prior admission and timing evidence

The [#230 sham transition dependency](C00_SHAM_TRANSITION_VALIDATION.md) passed in seven fresh Forge worlds at `455923ec38b6e0d0b0ddadcd94a526651951395e`. Seven earlier receiver-identity failures remain recorded. Native START and END, full transition IDs, explicit reconciliation, held capture-only intents and no duplicate settlement were verified. The worlds retained their crops and chest sentinel through reopen.

CF-08/09 advanced on [draft #355](https://github.com/dylandlr/hearthbound/pull/355) at [c347a54a](https://github.com/dylandlr/hearthbound/commit/c347a54a9ac9090054d9a80954d268107f869bae). At sham START the native hook checks the enrolled footprint and one-block guard against the level, checks chunk availability, then inspects every candidate and its farmland before polling the scheduler. The clean source passed 20 Java scheduler groups, 11 scenario groups and 68 Python/cross-language tests.

The [native preflight run](https://github.com/dylandlr/hearthbound/actions/runs/46200519148) admitted the intact eight-plot fixture, rejected a narrowed world border, and admitted the restored border. The last candidate then failed separate probes for changed farmland moisture, air, a chest and immature wheat. At tick 1200 the immature eighth crop held START before journal preparation. Independent vanilla reads found seven mature crops, one immature crop and eight moist farmland supports. The runner reopened the journal and verified an empty receipt set, no pending intent and cursor −1. The artifact ZIP digest and saved world UUID match the native record ([artifact 15285364537](https://github.com/dylandlr/hearthbound/actions/runs/46200519148/artifacts/15285364537), SHA-256 `a80cbadbc0fe3b756ac9b2b1b974c0ce4e9e5d0e7e7229abc57942f0c9b3ad03`, UUID `335dd138-0ba5-4835-b935-3ccb70953959`).

All eight distinct Forge worlds passed. Replay of the seven sham regression archives verified bound transition IDs, witness hashes, pending intents and settlement across restart. [Per-world artifact identities and results](evidence/civilization100/crop-preflight.json).

[Subsequent CF-08/10/18 evidence](C14_NATIVE_CROP_ADMISSION.md) on draft #355 reaches `ae33d6b1`. The read-only gate now uses immediately available full chunks, checks native farm custody, and applies to no-event observation at tick 1200. Final GitHub verification covered 23 of 24 declared worlds, including all five geometry, nine timing and eight sham cases. Both earlier custody worlds passed. Four separate local worlds at the final source reproduced the virgin-chunk, guard-only, real-farmer and no-event boundary refusals. Final-source custody CI observed the orphan slot and retained a pre-world build timeout for the farmer. The six-world harvest, physical partial-effect recovery and information-isolation checks remain open. C03, baseline #227 and parallel QA #348/#353/#354 remain separate. #346 tracks specialization.

[Prior timing and witness validation](C00_CROP_TICK_WITNESS_VALIDATION.md) · [Standing continuation rule](../AGENTS.md#continue-the-approved-plan).

## Current engineering work

- [C14-01 / #233](https://github.com/dylandlr/hearthbound/issues/233): the durable delivery core is
  implemented in [PR #234](https://github.com/dylandlr/hearthbound/pull/234). Java 17 compilation,
  20 Java contract groups and 41 Python/cross-language tests passed; existing Forge compatibility CI
  also passed. The separate seeded scenario layer in
  [PR #352](https://github.com/dylandlr/hearthbound/pull/352) now passes both strict Java 17 runs:
  20 delivery groups, 11 scenario groups and 58 Python/cross-language tests. Configured block scopes,
  paired plans and empty-control identities are bound; native scope enforcement, physical sham
  controls, physical adapters, actor isolation and final native acceptance remain open. See
  [the artifact verification](C14_SEEDED_SCENARIO_VALIDATION.md).
- [C00-02 / #227](https://github.com/dylandlr/hearthbound/issues/227): all five historical v0.23 artifacts
  were downloaded and verified, and all four raw trial histories were replayed. See
  [the baseline artifact audit](C00_BASELINE_ARTIFACT_AUDIT.md). The
  [branch ancestry audit](C00_BRANCH_ANCESTRY_AUDIT.md) covers 224 remote branches and 196 open PRs
  at its recorded snapshot. The bounded PR210 semantic mapping is complete, with a selective
  reliability-evidence correction in [PR #351](https://github.com/dylandlr/hearthbound/pull/351)
  and [QA #350](https://github.com/dylandlr/hearthbound/issues/350). Its unchanged five-world native
  pipeline passed, with all six archive digests verified and independent trusted-context replay
  matching the acceptance result. The [validation report](C00_RELIABILITY_VALIDATION.md) keeps the
  separate broad-smoke failures visible. Other relevant reconciliation and integration selection
  remain open.
- [PR #275](https://github.com/dylandlr/hearthbound/pull/275): closes the independent native-furnace
  counter comparison gap discovered during that audit. Four fresh native trials and clean restarts
  passed, with all artifact digests checked and physical audits independently replayed. The
  [validation report](C00_FURNACE_WITNESS_VALIDATION.md) retains those results and the separate smoke
  matrix failures; integration remains open.
- [QA follow-up #348](https://github.com/dylandlr/hearthbound/issues/348): the reviewed
  insertion-time arrival witness in [PR #349](https://github.com/dylandlr/hearthbound/pull/349)
  preserves inventory conservation and both existing geometry limits, retains later movement
  separately and rejects missing or foreign evidence. Local regressions and Java 17 Forge
  compilation passed. Nine of eleven declared smoke slots yielded independently verified native
  arrival records; two failed readiness before any arrival test. All nine later positions were
  still within the existing smoke radius, so these runs do not demonstrate a later out-of-range
  case or resolve the historical failure causes. The [validation report](C00_HAUL_ARRIVAL_VALIDATION.md)
  retains all eleven slots and both failed workflows. Integration remains open.
- [C14-02 / #323](https://github.com/dylandlr/hearthbound/issues/323): the next physical crop-failure
  feature keeps the original criteria: actual harvest loss measured and paired control unchanged.
  Its [reviewed design and 22 named tests](C14_CROP_FAILURE_DESIGN.md) define bounded
  START-only destruction and real harvested-output measurement. The native context, admission,
  reservation, partial-write/restart and six-world harvest evidence now appear in the
  [physical validation report](C14_CROP_TREATMENT_VALIDATION.md). CF-19/20 actor-method validation
  has [six verified worlds and six earlier failures retained](C14_CROP_ACTOR_VALIDATION.md); worker/learning integration
  and final acceptance remain open.
- [QA #353](https://github.com/dylandlr/hearthbound/issues/353): the
  [retained native lifecycle failure](C00_CITIZEN_LIFECYCLE_FAILURE.md) distinguishes completed
  material transfer from a later exact-UUID alive→dead→absent sequence. Required diagnostics failed;
  the physical cause and integration disposition remain open.
- [QA #354](https://github.com/dylandlr/hearthbound/issues/354): two PR349 slots and one PR351 slot
  timed out at server readiness after successful preflight. No arrival or policy result is inferred
  from these unavailable native observations. Stage-specific startup diagnosis and correction
  remain open; the existing deadlines were not extended and failed attempts were not replaced.

The QA follow-ups are additional defect tickets; they do not change the original 116-feature inventory.

The issue pages are authoritative for current progress. The phase notes below are a publication-time
snapshot, not an automated live status feed. All feature issues remained open at readback.

## C00 — Research and architecture

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C00-01 | Reference registry | [#229](https://github.com/dylandlr/hearthbound/issues/229) | Registry requirements; source inventory open |
| C00-02 | Branch baseline | [#227](https://github.com/dylandlr/hearthbound/issues/227) | Artifact audit verified; branch reconciliation open |
| C00-03 | Architecture contracts | [#230](https://github.com/dylandlr/hearthbound/issues/230) | Contract planning |
| C00-04 | Experiment protocol | [#231](https://github.com/dylandlr/hearthbound/issues/231) | Experiment protocol planning |
| C00-05 | Release governance | [#232](https://github.com/dylandlr/hearthbound/issues/232) | Release governance planning |

## C01 — Cognition and identity

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C01-01 | Identity and lifecycle | [#235](https://github.com/dylandlr/hearthbound/issues/235) | Planned |
| C01-02 | Local perception | [#236](https://github.com/dylandlr/hearthbound/issues/236) | Planned |
| C01-03 | Attention | [#237](https://github.com/dylandlr/hearthbound/issues/237) | Planned |
| C01-04 | Memory | [#238](https://github.com/dylandlr/hearthbound/issues/238) | Planned |
| C01-05 | Needs and affect | [#239](https://github.com/dylandlr/hearthbound/issues/239) | Planned |
| C01-06 | Belief and planning | [#240](https://github.com/dylandlr/hearthbound/issues/240) | Planned |
| C01-07 | Decision receipts | [#241](https://github.com/dylandlr/hearthbound/issues/241) | Planned |

## C02 — Embodied Minecraft actions

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C02-01 | Navigation | [#242](https://github.com/dylandlr/hearthbound/issues/242) | Planned |
| C02-02 | Block manipulation | [#243](https://github.com/dylandlr/hearthbound/issues/243) | Planned |
| C02-03 | Inventory and equipment | [#244](https://github.com/dylandlr/hearthbound/issues/244) | Planned |
| C02-04 | Food and survival | [#245](https://github.com/dylandlr/hearthbound/issues/245) | Planned |
| C02-05 | Farming and animals | [#246](https://github.com/dylandlr/hearthbound/issues/246) | Planned |
| C02-06 | Craft and smelt | [#247](https://github.com/dylandlr/hearthbound/issues/247) | Planned |
| C02-07 | Combat and defense | [#248](https://github.com/dylandlr/hearthbound/issues/248) | Planned |
| C02-08 | Forge/Create adapter | [#249](https://github.com/dylandlr/hearthbound/issues/249) | Planned |

## C03 — Multiagent learning

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C03-01 | Parallel environment | [#250](https://github.com/dylandlr/hearthbound/issues/250) | Planned |
| C03-02 | Baseline suite | [#251](https://github.com/dylandlr/hearthbound/issues/251) | Planned |
| C03-03 | Recurrent MAPPO | [#252](https://github.com/dylandlr/hearthbound/issues/252) | Planned |
| C03-04 | Hierarchical options | [#253](https://github.com/dylandlr/hearthbound/issues/253) | Planned |
| C03-05 | Reward ledger | [#254](https://github.com/dylandlr/hearthbound/issues/254) | Planned |
| C03-06 | Credit assignment | [#255](https://github.com/dylandlr/hearthbound/issues/255) | Planned |
| C03-07 | Training orchestration | [#256](https://github.com/dylandlr/hearthbound/issues/256) | Planned |
| C03-08 | Transfer parity | [#257](https://github.com/dylandlr/hearthbound/issues/257) | Planned |
| C03-09 | Learning gate | [#258](https://github.com/dylandlr/hearthbound/issues/258) | Planned |

## C04 — Job specialization

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C04-01 | Generalist initialization | [#259](https://github.com/dylandlr/hearthbound/issues/259) | Planned |
| C04-02 | Skill acquisition | [#260](https://github.com/dylandlr/hearthbound/issues/260) | Planned |
| C04-03 | Latent roles | [#261](https://github.com/dylandlr/hearthbound/issues/261) | Planned |
| C04-04 | Occupation inference | [#262](https://github.com/dylandlr/hearthbound/issues/262) | Planned |
| C04-05 | Comparative advantage | [#263](https://github.com/dylandlr/hearthbound/issues/263) | Planned |
| C04-06 | Labor market | [#264](https://github.com/dylandlr/hearthbound/issues/264) | Planned |
| C04-07 | Career mobility | [#265](https://github.com/dylandlr/hearthbound/issues/265) | Planned |
| C04-08 | Specialization gate | [#266](https://github.com/dylandlr/hearthbound/issues/266) | Planned |

## C05 — Construction

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C05-01 | Site survey | [#267](https://github.com/dylandlr/hearthbound/issues/267) | Planned |
| C05-02 | Design grammar | [#268](https://github.com/dylandlr/hearthbound/issues/268) | Planned |
| C05-03 | Material planning | [#269](https://github.com/dylandlr/hearthbound/issues/269) | Planned |
| C05-04 | Collaborative construction | [#270](https://github.com/dylandlr/hearthbound/issues/270) | Planned |
| C05-05 | Functional buildings | [#271](https://github.com/dylandlr/hearthbound/issues/271) | Planned |
| C05-06 | Roads and infrastructure | [#272](https://github.com/dylandlr/hearthbound/issues/272) | Planned |
| C05-07 | Repair and expansion | [#273](https://github.com/dylandlr/hearthbound/issues/273) | Planned |
| C05-08 | Town detection | [#274](https://github.com/dylandlr/hearthbound/issues/274) | Planned |

## C06 — Technology discovery

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C06-01 | Knowledge graph | [#276](https://github.com/dylandlr/hearthbound/issues/276) | Planned |
| C06-02 | Experiment interface | [#277](https://github.com/dylandlr/hearthbound/issues/277) | Planned |
| C06-03 | Discovery validation | [#278](https://github.com/dylandlr/hearthbound/issues/278) | Planned |
| C06-04 | Research strategy | [#279](https://github.com/dylandlr/hearthbound/issues/279) | Planned |
| C06-05 | Teaching and diffusion | [#280](https://github.com/dylandlr/hearthbound/issues/280) | Planned |
| C06-06 | Knowledge loss | [#281](https://github.com/dylandlr/hearthbound/issues/281) | Planned |
| C06-07 | Create technology | [#282](https://github.com/dylandlr/hearthbound/issues/282) | Planned |
| C06-08 | Novel mechanics boundary | [#283](https://github.com/dylandlr/hearthbound/issues/283) | Planned |

## C07 — Economy and industry

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C07-01 | Property and custody | [#284](https://github.com/dylandlr/hearthbound/issues/284) | Planned |
| C07-02 | Barter and prices | [#285](https://github.com/dylandlr/hearthbound/issues/285) | Planned |
| C07-03 | Contracts | [#286](https://github.com/dylandlr/hearthbound/issues/286) | Planned |
| C07-04 | Supply chains | [#287](https://github.com/dylandlr/hearthbound/issues/287) | Planned |
| C07-05 | Storage and transport | [#288](https://github.com/dylandlr/hearthbound/issues/288) | Planned |
| C07-06 | Industrial automation | [#289](https://github.com/dylandlr/hearthbound/issues/289) | Planned |
| C07-07 | Economic observability | [#290](https://github.com/dylandlr/hearthbound/issues/290) | Planned |

## C08 — Personality and social life

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C08-01 | Temperament | [#291](https://github.com/dylandlr/hearthbound/issues/291) | Planned |
| C08-02 | Learned personality | [#292](https://github.com/dylandlr/hearthbound/issues/292) | Planned |
| C08-03 | Relationships | [#293](https://github.com/dylandlr/hearthbound/issues/293) | Planned |
| C08-04 | Communication | [#294](https://github.com/dylandlr/hearthbound/issues/294) | Planned |
| C08-05 | Leisure and recreation | [#295](https://github.com/dylandlr/hearthbound/issues/295) | Planned |
| C08-06 | Social learning | [#296](https://github.com/dylandlr/hearthbound/issues/296) | Planned |

## C09 — Families and generations

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C09-01 | Reproduction and kinship | [#297](https://github.com/dylandlr/hearthbound/issues/297) | Planned |
| C09-02 | Inheritance | [#298](https://github.com/dylandlr/hearthbound/issues/298) | Planned |
| C09-03 | Child development | [#299](https://github.com/dylandlr/hearthbound/issues/299) | Planned |
| C09-04 | Households | [#300](https://github.com/dylandlr/hearthbound/issues/300) | Planned |
| C09-05 | Death and succession | [#301](https://github.com/dylandlr/hearthbound/issues/301) | Planned |

## C10 — Politics and institutions

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C10-01 | Collective proposals | [#302](https://github.com/dylandlr/hearthbound/issues/302) | Planned |
| C10-02 | Voting and delegation | [#303](https://github.com/dylandlr/hearthbound/issues/303) | Planned |
| C10-03 | Coalitions and leadership | [#304](https://github.com/dylandlr/hearthbound/issues/304) | Planned |
| C10-04 | Norms and enforcement | [#305](https://github.com/dylandlr/hearthbound/issues/305) | Planned |
| C10-05 | Negotiation games | [#306](https://github.com/dylandlr/hearthbound/issues/306) | Planned |
| C10-06 | EGTA | [#307](https://github.com/dylandlr/hearthbound/issues/307) | Planned |
| C10-07 | Institutional adaptation | [#308](https://github.com/dylandlr/hearthbound/issues/308) | Planned |

## C11 — Culture

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C11-01 | Cultural transmission | [#309](https://github.com/dylandlr/hearthbound/issues/309) | Planned |
| C11-02 | Collective identity | [#310](https://github.com/dylandlr/hearthbound/issues/310) | Planned |
| C11-03 | History and records | [#311](https://github.com/dylandlr/hearthbound/issues/311) | Planned |
| C11-04 | Recreation institutions | [#312](https://github.com/dylandlr/hearthbound/issues/312) | Planned |

## C12 — Regions and settlements

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C12-01 | Migration | [#313](https://github.com/dylandlr/hearthbound/issues/313) | Planned |
| C12-02 | Multiple settlements | [#314](https://github.com/dylandlr/hearthbound/issues/314) | Planned |
| C12-03 | Interregional trade | [#315](https://github.com/dylandlr/hearthbound/issues/315) | Planned |
| C12-04 | Diplomacy | [#316](https://github.com/dylandlr/hearthbound/issues/316) | Planned |
| C12-05 | Territory | [#317](https://github.com/dylandlr/hearthbound/issues/317) | Planned |

## C13 — Player interaction

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C13-01 | Citizen inspector | [#318](https://github.com/dylandlr/hearthbound/issues/318) | Planned |
| C13-02 | Colony interaction | [#319](https://github.com/dylandlr/hearthbound/issues/319) | Planned |
| C13-03 | Multiplayer | [#320](https://github.com/dylandlr/hearthbound/issues/320) | Planned |
| C13-04 | Gameplay onboarding | [#321](https://github.com/dylandlr/hearthbound/issues/321) | Planned |
| C13-05 | Modpack distribution | [#322](https://github.com/dylandlr/hearthbound/issues/322) | Planned |

## C14 — Experimental disruptions and events

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C14-01 | Event scheduler | [#233](https://github.com/dylandlr/hearthbound/issues/233) | Delivery-core QA verified; generation and native gates open |
| C14-02 | Crop failure | [#323](https://github.com/dylandlr/hearthbound/issues/323) | Planned |
| C14-03 | Resource depletion | [#324](https://github.com/dylandlr/hearthbound/issues/324) | Planned |
| C14-04 | Weather and hazards | [#325](https://github.com/dylandlr/hearthbound/issues/325) | Planned |
| C14-05 | Hostile mobs | [#326](https://github.com/dylandlr/hearthbound/issues/326) | Planned |
| C14-06 | Infrastructure failure | [#327](https://github.com/dylandlr/hearthbound/issues/327) | Planned |
| C14-07 | Specialist loss | [#328](https://github.com/dylandlr/hearthbound/issues/328) | Planned |
| C14-08 | Population shock | [#329](https://github.com/dylandlr/hearthbound/issues/329) | Planned |
| C14-09 | Trade interruption | [#330](https://github.com/dylandlr/hearthbound/issues/330) | Planned |
| C14-10 | Technology shock | [#331](https://github.com/dylandlr/hearthbound/issues/331) | Planned |
| C14-11 | Communication disruption | [#332](https://github.com/dylandlr/hearthbound/issues/332) | Planned |
| C14-12 | Political shock | [#333](https://github.com/dylandlr/hearthbound/issues/333) | Planned |
| C14-13 | Compound events | [#334](https://github.com/dylandlr/hearthbound/issues/334) | Planned |
| C14-14 | Recovery evaluation | [#335](https://github.com/dylandlr/hearthbound/issues/335) | Planned |
| C14-15 | Natural event director | [#336](https://github.com/dylandlr/hearthbound/issues/336) | Planned |

## C15 — Validation and release

| Ticket | Feature | Issue | Phase at publication |
| --- | --- | --- | --- |
| C15-01 | Evidence pipeline | [#337](https://github.com/dylandlr/hearthbound/issues/337) | Planned |
| C15-02 | Observatory | [#338](https://github.com/dylandlr/hearthbound/issues/338) | Planned |
| C15-03 | Performance budget | [#339](https://github.com/dylandlr/hearthbound/issues/339) | Planned |
| C15-04 | Persistence | [#340](https://github.com/dylandlr/hearthbound/issues/340) | Planned |
| C15-05 | Emergence audit | [#341](https://github.com/dylandlr/hearthbound/issues/341) | Planned |
| C15-06 | Integrated campaign | [#342](https://github.com/dylandlr/hearthbound/issues/342) | Planned |
| C15-07 | Long horizon | [#343](https://github.com/dylandlr/hearthbound/issues/343) | Planned |
| C15-08 | Release demo | [#344](https://github.com/dylandlr/hearthbound/issues/344) | Planned |
| C15-09 | Release package | [#345](https://github.com/dylandlr/hearthbound/issues/345) | Planned |

## Original artifacts and verification

The source packages are [civilization100_tickets.zip](https://chatgpt.com/library?file_id=libfile_3a0aa6252e508191900f383858fa0c43&account_id=personal)
and [civilization100_engineering_workflow.zip](https://chatgpt.com/library?file_id=libfile_129153ded8288191a26e5e969268ed79&account_id=personal).
Both remain unchanged. All 232 individual ticket/worksheet hashes were rechecked after publication.
The source ticket ZIP SHA-256 is `3059455bd5ed3f5882aff1214632f1cb73596d0abcd11500c88fcdf06ee086b1`;
the workflow ZIP SHA-256 is `62b1f4cc1fd64d68fc0a9f67d59a2ae9a925c53d8e128bc00a52358ea0bba63d`.

[The machine-readable issue map](evidence/civilization100/feature-issue-index.json) records IDs,
URLs, source hashes, publication disposition and readback hashes. Reused issue bodies can evolve
through authorized engineering work; the receipt hashes describe the captured readback, not a lock
against later updates. [The publication verification](evidence/civilization100/feature-publication-verification.json)
records the missing/duplicate/body-fidelity checks. No acceptance threshold was weakened to turn a
Planned item into a completed feature.
