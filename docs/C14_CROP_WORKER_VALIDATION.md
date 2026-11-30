# C14-02 / #323 ordinary-worker sensing validation

## Final native prerequisite result — 29 November 2026

**All three GitHub worlds and all three separately preregistered local worlds passed native execution and independent artifact replay** at [`8f765c40`](https://github.com/dylandlr/hearthbound/commit/8f765c4033da35c38aa1d4afaa285dbfbf5cdf1a). The final worker workflow [46351392476](https://github.com/dylandlr/hearthbound/actions/runs/46351392476) and exact-source contracts [46351399277](https://github.com/dylandlr/hearthbound/actions/runs/46351399277) both completed successfully on attempt 1. PR #355 remains draft.

| Environment / slot | World UUID | Native pairs | Unloaded / expired pairs | Crop refreshes / missing |
| --- | --- | ---: | ---: | ---: |
| GitHub / loaded-treatment | 32c7cd91-e43a-4b0f-bcc3-4df3b81bc8cc | 4 | 0 / 0 | 6 / 2 |
| GitHub / loaded-sham | fd08b78a-960d-47e2-a8d9-065020587f7e | 5 | 0 / 0 | 4 / 0 |
| GitHub / stale-unloaded | 4d09191d-8851-4397-9ff4-e9217032facf | 35 | 31 / 2 | 8 / 2 |
| Local / loaded-treatment | f2b072ff-c097-44be-b037-1fba5533227c | 4 | 0 / 0 | 6 / 2 |
| Local / loaded-sham | b550b7be-d174-4b2f-9f01-337e06d27e83 | 4 | 0 / 0 | 4 / 0 |
| Local / stale-unloaded | 1be1fb6f-6000-4f74-8f7d-77f2182a4cf8 | 35 | 31 / 2 | 8 / 2 |

Both stale worlds kept their original direct crop facts while distant and unloaded. Each records 31 native unloaded before/after pairs, including exactly 2 complete pairs after all four facts exceeded the 600-tick validity window. Returning to the loaded, nearby sources refreshed all four facts and revealed the two deliberately removed crops. Treatment and sham observed 2 and 0 missing crops respectively through the ordinary worker handler. Loaded arms recorded 2 authored WAIT decisions/settlements; stale arms recorded 12. These are sensing and provenance results, not learned recovery.

The stopped village and same live actor were captured while ticket (128, 0) remained held; the next probe-stop receipt confirmed release with explicit null ticket coordinates and unchanged frame count. CI snapshot/release ticks were 134/135, 147/148 and 752/753. The local stale world captured stopped state at 760. Saved identity/seed, village journal/outcomes, crop Anvil blocks and farmland verified in all six worlds. All nine measurement-script hashes per world matched the independently supplied exact source. Root replay additionally checked all three copied local artifacts.

All 107 crop tests pass (26 actor regressions and 81 worker tests). The final exact-source contracts passed 20 scheduler groups, 11 scenario groups, reservation contracts and 79 Python/cross-language tests; all 46 recorded inputs and five successful stage exit codes were independently checked. Every final preflight passed on its first attempt without retry: three CI builds and one local cohort build using the declared reused cache.

| Final GitHub artifact | ID | Bytes | ZIP SHA256 |
| --- | ---: | ---: | --- |
| contracts | 15346870538 | 7486 | 84153fca235a93eabeae466808b8d39c6e054ea9c8f4743ca14ef7a09f40537c |
| sham | 15345559876 | 315170 | dd8038239b2cb977013cec8fa2432e86e4e6dcb644760bb84ec4a63b0d2b9b86 |
| stale | 15346582809 | 605485 | 7e47208b3c10e841be43a94c1f9741673412cc1192383c4c1772f5497bd4eeea |
| treatment | 15347195004 | 311603 | 490a666de95eae6b520c4bdf7f76b2e1ca8a89131f50ad8f27a1bd88aa653d12 |

Local preregistration SHA256: `827da01c790318d9f5a6958995c396ccec9a6e3ccd224e9e11e7f097c1f9f564`. Local Forge build log SHA256: `4604170c974493be7350dff4cc28c40d35136d65a872043f24dd6eae2a2315df`. The archive `c14-evidence/worker-8f765c40-local.zip` is 809,977 bytes with 168 files byte-verified against Linux originals and copied files; SHA256 `4c01dddd38d8a1d7ad066c00bd741d58e658cf20a6ccee80a96904ecdd67e476`. Complete raw local worlds remain separately preserved. Local archive paths are workspace evidence, not GitHub-hosted assets.

The three final local worlds share all 109 runtime JAR hashes and the compiled class-tree inventory. Final CI shares 108/109 JAR hashes; generated mapped Forge differs. Across the six final CI/local worlds, 104/109 match: mapped Ponder, Registrate, Create, Flywheel and Forge differ. Semantic equivalence of those differing artifacts is unestablished. [Final runtime comparison](evidence/civilization100/c14-worker/worker-8f765c40-runtime-comparison.json).

**Cumulative worker accounting: 24 declared and started qualifying worlds, 19 passes and 5 retained failures, zero unstarted slots, plus 3 separate nonqualifying diagnostics.** All 24 live UUIDs are distinct; 22 saved identities are independently retained and verified. The two original failed CI worlds lack saved identity NBT and remain bound by their live responses only. Four failures concern absent unload; one concerns the required post-release stopped snapshot. No failed trial is relabeled, and this cross-version accounting is not a statistical success estimate. [Cumulative ledger](evidence/civilization100/c14-worker/worker-cumulative-audit.json).

**Next gate on #323:** define and review custody-safe coexistence of the crop scheduler and enrolled workers, then verify production scheduler-to-actor information isolation and CF-21 observer I/O faults. Current crop admission still rejects registered workers, running/draining economies and overlapping districts. The ordinary-worker prerequisite is complete; CF-19/20 as a whole, C03, baseline #227, QA #348/#353/#354 and specialization #346 remain open. No stacked PR was merged.

Machine evidence: [final CI audit](evidence/civilization100/c14-worker/worker-8f765c40/independent-audit.json), [local summary](evidence/civilization100/c14-worker/worker-8f765c40-local-summary.json), [root local replay](evidence/civilization100/c14-worker/worker-8f765c40-root-replay.json), [source review](evidence/civilization100/c14-worker/worker-v3-source-review.json). The following sections retain the earlier cohorts, corrections, diagnostics and their original limits.

## Earlier cohorts and corrections

This continues the isolated actor-method fixture at `b9851817`. Every qualifying worker fixture uses seed 23001, one worker and four crop positions in one source chunk, with gravity and movement disabled. The real worker prerequisite uses the ordinary SableController LivingTick handler, normal enrollment/start/stop commands, a stationary worker, authored policy and food target zero. It does not arm the crop scheduler or weaken its custody admission.

## Original v1 cohorts at fd04bf20 and 5ddb9d00

Across three prospectively declared three-world cohorts, all **six loaded treatment/sham worlds passed native execution and independent replay**; all **three stale/unloaded worlds failed** because their source chunk remained loaded. Every slot started; none was silently replaced. This establishes normal worker sensing of commanded crop changes in the loaded fixture. It does not establish unloaded sensing, scheduler/worker integration, causal learning or emergence.

The native Java observer is identical at `fd04bf202ddce41cb1844762d0247e1143b0577f` and `5ddb9d0069a4e547b6425091cba5f561b9cb8eca`. The second source tightens replay: every ordinary LOCAL_OBSERVATION, WORK_DECISION, WORK_STARTED and WAIT_COMPLETED row must be covered by a contiguous before/after native frame pair; the initial book must be empty. Both earlier loaded artifacts also passed this stronger frame-coverage audit.

| Cohort | Slot | World UUID | Result |
| --- | --- | --- | --- |
| GitHub fd04bf20, run 46345394991 | loaded treatment | efbf049c-f3a2-4fdf-a9fd-64518562d849 | Pass |
| same | loaded sham | d89a3085-08f8-4dac-83aa-00c73bd4f1fb | Pass |
| same | stale/unloaded | 835356e5-3222-4e8b-b11b-8965f072fce0 | Failed: source stayed loaded |
| GitHub 5ddb9d00, run 46345598543 | loaded treatment | 0703124e-f2e9-4b16-8692-fce1682a2119 | Pass |
| same | loaded sham | 51020b92-8c25-4cdd-be5b-f52b6ddf23c6 | Pass |
| same | stale/unloaded | a8d00a97-09ca-4bc1-9936-a1f41be7f54b | Failed: source stayed loaded |
| Local 5ddb9d00 | loaded treatment | b5908c08-e440-470e-be10-0e8f7518cfad | Pass |
| same | loaded sham | a18d5e40-3e07-490f-9ba0-880ea9a396f9 | Pass |
| same | stale/unloaded | 8f33a720-bd9c-4e80-bd27-d251c08a178f | Failed: source stayed loaded |

The two failed CI UUIDs are bound by live native responses/transcripts, not by independently retained saved identity NBT: the original failure path did not export a stopped prefix or complete frame pages. The local failed world has a separately retained stopped prefix and saved identity diagnosis. All six passing worlds retain and verify saved identity/seed, exact native command bindings, frame pages, village records and saved crop blocks.

Each loaded treatment produced four native before/after pairs, six crop refreshes and two observed missing crops. Each sham produced four pairs, four crop refreshes and no missing crops. Every loaded world produced two ordinary authored WAIT decisions and settlements. Those are real policy outcomes but no productive work, adaptation or learned recovery claim. All nine measurement-script hashes per passing world matched its exact source.

## Native ordering and independent oracle

The opt-in observer listens at HIGHEST and LOWEST around the actual Forge LivingTickEvent for one bound worker. It never invokes tick, sense, exchange, menu, choose or learn. Snapshot reads use already-present full chunks, leaving unloaded block fields explicitly null. Explicit setup commands alone acquire/release the probe's own worker ticket.

Offline replay reconstructs sensor refreshes from source residency, distance, maturity, prior fact age and actual cadence. It binds native world/session/citizen IDs, observer identity, fact UUIDs, direct provenance, complete book transitions, record offsets, WAIT offers/scores/outcomes and settlement cost. Raw command responses bind stages and frame pages. Saved village records and Anvil crop/support states form separate stopped witnesses. Architecture tests are conservative lexical/AST regressions, not whole-program side-effect proofs.

## Original exact-source checks

- 61 local Linux tests pass: 26 existing actor checks and 35 worker replay/negative/boundary checks.
- Forge preflight passed once, without retry, in all six GitHub slots and the local cohort.
- The local exact-source Forge log SHA256 is `fa6b80119e00332c4ee6b7679c5bd4b3370be604eee1cc8154972d5935f3bcbd`.
- Exact `5ddb9d00` contract run [46345606062](https://github.com/dylandlr/hearthbound/actions/runs/46345606062) passed 20 scheduler groups, 11 scenario groups, reservation contracts and 79 Python/cross-language tests. Independent artifact inspection checked all five stage exit codes and all 46 recorded input hashes.
- No stacked draft PR was merged.

## Runtime comparability

Every world records 109 runtime JARs. Within each original GitHub cohort, 108/109 hashes match; only the generated mapped Forge JAR differs. All three local worlds share 109/109. Across the six exact-`5ddb9d00` CI/local worlds, only 104/109 match: mapped Ponder, Registrate, Create, Flywheel and Forge differ. Generated-artifact hash differences are not evidence of semantic equivalence or a proven cause of residency behavior. Preserve these per-world inventories when comparing environments.

The independent audit records all nine distinct live world IDs, seven retained saved identities, six passing results and three failures. The failed runs reported 144, 144 and 146 native frames respectively, but the original runner exported zero complete frame pages on failure. Their last live snapshots still showed all four crop positions loaded, while the original distant crop facts had expired. This supports distant stale-book expiry only; it cannot be promoted to unloaded-sensing success.

## Original archives

GitHub run links: [fd04bf20](https://github.com/dylandlr/hearthbound/actions/runs/46345394991), [5ddb9d00](https://github.com/dylandlr/hearthbound/actions/runs/46345598543). The artifact IDs below belong to those exact runs. ZIP hashes were independently checked after download.

| Source / slot | Artifact ID | Bytes | ZIP SHA256 |
| --- | ---: | ---: | --- |
| fd04bf20 treatment | 15343882732 | 311556 | ddb58deb0ac19ddaa29c3703e4aa50723040fdf1dfbd1edbe9105c50af5cdf02 |
| fd04bf20 sham | 15344201658 | 310182 | 3cc34d9a97b35cadf7049fb1f5548290664cee9f02b36211093a4cc8c57c977e |
| fd04bf20 stale/unloaded | 15343508990 | 821246 | 7a61dec10fb3b5b138cdb24b71d484224699a975076f51a853eae705c2004f9c |
| 5ddb9d00 treatment | 15343779528 | 311226 | beca581875f0b9bdea36e9c6fc51fb1ec9647125e1774db226bae0409eabe0b2 |
| 5ddb9d00 sham | 15344741484 | 310185 | de763f1c56cdf39017b1512654b1ed3e889c7fd4d0bf1d833543cd91042d693e |
| 5ddb9d00 stale/unloaded | 15344312449 | 819169 | a7cb07151badb936f880f555dc28bd30d5ef9dba0555b1a23dab6e6586b71f41 |
| 5ddb9d00 contracts | 15344930164 | 7490 | 430ee23fbc8c42cf4e1e2d6c818429370d90519b2e2e73a1caa97a656b47af25 |

Local preregistration SHA256: `a72ac549be2da2e3eb94aae80ebfc2f74f2b39347708316325da45fd16908215`.
The retained `c14-evidence/worker-5ddb9d00-local.zip` is 1, 100, 704 bytes, SHA256
`6037036441f2736e6a2d42a46731c2257f17d3d2c5a1665be607d79bfa330f40`.
All 90 copied files and ZIP members were byte-verified against Linux originals; raw worlds remain separately preserved. Local paths denote workspace evidence, not uploaded GitHub assets.

## Residency diagnostics

The failed local world's saved spawn was (0,-60, 0), far from source chunk (128, 0). Its saved vanilla forced list was empty and its only saved Forge ticket was the far worker chunk (144, 0). Native receipts confirm releasing the near fixture ticket and removing the declared vanilla tickets. These rule out those retained saved near tickets and near spawn placement as explanations; they do not identify the live transient residency cause.

A separate one-world diagnostic at unchanged `5ddb9d00` was preregistered with SHA256 `6cf6e15808c3388c9261a137466fb1c6e7673c71225faa45e9d716958958e851`.
World `047f18f1-10ca-47de-8176-d86399f38eed` reproduced the unload failure. Both requested `debug report` commands were rejected by the Minecraft 1.20.1 parser, so no native chunk report was obtained. Independent `forceload query` observed nine vanilla tickets at tick 112 and none at tick 712. The stopped world was not restarted or replaced. The diagnostic is excluded from qualifying cohorts.

The 27-file diagnostic archive `c14-evidence/worker-5ddb9d00-diagnostic.zip` is 821, 088 bytes, SHA256 `57637fb36512c56bcc3dbd2f8432e053cffa99839aa7bdee99e93c7a80e823e9`. Installed primary class disassembly retained with it establishes the supported `perf start` / `perf stop` report route to ServerLevel.saveDebugReport and ChunkMap.dumpChunks; this is not a report from that world.

A second separately preregistered diagnostic, plan SHA256 `7d332a96ca25d904c9f9bfb3d8061cd7297551914daf29ff495a00ec59cdcaf1`, ran world `1315cf8f-fb76-41cf-932d-9be7d3e7fb96` at unchanged `5ddb9d00`. The supported native `perf start` captured a report while the original runner again failed the unloaded interval. No horizon extension, restart or early perf stop occurred. Capture began 10.001 seconds after the far stage; its ZIP appeared 11.569 seconds later.

The report's crop row was FULL, level33, accessible-ready done, ticking/entity-ticking unloaded, with `Ticket[unknown 33 ([128, 0])] at 500 force ticks false`. Nearby chunks (127..130) had no direct ticket and levels34–35; the far worker chunk (144, 0) had the expected Forge entity-ticking ticket at 31. Both independent vanilla queries reported zero forced chunks. This identifies a transient UNKNOWN ticket retaining full source residency at capture time. The ticket's createdTick is a DistanceManager counter, not independently equated to game time.

The full diagnostic2 archive is 801, 119 bytes, SHA256 `67f46a7711acfaa10d798464cc53f01459fe1e62b1a87d9b9314b7578955135c`. Its native report ZIP SHA256 is `468d8c1b24c9d6e8c4d0223a9f2be159a70726446b4999da0f1df8c8ad6f22f0`. All 27 copied files/members were byte-verified. Both diagnostic worlds remain separate from the nine original qualifying slots.

Exact installed Minecraft/Forge disassembly and profiler data narrowed the likely caller: native villager freezing calls getBlockStateOnLegacy, which can use the entity's cached mainSupportingBlockPos after teleport. The first airborne teleport can retain the old support and set onGroundNoBlocks; a second identical vanilla teleport assigns the newly empty support. NBT `OnGround:0b` directly writes the flag without calling the support check and is not a proven reset. The retained primary source analysis is `worker-support-source-5ddb9d00.txt`, SHA256 `eaa23968fe52ced78bd0afd9b9ddd33aef39896ee87270acdf2e1b193c2c1cb6`. The original profiler attributes 404 getChunk calls over202 ticks to the villager freezing bucket. This source/profile mapping motivated a separate controlled diagnostic; by itself it does not prove the proposed intervention's outcome.

The third diagnostic preregistered a single intervention at unchanged `5ddb9d00`: exactly one additional same-position vanilla far teleport after a native pre-report, followed by a second report before the original deadline. Plan SHA256: `ccb7c38fd0f13a50a63760827498fc7ba83bf4c9acbbca4ba27e27647c9b1e45`; world `4fa40a58-2d18-4716-9fbd-d88d93a47d50`.

Before the intervention the crop chunk was FULL with UNKNOWN33. The extra teleport was acknowledged at far+12.99s. The post-report at far+24.17s had no crop chunk holder; the probe at tick 610 reported all four crop nodes unloaded with the same actor still far away. Immediate actor JSON and records were equal at ticks385/387; all four crop book entries stayed equal through610. Native freezing getChunk activity dropped from 404 calls/202 ticks with 192 misses to201 calls/201 ticks with no freezing cache-miss counter recorded. The source-derived stale-support mechanism is strongly supported by this intervention and profile; the private support field was not directly captured.

The unchanged underlying runner and replay passed 35 pairs, including 18 unloaded pairs,8 refreshes and 2 missing crops. **This is still a nonqualifying intervention diagnostic**, because an external command altered the originally declared v1 fixture. It does not replace a failed world. No horizon extension or restart occurred. No teleport beyond the single declared intervention was issued.

The diagnostic3 archive is 592393 bytes, SHA256 `c8b975e089701545870eae25c66c1f3d2caf3338fe119f7008226466f56d2505`. All 113 files were byte-verified. Its native pre/post report ZIP hashes are `a1fcfad2cfc4d2ca10eae276b27a07ee41ffc892a13dfdd2d4b3744a8b5e3b2e` and `61526593ff51ecf70ba9d528f40f37e27cbe9e366f56078dd981e6eddb8b19e1`.

## Failure-retention correction

At `d34f2697788a4bf6af92169530dac1118f0c75aa`, the runner attempts ordinary village stop, probe stop, raw status/snapshot and bounded frame export, save flush and clean shutdown after a trial failure. HELD/REFUSED/malformed responses stay in `failure/` and never become accepted evidence. Available saved world identity, village data, forced-ticket data, crop/far chunks and existing debug reports are retained with hashes/missing-file errors. Secondary disk, transport and standard server-teardown exceptions cannot replace an already-observed original trial failure.

Independent review found no blocking issue; all 73 crop tests pass, including 12 injected failure-path tests. The full test log SHA256 is `b80df70b81bdc735fd94622bb5900bd6e25d4ba103b39ac6383beda5c258cb65`. These mocks validate cleanup behavior, not native unloading. The normal experiment deadline, source observer and production/custody code remain unchanged.

Native retention validation ran a new three-slot cohort [46348312789](https://github.com/dylandlr/hearthbound/actions/runs/46348312789). Treatment `ca1ea005-f9ca-400b-84ca-6384c7d686fd` and sham `c63229d4-0aac-4072-947e-1cb7061c09f2` passed native execution and independent replay. Stale world `b59aea5b-b25c-40b7-8083-1fbf66d0aeac` retained the original unload failure, all 146 frame pages, saved identity matching its live UUID and a saved prefix; the retention error list was empty. Thus all 12 qualifying v1 worlds remain8 passes/4 failures, separate from the three diagnostic worlds.

The exact-`d34f2697` contract run [46348319722](https://github.com/dylandlr/hearthbound/actions/runs/46348319722) passed all five stages with 20 scheduler groups, 11 scenario groups and 79 Python/cross-language tests; all 46 input hashes were independently verified.

| d34f2697 artifact | ID | ZIP SHA256 |
| --- | ---: | --- |
| Treatment | 15344973781 | d0cdbe98e7240d3f885f38c9380b271e81925ac936b9614249e06d32072bbb8e |
| Sham | 15345163553 | f5101b435a7d8af6ca1aeb22cc286094ee3e9671f28f17ee0d1c5c05a58894ab |
| Stale failure | 15345352311 | 6594745f124a8e905cc8826d76b608c126f4d9ece27dfd554c7281281ef27369 |
| Contracts | 15344663311 | f03820593ae363dff31b56ce8b2760d1c9a111b54b2d825a12cc073798b4e13a |

## Version 2 qualifying results and retained teardown failure

Protocol v2 at `7b92f68c0e0afec6b3532d6a65f6e1ca482b0d2e` declares two consecutive identical far teleports. The native observer and production/custody code are unchanged. Receipt validation pins exact counts, success coordinates, ordering, native far ticket/actor/world, mutation and return. All 87 crop tests passed after independent review.

The [GitHub cohort 46349862671](https://github.com/dylandlr/hearthbound/actions/runs/46349862671) passed treatment `8a273fac-c5d0-4673-836a-b3319ea1e416` and sham `598d2180-f05e-48aa-af2c-2cde8ec164d3`. Stale world `cd7b90b9-e6ed-4055-81ad-0d436f0ba897` reached unloaded-expired at 702, return at 712 and a valid final snapshot at 744 with facts refreshed at 722. Its70 retained frames independently validate35 pairs, including 31 unloaded pairs and two complete expired/unloaded pairs at 682/702 (original fact tick 62). All saved identity, seed, journal/outcome and crop-prefix checks pass.

The mandatory stopped snapshot failed: transcript139 stopped the village,140 stopped the probe/released its ticket,141 requested the stopped snapshot and received `worker identity or server context changed`. The generic guard did not identify which predicate failed; the native log did not establish a death or duplicate-UUID event. Loss of entity availability after release is an inference from this sequence, not a direct observation of a private field. No stopped observation was synthesized; **this slot remains failed**.

| v2 artifact | ID | Bytes | ZIP SHA256 |
| --- | ---: | ---: | --- |
| GitHub treatment | 15345444232 | 311221 | 0042b5f868b948c75d40a47d84908c17a82a44671c6079dcc4bb5346f33fde13 |
| GitHub sham | 15345189563 | 310315 | 50c12b466a26d48e5760a55976efb8f68a9d5d05375e920056604a1028814bee |
| GitHub stale failure | 15345573601 | 826761 | fc4372ae8382310a81bc5de8dbac4155d8064486c97d0386cc718dc4b9c994dc |
| Contracts, run 46349868849 | 15346101251 | 7495 | 08265f70e63bcc15456340f23fc5bc922272726c28730771875c9bdffba4ea8a |

The separately preregistered local v2 cohort passed all three native runs and exact-source replay:

| Slot | World UUID | Native pairs | Unloaded pairs | Refreshes / missing |
| --- | --- | ---: | ---: | --- |
| Treatment | 7882361f-c875-4aa9-8d59-7a286e71ce9c | 4 | 0 | 6 / 2 |
| Sham | b579d114-02dc-4e5e-adb8-2e055efd4535 | 4 | 0 | 4 / 0 |
| Stale/unloaded | 39ce3d4e-170a-4510-bdda-cb3259be3373 | 35 | 31 | 8 / 2 |

The stale local world reached unloaded-expired at 695, returned at 711 and had a valid final snapshot at 738. Its stopped snapshot also passed; that does not erase the separate CI failure. All three local resources.json files were byte-identical (SHA256 `fec7f6055e27020983b38aa65e9ec3e141ff35b8a21512a98a3f8df3d07d1f9f`), including all 109 JAR hashes and compiled-class tree. The native observer remained identical. Within the v2 CI cohort108/109 JAR hashes match; the mapped Forge artifact differs.

Local preregistration SHA256 `b5a8f2ebcdcb98c95f4e26688a0f83fba8320f326140ce28062b58ef8d8fe978`; full Forge log SHA256 `bf6f4d72d2ea9c39e58b398a5830d70f274a052e4cd9308413d9eb9ab35c9375`. The local archive is 807907 bytes,169 byte-verified files, SHA256 `7febfc0036819c42f380e5a9bc24cd2b25b0655fec12eb21ad299927dd59289d`. A failed preliminary clone from an older local object store is preserved as a prebuild/preworld infrastructure event; direct exact-SHA fetch succeeded before preregistration and the sole preflight.

All v2 native preflights passed on their first build attempt. The exact-source contract artifact verifies all 46 inputs and the same five stages/20+11 Java groups/79 Python tests. The root independently replayed all three copied local artifacts as well as the agent's replay. Across v1 and v2, all 18 qualifying slots started:13 passes and 5 retained failures. Three diagnostics remain excluded.

## Version 3 correction and independent timing oracle

At `8f765c4033da35c38aa1d4afaa285dbfbf5cdf1a`, protocol v3 captures the disabled village and same live worker before releasing the probe's last chunk ticket. Raw receipt verification requires consecutive village stop, mandatory CAPTURING snapshot under ticket (128, 0), and STOPPED release with explicit null tickets and unchanged frame count. Standard identity/custody checks remain strict. Failure cleanup uses the same capture-before-release order and retains original errors.

Review also identified that the older verifier's total unloaded-pair count did not independently prove two complete pairs after fact expiry. V3 requires two before/after pairs while far, all four sources unloaded, and all four unchanged far crop facts more than 600 ticks old, no later than the unloaded-expired stage. Earlier unloaded pairs cannot substitute. The existing sensor refresh, native callback, journal, raw binding and saved-state checks remain. The retained v2 CI prefix passes this stronger predicate with exactly two pairs; its missing stopped snapshot still prevents full acceptance.

Independent review and all 107 crop tests passed, including 26 actor regressions and 81 worker tests. The final test log SHA256 is `3d99188385a563e813506be394d8bfe6c82cf1851783671fe7bab6d32050dbd9`. The Java observer, production controller and custody guards remain unchanged. Native results for this source are recorded separately from the previous versions.

## Reproduction and remaining scope

Use each artifact's exact source checkout, supply its expected source and slot independently, and retain the entire artifact directory:

```sh
python3 -m unittest discover -s scripts -p 'test_crop*.py' -v
python3 scripts/run_crop_worker_probe.py worker-loaded-treatment path/to/worker-evidence --source EXPECTED_FULL_SHA --replay
```

Earlier v1/v2 artifacts require their own exact source checkout; the v3 replay intentionally rejects older protocol and measurement hashes. Replay must reject failed/unstarted trials. A new native trial requires a fresh world and preregistered source/slot/seed; never replace a failed artifact or change its deadline after observing results.

The crop adapter still rejects any registered worker, running/draining economy, unresolved custody or overlapping district. Unscheduled worker sensing and the earlier isolated method fixture remain distinct prerequisites. CF-19/20 as a whole, CF-21 observer I/O faults, custody-safe production scheduler integration, C03 learning, baseline #227, QA #348/#353/#354 and specialization #346 remain open. Earlier physical harvest, method-fixture and failed serialization results remain in their respective reports.

Research relevance reuses the exact mappings in [the prospective boundary note](https://github.com/dylandlr/hearthbound/blob/5ddb9d0069a4e547b6425091cba5f561b9cb8eca/docs/C14_CROP_WORKER_BOUNDARY.md). No new paper/Drive reading is claimed. Failure retention, event ordering, native residency diagnosis and exact replay are routine engineering decisions validated by code inspection, negative tests and native evidence; they are not research results.
