"""Replay both historical #323 attempts from GitHub ZIPs, exact Git sources and the existing independent audit.

Usage: python replay_historical.py WORKSPACE > historical-cohorts.json
Under WORKSPACE, place the two source checkouts at history-7eacb65e and history-b2ce3f94.
Use cohort-RUN/attempt-1.json, jobs-attempt-1.json, artifacts.json (GitHub REST responses)
and original treatment-physical-*.zip files for each run. Both attempts remain separate.
"""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from replay_attempt import previous_replay
RUNS = {
    "46211320201": "7eacb65e0d2bd48588d27e4ef2c27e58762a307b",
    "46211559869": "b2ce3f944264166e8f49c3256dd51798286d68d9",
}


def original_receiver_challenge(audit, read, scenario, slot, world, context):
    from crop_treatment_evidence import verify
    raw = read("receiver/00.json")
    audit.need(verify(raw, 0, "genesis", slot, scenario, world, context) == audit.h(raw), "original witness")
    row = audit.load(raw)
    chest = row["guard"]["blockEntities"][0]
    audit.need(type(chest["x"]) is int and chest["x"] == 5, "original chest")
    chest["x"] = 5.0
    altered = json.dumps(row, separators=(",", ":")).encode()
    try:
        verify(altered, 0, "genesis", slot, scenario, world, context)
    except ValueError:
        disposition = "rejected"
    else:
        disposition = "accepted"
    return dict(slot=slot, sequence=0, native_sha256=audit.h(raw),
                mutation="chest coordinate x changed from integer 5 to float 5.0",
                altered_sha256=audit.h(altered), exact_source_receiver=disposition)


def first_witness_failure(audit, z, read, rc, world, context, sc, slot, tmp):
    held = "failure-state/"
    need = audit.need
    need(not any("/receiver/" in n for n in z.namelist()), "external evidence unexpectedly present")
    need(not any(c.startswith("hb-tick ack") for c, _ in rc), "unexpected acknowledgement")
    need(("hb-tick status", "CFT WITNESS_HELD 1 0 1199") in rc, "native hold")
    stage = read(held + "physical-witness")
    header = f"HB-PHYSICAL-1\n{world}\n{sc.journal_run_id}\n{context}\n".encode().ljust(4096, b"\0")
    raw = stage[4096:8192].rstrip(b"\0")
    need(stage == header + raw.ljust(4096, b"\0") + bytes(13 * 4096), "staged frame count or header")
    row = audit.load(raw)
    need((row["slot"], row["world"], row["run"], row["context"], row["tick"], row["phase"],
          row["sequence"], row["previous"], row["order"], row["dimension"]) ==
         (slot, world, sc.journal_run_id, context, 1199, "before", 0, "genesis", "highest",
          "minecraft:overworld"), "failed-frame binding")
    states = audit.plots(row)
    guard = row["guard"]
    light = guard["light"]
    need(len(light) == 8 and all(type(v) is int and 0 <= v <= 15 for v in light), "lights")
    ages = [states[p][1] for p in sorted(audit.PLOTS)]
    need(all(plant == ("minecraft:air" if age == -1 else "minecraft:wheat") and age in (7, -1)
             for plant, age in states.values()), "unexpected staged crop states")
    # Verify the actual block palette against the physical observations, including failed plots.
    blocks = base64.b64decode(guard["blocks"], validate=True)
    expected = {**audit.BASE, **{p: "minecraft:air" if age == -1 else "minecraft:wheat[age=7]"
                               for p, (_, age) in states.items()}}
    observed = [guard["palette"][b] for b in blocks]
    need(observed == [expected[p] for p in audit.CELLS], "staged guard and plots disagree")
    need(guard["blockEntities"] == [{"x": 5, "y": 64, "z": 3, "type": "minecraft:chest",
          "stock": ["0,minecraft:stone,3"], "extra": False}] and guard["entities"] == row["items"] == []
         and row["chest"] == ["0,minecraft:stone,3"] and guard["template"] == audit.TEMPLATE, "custody")
    if all(age == 7 for age in ages):
        need(light == [0] * 8 and guard["rejection"] == "GUARD_LIGHT 0 64 0", "failed light witness")
        reason = guard["rejection"]
    else:
        need(min(light) >= 9 and not guard["rejection"], "competing failure reason")
        reason = "UNEXPECTED_CROP_STATE"
    need(("hb-tick rejection", "CFT " + reason) in rc, "failure chronology")
    for name in ("cf07-journal", "cf07-reservations", "cf07-context", "hearthbound_cf07_v1.dat"):
        need(read(held + name) == read("ready/" + name), "enrollment changed during failed first capture")
    audit.check_claim(read(held+"cf07-reservations"), read("ready/cf07-reservations"), world, context, sc, "FIXTURE", [])
    journal = tmp / "held.journal"
    journal.write_bytes(read(held+"cf07-journal"))
    with sc.open_scheduler(journal, world) as owner:
        need(not owner.receipts and owner.pending is None, "scheduler advanced")
    return dict(status="held_before_start", world=world, slot=slot, seed=sc.seed, mode=sc.mode, tick=1199,
                phase="before", staged_frames=1, native_sha256=audit.h(raw), external_frames=0, receipts=0,
                pending=False, reservation="FIXTURE", rejection=reason, plot_ages=ages, plot_light=light)


