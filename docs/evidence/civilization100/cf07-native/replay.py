"""Independent audit of downloaded CF-07 artifacts against a specific workflow run."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import subprocess
import tempfile
import zipfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout", type=Path)
parser.add_argument("downloads", type=Path)
parser.add_argument("source")
parser.add_argument("run_id")
parser.add_argument("attempt")
parser.add_argument("output", type=Path)
args = parser.parse_args()
sys.path.insert(0, str(args.checkout.resolve() / "scripts"))
from event_scenarios import Scenario
from run_colony_reliability_trial import NbtReader

expected = dict(zip(("before-incomplete", "after-incomplete", "before-sidecar", "after-sidecar",
                     "before-journal", "after-journal", "before-ready", "after-ready"),
                    (0, 1, 1, 2, 2, 3, 3, 4)))
actual_source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.checkout, text=True).strip()
if actual_source != args.source:
    raise ValueError("audit requires the exact implementation checkout")
artifacts = json.loads((args.downloads / "inventory.json").read_text())
rows = []
sha = lambda b: hashlib.sha256(b).hexdigest()
cohorts = set()
worlds = set()


def check(cond, why):
    if not cond:
        raise ValueError(why)


for slot, stage in expected.items():
    row = dict(slot=slot, expected_prefix=stage, status="unverified")
    rows.append(row)
    try:
        artifact, = [a for a in artifacts if a["name"] == "cf07-" + slot]
        data = (args.downloads / (slot + ".zip")).read_bytes()
        check(sha(data) == artifact["digest"].removeprefix("sha256:") and len(data) == artifact["size_in_bytes"],
              "archive size or SHA-256 mismatch")
        row.update(artifact_id=artifact["id"], artifact_sha256=sha(data), archive_bytes=len(data))
        with zipfile.ZipFile(io.BytesIO(data)) as z, tempfile.TemporaryDirectory() as tmp:
            names = z.namelist()
            check(len(set(names)) == len(names), "duplicate archive entry")
            plan = z.read("cf07-plan/slot.txt").decode().split()
            check(plan == [args.source, args.run_id, args.attempt, slot], "plan provenance")
            read = lambda p: z.read("cf07-evidence/" + p)
            result = json.loads(read("result.json"))
            row["runner_status"] = result["status"]
            if result["status"] != "passed":
                row["runner_error"] = result.get("error")
            check((result["source"], result["slot"], result["run_id"], result["attempt"], result["status"]) ==
                  (args.source, slot, args.run_id, args.attempt, "passed"), "runner outcome or provenance")
            cohort = json.loads(read("cohort.json"))
            cohort_digest = sha(read("cohort.json"))
            cohorts.add(cohort_digest)
            check(cohort["slots"] == expected and cohort["source"] == args.source, "cohort")
            scenario = Scenario.from_manifest(read("manifests/" + slot))
            check(scenario.trial_id == slot and scenario.seed == 23001 and scenario.mode == "no_event" and
                  len(scenario.schedule.events) == 0 and scenario.manifest_digest == cohort["manifests"][slot], "scenario")
            temp = Path(tmp)
            (temp / "owner.db").write_bytes(read("owner.sqlite"))
            with sqlite3.connect((temp / "owner.db").as_uri() + "?mode=ro", uri=True) as db:
                bindings = db.execute("select trial,cohort,run,world,context,attempted from slots").fetchall()
                check({r[0] for r in bindings} == set(expected) and len(bindings) == 8, "registry slots")
                active, = [r for r in bindings if r[3] is not None]
            trial, digest, run, world, context, attempted = active
            check((trial, digest, run, world, attempted) ==
                  (slot, cohort_digest, scenario.journal_run_id, result["world"], 0), "active registration")
            check(world not in worlds, "world UUID reused")
            worlds.add(world)
            row["world_uuid"] = world
            bind = read("binding").decode("ascii").splitlines()
            check(len(bind) == 7 and bind[0] == world and bind[1] == cohort_digest and bind[-1] == context, "binding")
            check(bind[2] == sha((args.checkout / "tests/fixtures/crop_context/eight-plots.config").read_bytes())
                  and bind[5] == sha((args.checkout / "scripts/run_cf07_native.py").read_bytes()), "frozen inputs")
            check(all(r[1] == cohort_digest and r[2] == Scenario.from_manifest(read("manifests/" + r[0])).journal_run_id
                      and r[5] == 0 and (r[0] == slot or r[3:5] == (None, None)) for r in bindings),
                  "unexpected slot enrollment or attempt")
            expected_admission = "ABSENT" if stage == 0 else "READY" if stage == 4 else "HELD"
            trace = z.read("cf07-rcon.log").decode()
            native_line = [line for line in trace.splitlines() if "command='hb-cf07 inspect'" in line]
            check(len(native_line) == 1 and "CF07 " + expected_admission + " pid=" in native_line[0], "cold native read")
            check(result["admission"] == expected_admission, "admission")
            for x in range(4):
                for zz in range(2):
                    for y, block in ((63, "farmland"), (64, "wheat[age=7]")):
                        cmd = f"command='execute if block {x} {y} {zz} minecraft:{block}'"
                        probe = [line for line in trace.splitlines() if cmd in line and "test passed" in line.lower()]
                        check(len(probe) == 2 and trace.index(probe[0]) < trace.index(native_line[0]) <
                              trace.rindex(probe[-1]), "before/after block observations")
            snapshots = [("after-setup", min(stage, 1))]
            if stage >= 2:
                snapshots.append(("after-kill", stage))
            snapshots.append(("after-inspection", stage))
            observations = []
            for directory, prefix in snapshots:
                read_stage = lambda name: read(directory + "/" + name)
                tags = NbtReader(gzip.decompress(read_stage("hearthbound_world_identity_v1.dat"))).root()
                check(tags["data"]["worldUuid"] == world, "UUID")
                level = NbtReader(gzip.decompress(read_stage("level.dat"))).root()
                check(level["Data"]["WorldGenSettings"]["seed"] == 23001, "world seed")
                filenames = ("hearthbound_cf07_v1.dat", "cf07-context", "cf07-journal")
                for i, filename in enumerate(filenames):
                    check(("cf07-evidence/" + directory + "/" + filename in names) == (i < prefix), "file presence")
                if prefix >= 1:
                    marker = NbtReader(gzip.decompress(read_stage(filenames[0]))).root()["data"]
                    check(marker == dict(world=world, run=run, digest=context, state="READY" if prefix == 4 else "INCOMPLETE"), "marker")
                if prefix >= 2:
                    check(sha(read_stage(filenames[1])) == context, "sidecar")
                if prefix >= 3:
                    path = temp / (directory + ".journal")
                    path.write_bytes(read_stage(filenames[2]))
                    with scenario.open_scheduler(path, world) as journal:
                        check((journal.cursor, journal.next_index, journal.pending) == (-1, 0, None), "journal")
                observations.append([sha(read_stage(f)) for f in filenames[:min(3, prefix)]])
            check(observations[-2] == observations[-1], "inspection changed prefix bytes")
            row.update(status="verified", observed_admission=expected_admission)
    except Exception as exc:
        row["error"] = str(exc)
summary = dict(source=args.source, run_id=args.run_id, attempt=args.attempt, slots=rows,
               planned=len(expected), verified=sum(r["status"] == "verified" for r in rows))
summary["all_verified"] = summary["verified"] == len(expected) and len(cohorts) == 1 and len(worlds) == 8
args.output.write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k:v for k,v in summary.items() if k != "slots"}))
if not summary["all_verified"]:
    raise SystemExit(1)
