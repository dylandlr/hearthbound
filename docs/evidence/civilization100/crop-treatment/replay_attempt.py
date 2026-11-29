"""Reproduce the corrected-source CF-13 cohort from the original attempt-1 archives.

Usage: python replay_attempt.py IMPLEMENTATION_CHECKOUT ARCHIVE_DIRECTORY OUTPUT.json
ARCHIVE_DIRECTORY contains the original treatment-*.zip files and the three API
snapshots attempt-1.json, jobs-attempt-1.json and artifacts.json. Exit zero means
the archived dispositions were reproduced. --require-all-worlds also requires
a physical result for every slot (the original cohort fails that requirement).
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

SOURCE = "3f25f9b16905df5b1da9c03c59ee83517092a515"
RUN = 46212209453
ATTEMPT = 1
INVENTORY_SHA = "9f7ecc851eb10c5b6974faa49f2c79e3b689a6da4d7f60e666ffcc1999c5632c"
REPLAY_MEMBERS = {
    "replay.py": "b24ed287ed154ed675733bf81205550c2bd64d80a734838870ca0f8163bb0243",
    "preregister.json": "5da6626692af3edddb64f19285a335e5a579181e085cbd9a71d037ce72387ae0",
}
SNAPSHOTS = {
    "attempt-1.json": "20556a83d6d92a9dd71488abe3836f16b6cb47c492db7cb6e88e888389e345dd",
    "jobs-attempt-1.json": "8ba22073089596a6cebf55f8acae41803632e5eb8eaddb70fd08f81d5e155e63",
    "artifacts.json": "fe6e6caf91f3c701ba2b8dae2e14431bb497d6da2e0c6050494e504d2ab44ff9",
}
COMPILE = "Compile exact Forge sources"
OBSERVE = "Observe physical effects and quarantine partial trials"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def previous_replay(temp):
    archive = Path(__file__).with_name("post-ack-supplemental.zip")
    with ZipFile(archive) as package:
        for name, expected in REPLAY_MEMBERS.items():
            data = package.read(name)
            require(sha256(data).hexdigest() == expected, name + " changed")
            (temp / name).write_bytes(data)
    return SimpleNamespace(**runpy.run_path(str(temp / "replay.py")))


def metadata(directory, core):
    for name, expected in SNAPSHOTS.items():
        require(sha256((directory / name).read_bytes()).hexdigest() == expected,
                "use the original attempt metadata for " + name)
    run = core.load((directory / "attempt-1.json").read_bytes())
    require((run["id"], run["head_sha"], run["run_attempt"], run["conclusion"],
             run["path"], run["repository"]["full_name"]) ==
            (RUN, SOURCE, ATTEMPT, "failure", ".github/workflows/crop-treatment.yml",
             "dylandlr/hearthbound"), "wrong workflow")
    artifacts = core.load((directory / "artifacts.json").read_bytes())["artifacts"]
    inventory = sorted([a["name"], a["id"], a["size_in_bytes"], a["digest"]] for a in artifacts)
    encoded = json.dumps(inventory, separators=(",", ":")).encode()
    require(sha256(encoded).hexdigest() == INVENTORY_SHA, "changed GitHub archive inventory")
    jobs = core.load((directory / "jobs-attempt-1.json").read_bytes())["jobs"]
    by_name = {j["name"]: j for j in jobs}
    require(len(jobs) == len(core.SLOTS) and set(by_name) == {
        f"observe ({slot})" for slot in core.SLOTS}, "missing or duplicate job")
    for job in jobs:
        require((job["run_id"], job["head_sha"], job["run_attempt"], job["status"]) ==
                (RUN, SOURCE, ATTEMPT, "completed"), "wrong job identity")
    for artifact in artifacts:
        workflow = artifact["workflow_run"]
        require((workflow["id"], workflow["head_sha"]) == (RUN, SOURCE), "wrong artifact source")
    return artifacts, by_name


def timeout(slot, archive, steps, checkout, core):
    expected_names = {
        "tick-plan/slot.txt", "tick-build/preflight.json", "tick-build/build-environment.json",
        "tick-build/gradle-version.log", "tick-build/java-version.log", "tick-build.log",
    }
    require(len(archive.namelist()) == len(expected_names) and
            set(archive.namelist()) == expected_names, "unexpected evidence in pre-world slot")
    require(archive.read("tick-plan/slot.txt").decode().split() ==
            [SOURCE, str(RUN), str(ATTEMPT), slot], "wrong predeclared slot")
    preflight = core.load(archive.read("tick-build/preflight.json"))
    require((preflight["source_commit"], preflight["expected_source_commit"],
             preflight["status"], preflight["exit_code"], preflight["build_attempts"],
             preflight["automatic_retries"]) == (SOURCE, SOURCE, "TIMED_OUT", 124, 1, 0),
            "unexpected build failure")
    require(steps[COMPILE] == "failure" and steps[OBSERVE] == "skipped" and
            preflight["limits"]["minecraft_world_started"] is False, "world status unconfirmed")
    require(preflight["log_finalized"] is False and preflight["log_sha256"] is None and
            any("timed out after 1200 seconds" in e for e in preflight["errors"]),
            "timeout provenance")
    for path, digest in preflight["build_input_sha256"].items():
        require(sha256((checkout / path).read_bytes()).hexdigest() == digest, "build input " + path)
    log = archive.read("tick-build.log")
    return dict(status="failed_before_world", world=None, compile_status="TIMED_OUT",
                timeout_seconds=1200, exit_code=124, observation_step=steps[OBSERVE],
                build_log_finalized=False, archived_log_sha256=sha256(log).hexdigest(),
                http_429_lines=sum(b"429 Too Many Requests" in line for line in log.splitlines()))


def physical_detail(archive, row, core, temp):
    from crop_treatment_evidence import verify
    from event_scenarios import Scenario

    def read(name):
        return archive.read("treatment-evidence/" + name)

    result = core.load(read("result.json"))
    fields = {"captured": "raw_native_frames", "scheduler_receipts": "settlements",
              "cold_ages": "cold_ages", "mode": "mode", "seed": "seed", "world": "world"}
    for field, key in fields.items():
        require(result[field] == row[key], "runner/core disagreement on " + field)
    require(result["harvest_performed"] is False, "unexpected harvest")
    scenario = Scenario.from_manifest(read("manifests/" + row["slot"]))
    context = read("binding").decode().splitlines()[-1]
    pristine = temp / "before-arm.journal"
    pristine.write_bytes(read("ready/cf07-journal"))
    with scenario.open_scheduler(pristine, row["world"]) as scheduler:
        require((scheduler.cursor, scheduler.next_index, scheduler.pending) == (-1, 0, None)
                and not scheduler.receipts, "READY already has transition history")
    previous = "genesis"
    for index in range(row["raw_native_frames"]):
        raw = read(f"receiver/{index:02}.json")
        previous = verify(raw, index, previous, row["slot"], scenario, row["world"], context)

    responses = core.calls(archive.read("treatment-rcon.log"))
    arm, rearm = [reply for command, reply in responses if command == "hb-tick arm"]
    match = re.fullmatch(r"CFT RUNNING (\d+)", arm)
    require(match and int(match[1]) <= 1000, "armed after setup deadline")
    terminal = [reply for command, reply in responses if command == "hb-tick status"][-1]
    n = row["raw_native_frames"]
    held = row["reservation"] == "ACTIVE"
    interrupted = row["slot"] == "physical-23001-crash-1"
    if interrupted:
        expected_terminal = "CFT AWAITING_FAILURE 4 3 1200"
    else:
        disposition = "QUARANTINED" if held else "COMPLETE"
        expected_terminal = f"CFT {disposition} {n} {n} {row['final_boundary']}"
    require(terminal == expected_terminal, "terminal status")
    require(result["quarantined"] is held and result["killed_before_ack"] is interrupted,
            "quarantine or interruption classification")
    # The shared core already checked each native row, ACK hash, saved scene and both journals.
    # Expose the observed receipt outcomes and terminal edits for review.
    receipts = []
    for entry in read("cold-state/journal").decode().splitlines():
        fields = entry.split("\t")
        if fields[2] == "ACK":
            receipts.append(dict(transition=("START", "END")[int(fields[3])], outcome=fields[4],
                                 effect_tick=None if fields[5] == "-" else int(fields[5]),
                                 witness_sha256=fields[6]))
    final = core.plots(core.load(read(f"receiver/{n - 1:02}.json")))
    return dict(arm_tick=int(match[1]), terminal=terminal, cold_arm_reply=rearm, receipts=receipts,
                absent_positions=[list(p) for p in sorted(final) if final[p][1] == -1],
                immature_positions=[list(p) for p in sorted(final) if final[p][1] == 6])


def replay_slot(slot, artifact, job, original, args, inventory, core):
    path = original / (artifact["name"] + ".zip")
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    require(len(data) == artifact["size_in_bytes"] and artifact["digest"] == "sha256:" + digest,
            "corrupt " + path.name)
    steps = {s["name"]: s["conclusion"] for s in job["steps"]}
    require(steps["Record prospective slot before setup"] == steps["Run actions/upload-artifact@v4"]
            == "success", "slot plan or archive upload failed")
    base = dict(slot=slot, artifact=artifact["id"], archive_bytes=len(data), sha256=digest,
                job=job["id"], job_conclusion=job["conclusion"])
    with ZipFile(path) as archive:
        if job["conclusion"] == "failure":
            return base | timeout(slot, archive, steps, args.checkout, core)
        require(job["conclusion"] == steps[COMPILE] == steps[OBSERVE] == "success",
                "physical observation did not run")
        # The earlier core expects ZIPs named by slot alone.
        shutil.copyfile(path, args.archives / (slot + ".zip"))
        row = core.audit(args, slot, inventory)
        require(row["status"] == "verified", "physical verification failed")
        return base | row | physical_detail(archive, row, core, args.archives)


def compare_resources(directory, slots):
    """Compare retained manifests from the six nominal worlds, keeping raw file digests."""
    mapped = "forge-1.20.1-47.4.10_mapped_official_1.20.1.jar"
    nominal = [r for r in slots if r["slot"].endswith(("-treatment", "-sham", "-noevent"))]
    if len(nominal) != 6:
        return {"status": "incomplete", "verified_nominal_worlds": len(nominal)}
    manifests = {}
    for row in nominal:
        slot = row["slot"]
        with ZipFile(directory / ("treatment-" + slot + ".zip")) as archive:
            manifests[slot] = json.loads(archive.read("treatment-evidence/resources.json"))
    reference_slot = next(iter(manifests))
    baseline = manifests[reference_slot]
    jars = dict(baseline["build"]["jars"])
    differing = set()
    mapped_hashes = {}
    properties_by_seed = {}
    for slot, manifest in manifests.items():
        seed = slot.split("-")[1]
        build = manifest["build"]
        for name in ("fixture", "measurement", "loot"):
            require(manifest[name] == baseline[name], "mismatched " + name)
        for name in ("enabled_packs", "rules", "selected_mods", "source", "trees"):
            require(build[name] == baseline["build"][name], "mismatched build " + name)
        properties = build["properties"]
        require(properties == properties_by_seed.setdefault(seed, properties), "same-seed properties")
        require(properties.replace("level-seed=" + seed + "\n", "") ==
                baseline["build"]["properties"].replace(
                    "level-seed=" + reference_slot.split("-")[1] + "\n", ""),
                "properties differ beyond seed")
        files = dict(build["jars"])
        require(len(files) == len(build["jars"]) and files.keys() == jars.keys(), "JAR inventory")
        differing.update(name for name in jars if jars[name] != files[name])
        mapped_hashes[slot] = files[mapped]
    require(differing == {mapped} and len(set(mapped_hashes.values())) == len(nominal),
            "unexpected nominal JAR comparison")
    return dict(status="verified", verified_nominal_worlds=6, jars_per_world=len(jars),
                identical_jar_digests=len(jars) - len(differing), differing_jar=mapped,
                differing_jar_sha256_by_slot=mapped_hashes, raw_builds_byte_identical=False,
                server_properties_sha256_per_seed={seed: sha256(value.encode()).hexdigest()
                                                  for seed, value in properties_by_seed.items()},
                matched_inputs=["fixture", "measurement", "loot", "compiled classes and resources",
                                "selected mods", "enabled packs", "configuration", "rules",
                                "server properties within each seed"],
                limit="Mapped Forge JAR digests differ across all six worlds. "
                      "The archived manifests do not establish the cause or runtime equivalence.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--require-all-worlds", action="store_true")
    inputs = parser.parse_args()
    checkout = inputs.checkout.resolve()
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
            == SOURCE, "checkout must be at " + SOURCE)
    require(subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "scripts",
                            "tests/fixtures/crop_context"], cwd=checkout).returncode == 0,
            "replay scripts or fixtures differ from the source commit")
    sys.path.insert(0, str(checkout / "scripts"))
    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        core = previous_replay(temp)
        inventory, jobs = metadata(inputs.archives, core)
        artifacts = {a["name"]: a for a in inventory}
        args = SimpleNamespace(checkout=checkout, archives=temp, source=SOURCE,
                               run=str(RUN), attempt=str(ATTEMPT))
        rows = []
        for slot in core.SLOTS:
            artifact = artifacts["treatment-" + slot]
            try:
                rows.append(replay_slot(slot, artifact, jobs[f"observe ({slot})"], inputs.archives,
                                        args, inventory, core))
            except Exception as exc:
                rows.append(dict(slot=slot, status="unverified", error=str(exc)))
    physical = [r for r in rows if r["status"] == "verified"]
    failed = [r["slot"] for r in rows if r["status"] == "failed_before_world"]
    distinct = len({r["world"] for r in physical})
    errors = [r["slot"] for r in rows if r["status"] == "unverified"]
    accounted = (not errors and distinct == len(physical) and
                 len({r["cohort"] for r in physical}) == 1)
    report = dict(source=SOURCE, run=RUN, attempt=ATTEMPT, reported_ci_conclusion="failure",
                  planned=len(rows), verified_physical_worlds=len(physical), distinct_worlds=distinct,
                  native_witness_records=sum(r["raw_native_frames"] for r in physical),
                  failed_before_world=failed, unverified_slots=errors, dispositions_verified=accounted,
                  all_physical_slots_verified=accounted and len(physical) == len(rows),
                  guard_bounds_inclusive=[[-3, 61, -3], [6, 68, 4]], template_sha256=core.TEMPLATE,
                  harvest_trials=0, nominal_resource_comparison=compare_resources(inputs.archives, physical),
                  slots=rows)
    inputs.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{len(physical)}/{len(rows)} physical worlds verified, {len(failed)} failures before "
          f"world startup, {len(errors)} unverifiable slots.")
    return 0 if accounted and (not inputs.require_all_worlds or not failed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