def replay_attempt(workspace, run, root):
    source = RUNS[run]
    checkout = workspace / ("history-" + source[:8])
    data = workspace / ("cohort-" + run)
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if rev != source:
        raise ValueError("incorrect historical checkout")
    sys.path.insert(0, str(checkout / "scripts"))
    audit = previous_replay(root)
    need = audit.need
    metadata = audit.load((data/"attempt-1.json").read_bytes())
    need(str(metadata["id"]) == run and metadata["run_attempt"] == 1 and metadata["head_sha"] == source and
         metadata["path"] == ".github/workflows/crop-treatment.yml", "attempt identity")
    jobs = audit.load((data/"jobs-attempt-1.json").read_bytes())["jobs"]
    artifacts = audit.load((data/"artifacts.json").read_bytes())["artifacts"]
    need(len(jobs) == len(artifacts) == len(audit.SLOTS), "incomplete cohort")
    slots = []
    for slot in sorted(audit.SLOTS):
        job, = (j for j in jobs if j["name"] == "observe ("+slot+")")
        meta, = (a for a in artifacts if a["name"] == "treatment-"+slot)
        need(job["run_attempt"] == 1 and str(job["run_id"]) == run and job["head_sha"] == source and
             str(meta["workflow_run"]["id"]) == run and meta["workflow_run"]["head_sha"] == source, "job provenance")
        path = data/(meta["name"]+".zip")
        digest = audit.h(path.read_bytes())
        need(path.stat().st_size == meta["size_in_bytes"] and meta["digest"] == "sha256:"+digest, "ZIP mismatch")
        with ZipFile(path) as z, TemporaryDirectory() as temp:
            need(z.testzip() is None and len(set(z.namelist())) == len(z.namelist()), "corrupt archive")
            need(z.read("tick-plan/slot.txt").decode().split() == [source, run, "1", slot], "slot plan")
            pre = audit.load(z.read("tick-build/preflight.json"))
            need(pre["source_commit"] == pre["expected_source_commit"] == source and pre["status"] == "PASS" and
                 pre["log_sha256"] == audit.h(z.read("tick-build.log")) and pre["build_attempts"] == 1 and
                 not pre["automatic_retries"] and pre["log_finalized"], "source or preflight")
            need(all(audit.h((checkout/k).read_bytes()) == v for k,v in pre["build_input_sha256"].items()),
                 "build inputs")
            env = audit.load(z.read("tick-build/build-environment.json"))
            need(env == pre["resolved_build_environment"] and env["configured_java_toolchain_language_version"] == 17
                 and env["java_runtime_version"].startswith("17."), "native build environment")
            def read(name):
                return z.read("treatment-evidence/" + name)
            tmp = Path(temp)
            world, context, scenario = audit.bind(read, source, slot, tmp, checkout)
            result = audit.load(read("result.json"))
            need([result[k] for k in ("slot","source","run_id","attempt","world")] ==
                 [slot, source, run, "1", world], "result provenance")
            rc = audit.calls(z.read("treatment-rcon.log"))
            if job["conclusion"] == "failure":
                need(result["status"] == "failed", "contradictory job and runner")
                outcome = first_witness_failure(audit, z, read, rc, world, context, scenario, slot, tmp)
            else:
                need(job["conclusion"] == "success" and result["status"] == "passed", "contradictory job and runner")
                names = [n.removeprefix("treatment-evidence/") for n in z.namelist() if n.startswith("treatment-evidence/")]
                outcome = audit.physics({"slot":slot}, read, names, rc, world, context, scenario, tmp)
                if slot == "physical-23001-treatment":
                    challenge = original_receiver_challenge(audit, read, scenario, slot, world, context)
            outcome.update(job_id=job["id"], job_conclusion=job["conclusion"], artifact_id=meta["id"],
                           sha256=digest, size_bytes=path.stat().st_size)
            slots.append(outcome)
    need(len({r["world"] for r in slots}) == len(slots), "duplicate worlds")
    need(challenge["exact_source_receiver"] == ("accepted" if run == "46211320201" else "rejected"),
         "historical receiver challenge disagreement")
    good = [r for r in slots if r["status"] == "verified"]
    need(len({r["cohort"] for r in good}) == 1, "mixed cohort identities")
    return dict(source=source, run_id=run, attempt=1, workflow_conclusion=metadata["conclusion"],
                declared=len(slots), distinct_worlds=len(slots), outcome_verified=len(good),
                held_before_start=len(slots)-len(good), receiver_challenge=challenge, slots=slots)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--run", choices=RUNS)
    args = parser.parse_args()
    if args.run:
        with TemporaryDirectory() as tmp:
            result = replay_attempt(args.workspace.resolve(), args.run, Path(tmp))
    else:
        attempts = [json.loads(subprocess.check_output([sys.executable, __file__, str(args.workspace), "--run", run]))
                    for run in RUNS]
        all_worlds = [slot["world"] for attempt in attempts for slot in attempt["slots"]]
        if len(set(all_worlds)) != len(all_worlds):
            raise ValueError("world reused across historical sources")
        result = dict(schema="historical-crop-attempts-v1", attempts=attempts)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
