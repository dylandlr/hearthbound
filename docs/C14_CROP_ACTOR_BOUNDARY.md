# C14-02 / #323: isolated crop observation and privacy boundary

This continuation follows the measured six-world harvest at `9fa541dd` on draft
PR #355. CF-19/20 are the active gates. This fixture exercises existing native
sensor, contact-message and policy-menu methods. It does **not** enroll production
workers, run their LivingTick cadence, train a policy, or close C03/CF-19/CF-20.

## Prospective native cohort

Three fresh worlds at seed 23001 retain the existing physical treatment, sham and
no-event slots, under a new `crop-actor-method-boundary-v1` cohort registration.
Every planned slot, source revision, failure, run attempt and world UUID is retained.
The existing bounded crop adapter and full 640-block witnesses execute unchanged.
The treatment is expected to remove four of eight crops; the public district
observes four of those eight positions, including two selected for destruction.

Three real native villagers remain outside the guard. Their economy data is
ephemeral and their production enrollment flag is false. The probe cannot acquire
work leases, modify cargo, execute an offer, or learn an outcome. Only the existing
contact-exchange method temporarily requires an enrolled flag; it is restored in
the same server-thread callback. Production custody rejection is unchanged.

After arming by tick 1000, explicitly sense during ticks 1080–1089. Move one observer
from x=9.5 to x=40.5, retaining its direct facts. At the actual START, independently
record all native physical observations. Before another explicit sense, require
the exact private books, records, messages, memory, cargo and learner outcomes to
remain unchanged. An in-range sense should then report two missing public crops
in treatment and none in either control. The distant observer must retain its old
facts. The nearby recipient at x=19.5 learns only through the existing contact
exchange, retaining source fact IDs, sender, packet and hop provenance. After 600
ticks the historical facts remain stored but `known()` must reject them, and no
harvest offer may use expired information.

At fixed native tick, actor identity, geometry and learned state, load eight valid
**undispatched** private probe scenarios. Their seed, mode, onset, duration,
severity, selected targets, rule/trial and manifest/run identifiers differ. Require
identical raw actor-surface bytes after each selection and restoration. Retain
Base64 of the exact hashed bytes without UUID normalization. This comparison
does not replace or perturb the registered physical event. It therefore proves
only this isolated probe boundary, not complete scheduler/learner noninterference.

The source architecture regression follows repository class references from the
village actor roots and challenges forbidden private-plan dependencies. This is a
lexical regression, with documented timing-hook/property exceptions, not a Java
dataflow proof. The separate replay verifier checks raw native frames, stopped
Anvil blocks, context/resource/registry bindings, actor pose, facts, freshness,
offers/features, packet provenance, exact private surfaces and all planned arms.
Synthetic verifier tests are negative-oracle tests, never native trial results.

## Execution and interpretation

Run the tests under Linux, matching the existing journal's POSIX file-locking
contract:

```sh
python3 -m unittest discover -s scripts -p 'test_crop_actor*.py' -v
python3 scripts/run_crop_actor_probe.py --help
```

The `Native crop actor method boundary` workflow compiles Java 17 Forge sources,
runs all three fresh worlds, replays each archive against the externally supplied
source SHA, and uploads artifacts even on failure. The prospective fixture alone
does not certify a pass; validation results are recorded separately in the tracking
handoff after the workflow and its evidence are inspected.

Remaining gates include ordinary enrolled-worker LivingTick ordering, an unloaded
actor-sensor case, full production information-flow integration, CF-21 observer I/O
faults, C03 learning, baseline #227, QA #348/#353/#354 and specialization #346.
The stacked draft PRs remain unmerged.

## Reference relevance

The earlier reviewed C14 crop design maps Project Sid v1 §§2.3/3.2 to intended vs
observed effects, Chan et al. v6 §3.1/§3.3 to private diagnostics/access boundaries,
and MultiAgentBench §§3.2–3.3 to separate activity and outcome evidence. This
continuation applies those existing mappings; it claims no new primary-paper or
Drive reading. Exact JSON, scope/ownership, raw-byte comparisons, bounded responses
and replay challenges are engineering choices validated by code and tests.
Neither an authored fixture nor successful sensing is learned adaptation.
