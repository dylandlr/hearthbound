"""Replay a GitHub harvest artifact using the exact implementation checkout.

python replay.py SOURCE_CHECKOUT ARTIFACT.zip ARTIFACT_SHA256 GIT_SHA RUN_ID
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replay(checkout, archive, expected_digest, source, run_id):
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=checkout,text=True).strip()==source,
            "wrong replay source")
    require(subprocess.run(["git","diff","--quiet","HEAD","--","scripts","tests/fixtures"],
                           cwd=checkout).returncode==0, "modified source inputs")
    require(digest(archive.read_bytes()) == expected_digest, "archive digest differs from GitHub")
    sys.path.insert(0,str(checkout/"scripts"))
    from crop_treatment_evidence import HARVEST_MODES, fixture_sha, strict_object
    from event_scenarios import Scenario
    from run_crop_harvest import replay_world
    from test_event_scheduler_crop_context import fixture, oracle

    def read(path):
        return json.loads(path.read_bytes(),object_pairs_hook=strict_object)

    slots = list(HARVEST_MODES)
    native_rows = []
    failures = []
    with TemporaryDirectory() as tmp, ZipFile(archive) as z:
        members = z.infolist()
        require(len(members) == len({m.filename for m in members}) and
                all(not PurePosixPath(m.filename).is_absolute() and ".." not in PurePosixPath(m.filename).parts
                    for m in members), "ambiguous archive members")
        z.extractall(tmp)
        root=Path(tmp)/"harvest-evidence"
        build=read(Path(tmp)/"harvest-build/preflight.json")
        require(build["source_commit"]==source and build["status"]=="PASS", "unverified native build")
        require(read(root/"plan.json")==dict(source=source,protocol="crop-native-harvest-v1",slots=slots,
                                            expected_wheat=[4,8,8,4,8,8]), "wrong prospective plan")
        execs=read(root/"executions.json")
        require([x["slot"] for x in execs]==slots,"missing or reordered slots")
        for execution in execs:
            slot=execution["slot"]
            directory=root/slot
            res=read(directory/"result.json")
            require(res["slot"]==slot and res["source"]==source and str(res["run_id"])==str(run_id),
                    "wrong job or slot")
            if execution["exit"] or res["status"]!="passed":
                failures.append(dict(slot=slot,error=res.get("error"),exit=execution["exit"]))
                continue
            world,cohort,template,build_hash,loot,measure,context=(directory/"binding").read_text().splitlines()
            sc=Scenario(fixture(),int(slot.split("-")[1]),HARVEST_MODES[slot],slot)
            require(sc.manifest==(directory/"manifests"/slot).read_bytes() and template==fixture_sha(), "fixture mismatch")
            sidecar,_=oracle(sc,world,(cohort,template,build_hash,loot,measure))
            require((directory/"ready/cf07-context").read_bytes()==sidecar==(directory/"stopped/sidecar").read_bytes()
                    and digest(sidecar)==context, "unbound context")
            with sqlite3.connect((directory/"owner.sqlite").as_uri()+"?mode=ro",uri=True) as db:
                enrolled=db.execute("SELECT trial,run,world,context FROM slots WHERE attempted=1").fetchall()
            require(enrolled==[(slot,sc.journal_run_id,world,context)],"owner mismatch")
            hashes=read(directory/"resources.json")["measurement"]
            for name,h in hashes.items():
                require("/" not in name and digest((checkout/"scripts"/name).read_bytes())==h, "source hash "+name)
            row=replay_world(directory,slot,source)
            # Independently count stacks by item ID from native NBT observations across the harvest.
            witness=[read(directory/"receiver"/f"{n:02}.json") for n in range(14)]
            counts=[]
            for frame in witness:
                guard=frame["guard"]
                counts.append([sum(e["count"] for e in guard["entities"] if e.get("item")==item)
                               for item in ("minecraft:wheat","minecraft:wheat_seeds")])
            require(counts[:11]==[[0,0]]*11 and counts[11:]==[[row["wheat"],row["seeds"]]]*3,
                    "late, lost, or premature output")
            require(all(row[k]==res[k] for k in row), "summary disagrees with raw observations")
            row["last_observation_sha256"]=digest((directory/"receiver/13.json").read_bytes())
            native_rows.append(row)
        require(len({r["world"] for r in native_rows})==len(native_rows),"reused saved world")
        comparisons=[]
        for seed in (23001,23002):
            yields={r["mode"]:r["wheat"] for r in native_rows if r["seed"]==seed}
            if len(yields)==3:
                comparisons.append(dict(seed=seed,sham_minus_treatment=yields["sham"]-yields["treatment"],
                                        noevent_minus_treatment=yields["no_event"]-yields["treatment"],
                                        sham_minus_noevent=yields["sham"]-yields["no_event"]))
        return dict(source=source,run_id=run_id,archive_sha256=expected_digest,declared=len(slots),
                    complete=len(native_rows)==6,worlds=native_rows,failures=failures,comparisons=comparisons,
                    mapped_forge_sha256=read(root/"runtime.json")["loaded_mapped"] if (root/"runtime.json").exists() else None)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("checkout","archive"):p.add_argument(name,type=Path)
    for name in ("digest","source","run_id"):p.add_argument(name)
    args=p.parse_args()
    result=replay(args.checkout.resolve(),args.archive,args.digest,args.source,args.run_id)
    print(json.dumps(result,indent=2))
    sys.exit(0 if result["complete"] else 1)
