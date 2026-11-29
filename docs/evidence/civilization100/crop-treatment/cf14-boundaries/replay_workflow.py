"""Replay the first attempt of the native CF-14 workflow from original artifact ZIPs.

python replay_workflow.py SOURCE_CHECKOUT ARCHIVES OUTPUT.json [--boundaries-only]
ARCHIVES may be this directory for the two retained crash archives. Full replay
requires all 13 original treatment-*.zip files named in attempt-1-metadata.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from replay_attempt import COMPILE, OBSERVE, previous_replay, replay_slot, require

RUN = 46229340106
SOURCE = "f108b69f55a1ee144b1bb9b1b5eab84145f96ac2"
BOUNDARIES = ("physical-23001-crash-before-write", "physical-23001-crash-before-after")
REPLAY = "Replay interrupted START from the retained evidence"
SNAPSHOTS = {
    "attempt-1.json": "821a51e746bb537c084e716ca786b6214c5c426e4cc9f19f8ef65545d067b2b3",
    "jobs-attempt-1.json": "6ab6e7bae01471b004f5e0c2a458b75f5ac9f76817d6257962c3dc5fdc87a142",
    "artifacts.json": "d56b8d5ce3840c9b8cf3356b42527ead3e3cbbea1ae31ce67d1b4b5e5f3f4f5b",
}


def metadata(archives, all_slots, core):
    root = archives if (archives / "attempt-1.json").is_file() else HERE / "attempt-1-metadata"
    for name, expected in SNAPSHOTS.items():
        require(sha256((root / name).read_bytes()).hexdigest() == expected,
                "expected original attempt-1 API snapshot " + name)
    run = core.load((root / "attempt-1.json").read_bytes())
    require((run["id"], run["head_sha"], run["run_attempt"], run["path"], run["repository"]["full_name"]) ==
            (RUN, SOURCE, 1, ".github/workflows/crop-treatment.yml", "dylandlr/hearthbound"),
            "wrong run, source, attempt, workflow or repository")
    entries = core.load((root / "jobs-attempt-1.json").read_bytes())["jobs"]
    jobs = {j["name"]: j for j in entries}
    require(len(entries) == len(jobs) == len(all_slots) and
            set(jobs) == {f"observe ({slot})" for slot in all_slots}, "job set differs from the matrix")
    for job in entries:
        require((job["run_id"], job["run_attempt"], job["head_sha"]) == (RUN, 1, SOURCE),
                "job identity mismatch")
    items = core.load((root / "artifacts.json").read_bytes())["artifacts"]
    inventory = {a["name"]: a for a in items}
    require(len(inventory) == len(items) == len({a["id"] for a in items}), "duplicate artifact")
    for a in items:
        require(a["name"] in {"treatment-" + slot for slot in all_slots} and
                (a["workflow_run"]["id"], a["workflow_run"]["head_sha"]) == (RUN, SOURCE),
                "foreign artifact")
    return run, jobs, inventory


def check_build(archive, checkout, core, slot):
    names = archive.namelist()
    require(len(names) == len(set(names)), "duplicate ZIP entries")
    require(archive.read("tick-plan/slot.txt").decode().split() == [SOURCE, str(RUN), "1", slot],
            "plan differs from job")
    preflight = core.load(archive.read("tick-build/preflight.json"))
    require(preflight["expected_source_commit"] == preflight["source_commit"] == SOURCE,
            "build head SHA")
    for name, expected in preflight["build_input_sha256"].items():
        path = PurePosixPath(name)
        require(not path.is_absolute() and ".." not in path.parts, "build input path")
        require(sha256((checkout / name).read_bytes()).hexdigest() == expected, "build input " + name)
    require(preflight["build_attempts"] == 1 and preflight["automatic_retries"] == 0, "build retries")
    raw_log = archive.read("tick-build.log")
    if preflight["log_finalized"]:
        require(preflight["log_sha256"] == sha256(raw_log).hexdigest(), "build log digest")
    if preflight["status"] == "PASS":
        require(preflight["log_finalized"] and preflight["exit_code"] == 0 and
                core.load(archive.read("tick-build/build-environment.json")) ==
                preflight["resolved_build_environment"], "build provenance")
    return preflight


def check_boundary(slot, archive, core, temp):
    from replay_crop_crash_boundary import replay

    # The exact-source replayer needs paths for read-only SQLite and NBT reads.
    for member in archive.namelist():
        path = PurePosixPath(member)
        require(not path.is_absolute() and ".." not in path.parts, "archive entry path")
        if member.startswith("treatment-evidence/") or member == "treatment-rcon.log":
            archive.extract(member, temp)
    directory = temp / "treatment-evidence"
    transcript = temp / "treatment-rcon.log"
    findings = replay(directory, slot, SOURCE, transcript)
    result = core.load((directory / "result.json").read_bytes())
    require((result["status"], result["source"], result["slot"], result["run_id"], result["attempt"]) ==
            ("passed", SOURCE, slot, str(RUN), "1"), "native result identity")
    require((result["live_mature"], result["world"], result["boundary"]) ==
            (findings["live_mature"], findings["world"], findings["boundary"]),
            "diagnostic differs from native result")
    require(result["captured"] == result["external_copies_after_kill"] == 3 and
            result["acknowledged"] == result["scheduler_receipts"] == 0 and
            result["cold_ages"] == [7] * 8 and result["pending_start"] is True and
            result["claim"] == "ACTIVE" and result["harvest_performed"] is False,
            "reported capture, recovery, or physical counts")

    def read(name):
        return (directory / name).read_bytes()

    trace = core.calls(transcript.read_bytes())
    # The two boundary fixtures use the same pristine eight-plot scene as the nominal treatment.
    setup = core.corrected_setup(read, trace, "physical-23001-treatment")
    saved_hashes = {}
    for stage in ("pre-arm-disk", "stopped", "cold-state"):
        scene, saved_hashes[stage] = core.saved_scene(read, stage, 23001, findings["world"])
        require(scene == core.BASE, "independent saved guard differs")
    require(saved_hashes["pre-arm-disk"] == saved_hashes["stopped"], "chunks changed before kill")
    marker = read("physical-crash-boundary.json")
    live = core.load(marker)
    wanted = core.expected_map(23001, "treatment", 0 if slot == BOUNDARIES[0] else 3)
    core.guard(live["guard"], wanted)
    writes = [list(p) for p in core.PICKS[23001]] if slot == BOUNDARIES[1] else []
    require(live["attempts"] == [f"{x},{y},{z}=true" for x, y, z in writes], "write order")
    return dict(**findings, status="verified", written_positions=writes,
                setup_measurements=setup, guard_cells=640, acknowledged=0,
                external_copies_after_kill=3, harvest_performed=False,
                diagnostic_sha256=sha256(marker).hexdigest(), anvil_chunk_sha256=saved_hashes)


def audit(slot, job, item, args, archives, core, inventory):
    info = dict(slot=slot, job=job["id"], job_conclusion=job["conclusion"])
    if item is None:
        return info | dict(status="no_artifact", job_status=job["status"])
    path = archives / (item["name"] + ".zip")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    require(len(raw) == item["size_in_bytes"] and item["digest"] == "sha256:" + digest, "ZIP identity")
    info.update(artifact=item["id"], sha256=digest, archive_bytes=len(raw))
    steps = {s["name"]: s["conclusion"] for s in job["steps"]}
    with ZipFile(path) as z:
        preflight = check_build(z, args.checkout, core, slot)
        if steps[COMPILE] != "success":
            require(job["conclusion"] == "failure" and steps[OBSERVE] == "skipped" and
                    preflight["limits"]["minecraft_world_started"] is False and
                    not any(p.startswith("treatment-evidence/") or p == "treatment-rcon.log"
                            for p in z.namelist()), "pre-world failure evidence unclear")
            return info | dict(status="failed_before_world", world=None, compile_status=preflight["status"],
                               exit_code=preflight["exit_code"], errors=preflight["errors"],
                               log_finalized=preflight["log_finalized"])
        require(preflight["status"] == "PASS", "compilation step and report conflict")
        if steps[OBSERVE] != "success":
            result = core.load(z.read("treatment-evidence/result.json"))
            require(result["source"] == SOURCE and result["slot"] == slot and
                    result["run_id"] == str(RUN) and result["attempt"] == "1" and
                    result["status"] != "passed", "runtime failure identity")
            names = sorted(z.namelist())
            return info | dict(status="physical_failed", reported_world=result.get("world"),
                               error=result.get("error"), durable_external_rows=sum(
                                   p.startswith("treatment-evidence/receiver/") and p.endswith(".json")
                                   for p in names), boundary_diagnostic_retained=(
                                   "treatment-evidence/physical-crash-boundary.json" in names))
        require(steps["Run actions/upload-artifact@v4"] == steps["Record prospective slot before setup"]
                == "success", "prospective plan or upload step failed")
        if slot in BOUNDARIES:
            with TemporaryDirectory(dir=args.archives) as subdir:
                row = check_boundary(slot, z, core, Path(subdir))
            return info | row | dict(ci_offline_replay=steps[REPLAY])
        return replay_slot(slot, item, job, archives, args, inventory, core)


def download_missing(directory, item):
    path = directory / (item["name"] + ".zip")
    if path.is_file():
        return
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as temporary:
        incoming = Path(temporary) / path.name
        with incoming.open("wb") as stream:
            subprocess.run(["gh", "api", "--hostname", "github.com",
                            f"repos/dylandlr/hearthbound/actions/artifacts/{item['id']}/zip"],
                           check=True, stdout=stream)
        require(incoming.stat().st_size == item["size_in_bytes"] and
                "sha256:" + sha256(incoming.read_bytes()).hexdigest() == item["digest"],
                "download size or digest mismatch")
        incoming.replace(path)


def earlier_worlds():
    root = HERE.parent
    archive = json.loads((root / "historical-cohorts.json").read_bytes())
    rows = [r for a in archive["attempts"] for r in a["slots"]]
    for attempt in (1, 2):
        rows.extend(json.loads((root / f"attempt-{attempt}-replay.json").read_bytes())["slots"])
    rows.extend(json.loads(p.read_bytes()) for p in root.glob("local-*.json"))
    return {r["world"] for r in rows if r.get("world")}


def nominal_inputs(archives, rows):
    nominal = [r["slot"] for r in rows if r["slot"].endswith(("-treatment", "-sham", "-noevent"))]
    if len(nominal) != 6:
        return {"verified_nominal_worlds": len(nominal), "complete": False}
    resources = {}
    for slot in nominal:
        with ZipFile(archives / f"treatment-{slot}.zip") as z:
            resources[slot] = json.loads(z.read("treatment-evidence/resources.json"))
    first = resources[nominal[0]]
    jars = {slot: dict(r["build"]["jars"]) for slot, r in resources.items()}
    jar_names = set.union(*(set(d) for d in jars.values()))
    differing = {name: {slot: names.get(name) for slot, names in jars.items()}
                 for name in sorted(jar_names) if len({v.get(name) for v in jars.values()}) > 1}
    return dict(verified_nominal_worlds=6, complete=True, jar_names=len(jar_names),
                identical_jars=len(jar_names) - len(differing), differing_jar_digests=differing,
                fixture_loot_measurement_match=all(r[k] == first[k] for r in resources.values()
                                                   for k in ("fixture", "loot", "measurement")),
                compiled_resource_and_config_trees_match=all(r["build"]["trees"] == first["build"]["trees"]
                                                           for r in resources.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--boundaries-only", action="store_true")
    parser.add_argument("--fetch-missing", action="store_true",
                        help="download missing original artifact IDs with authenticated gh")
    inputs = parser.parse_args()
    checkout = inputs.checkout.resolve()
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip() == SOURCE,
            "wrong implementation revision")
    require(subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "scripts", "tests/fixtures/crop_context"],
                           cwd=checkout).returncode == 0, "replay differs from the source revision")
    sys.path.insert(0, str(checkout / "scripts"))
    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        core = previous_replay(temp)
        all_slots = BOUNDARIES + tuple(core.SLOTS)
        run, jobs, items = metadata(inputs.archives, all_slots, core)
        args = SimpleNamespace(checkout=checkout, archives=temp, source=SOURCE, run=str(RUN), attempt="1")
        rows = []
        for slot in BOUNDARIES if inputs.boundaries_only else all_slots:
            job = jobs[f"observe ({slot})"]
            try:
                item = items.get("treatment-" + slot)
                if inputs.fetch_missing and item:
                    download_missing(inputs.archives, item)
                rows.append(audit(slot, job, item, args, inputs.archives,
                                  core, list(items.values())))
            except Exception as error:
                rows.append(dict(slot=slot, status="unverified", job=job["id"], error=str(error)))
    verified = [r for r in rows if r["status"] == "verified"]
    worlds = {r["world"] for r in verified}
    require(len(worlds) == len(verified), "a world UUID was reused")
    prior = earlier_worlds()
    require(not worlds.intersection(prior), "new world UUID appears in historical or supplemental evidence")
    report = dict(source=SOURCE, run=RUN, attempt=1, workflow_status=run["status"],
                  workflow_conclusion=run["conclusion"], planned=len(all_slots), inspected=len(rows),
                  verified_distinct_worlds=len(worlds), all_inspected_verified=len(verified) == len(rows),
                  earlier_distinct_worlds_checked=len(prior),
                  scheduled_witness_records=sum(r.get("raw_native_frames", r.get("staged_records", 0))
                                                for r in verified),
                  out_of_band_boundary_diagnostics=sum(r["slot"] in BOUNDARIES for r in verified),
                  scheduler_receipts=sum(r.get("settlements", r.get("scheduler_receipts", 0))
                                         for r in verified),
                  harvest_trials=0,
                  nominal_resource_comparison=nominal_inputs(inputs.archives, verified), slots=rows)
    inputs.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{len(worlds)}/{len(rows)} inspected physical worlds independently verified.")
    return 0 if len(verified) == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
