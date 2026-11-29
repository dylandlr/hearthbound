"""Replay fresh attempt-2 worlds without recounting inherited jobs.

Usage: python replay_retry.py CHECKOUT ARCHIVE_DIRECTORY OUTPUT.json
Place the two original GitHub artifact ZIPs in ARCHIVE_DIRECTORY, with the
treatment-physical names in attempt-2-metadata/artifacts.json. The evidence
record links every rerun to its original job and original archive ID.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from replay_attempt import RUN, SOURCE, metadata, previous_replay, replay_slot, require

HERE = Path(__file__).resolve().parent
ATTEMPT_2_SNAPSHOTS = {
    "artifacts.json": "aff51b53f310519d834a64bc422825b9e346b7649e02d7a2d45ffe71481cee1a",
    "attempt-2.json": "64fa82b5ad1945d9bff4bc3a42074b108c3c247d2198a1720a5ca16aa71eb9cd",
    "jobs-attempt-2.json": "39a50e8d765ddd8416f435f3dace86b79c9e827fea2edf7d4c09654d77f4a9c7",
}


def records(filename):
    return json.loads((HERE / filename).read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    checkout = options.checkout.resolve()
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip() == SOURCE,
            "wrong implementation revision")
    sys.path.insert(0, str(checkout / "scripts"))
    for name, digest in ATTEMPT_2_SNAPSHOTS.items():
        raw = (HERE / "attempt-2-metadata" / name).read_bytes()
        require(sha256(raw).hexdigest() == digest, "changed GitHub metadata " + name)
    run = records("attempt-2-metadata/attempt-2.json")
    require((run["id"], run["head_sha"], run["run_attempt"], run["status"], run["path"], run["repository"]["full_name"])
            == (RUN, SOURCE, 2, "completed", ".github/workflows/crop-treatment.yml", "dylandlr/hearthbound"),
            "wrong rerun")
    first = {r["slot"]: r for r in records("attempt-1-replay.json")["slots"]}
    latest = records("attempt-2-metadata/jobs-attempt-2.json")["jobs"]
    require(len(latest) == len(first) and len({j["id"] for j in latest}) == len(first), "incomplete rerun job list")
    outcomes = []
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        core = previous_replay(directory)
        original_artifacts, original_jobs = metadata(HERE / "attempt-1-metadata", core)
        original_ids = {a["id"] for a in original_artifacts}
        inventory = records("attempt-2-metadata/artifacts.json")["artifacts"]
        new_archives = [a for a in inventory if a["id"] not in original_ids]
        args = SimpleNamespace(checkout=checkout, archives=directory, source=SOURCE, run=str(RUN), attempt="2")
        for slot in core.SLOTS:
            name = f"observe ({slot})"
            old_job = original_jobs[name]
            old_evidence = first[slot]
            job, = (j for j in latest if j["name"] == name)
            require((job["run_id"], job["run_attempt"], job["head_sha"], job["status"], job["conclusion"]) ==
                    (RUN, 2, SOURCE, "completed", "success"), "incomplete or unsuccessful rerun job")
            linkage = dict(prior_job=old_job["id"], prior_artifact=old_evidence["artifact"],
                           prior_disposition=old_evidence["status"], attempt_2_job=job["id"])
            if old_evidence["status"] == "verified":
                require(all(old_job[k] == job[k] for k in ("started_at", "completed_at", "steps", "runner_id"))
                        and job["completed_at"] < run["run_started_at"] and
                        not any(a["name"] == "treatment-"+slot for a in new_archives), "inherited job mismatch")
                outcomes.append(dict(slot=slot, execution="inherited_attempt_1", world=old_evidence["world"], **linkage))
            else:
                require(old_evidence["status"] == "failed_before_world" and job["started_at"] >= run["run_started_at"],
                        "unexpected retry")
                item, = (a for a in new_archives if a["name"] == "treatment-"+slot)
                require(item["workflow_run"]["id"] == RUN and item["workflow_run"]["head_sha"] == SOURCE
                        and item["created_at"] >= job["started_at"], "new archive provenance")
                row = replay_slot(slot, item, job, options.archives, args, new_archives, core)
                outcomes.append(dict(**row, execution="fresh_attempt_2", **linkage))
    fresh = [r for r in outcomes if r["execution"] == "fresh_attempt_2"]
    require(len(fresh) == len(new_archives) == 2 and len({r["world"] for r in outcomes}) == len(outcomes),
            "extra or duplicated execution")
    historical = {r["world"] for a in records("historical-cohorts.json")["attempts"] for r in a["slots"]}
    local = {json.loads(path.read_bytes())["world"] for path in HERE.glob("local-*.json")}
    prior = {r["world"] for r in first.values() if r.get("world")}
    require(len(historical | local | prior) == len(historical) + len(local) + len(prior), "old worlds not distinct")
    require(all(r["world"] not in historical | local | prior for r in fresh), "retry world used previously")
    report = dict(source=SOURCE, run_id=RUN, attempt=2, reported_ci_conclusion=run["conclusion"],
                  fresh_executions=len(fresh), inherited_executions=len(outcomes)-len(fresh),
                  prior_worlds_checked=dict(historical=len(historical), attempt_1=len(prior), supplemental_local=len(local)),
                  combined_distinct_physical_worlds=len(outcomes), new_native_witnesses=sum(r["raw_native_frames"] for r in fresh),
                  physical_harvest_trials=0, slots=outcomes)
    options.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
