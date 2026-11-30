"""CF-01/17. Six fresh Forge worlds sharing one byte-pinned runtime."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

import crop_fixture_registry as registry
from crop_treatment_evidence import HARVEST_MODES, harvest_items, strict_object, verify
from event_scenarios import Scenario
from replay_crop_crash_boundary import check_saved_template
from run_cf07_native import ROOT, WORLD, native, save, server, sha
from run_crop_tick_witness import check, persist, probe, run
from run_crop_treatment import (STAGING, RULES, buffer_header, canonical, file_hash, inputs,
                                reserve_buffer, retained_state, setup, verify_template)

STRIDE = 16384
PROTOCOL = "crop-native-harvest-v1"
SLOTS = list(HARVEST_MODES)
MAPPED = "forge-1.20.1-47.4.10_mapped_official_1.20.1.jar"


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=strict_object)


def pin_runtime(out, r, pid, props, source, cohort):
    bindings = inputs(out, r, pid, props, source, cohort)
    resources = read(out / "resources.json")
    resources["loot"]["operation"] = "native destroyBlock with drops, empty tool, tick 1260"
    resources["measurement"][Path(__file__).name] = file_hash(Path(__file__))
    save(out / "resources.json", resources)
    runtime = dict(resources["build"])
    runtime["properties"] = re.sub(r"(?m)^level-seed=(23001|23002)$", "level-seed=<registered seed>", props)
    check(runtime["properties"] != props, "unexpected seed properties")
    handles = set()
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        try:
            name = os.readlink(fd)
            if Path(name).name == MAPPED:
                handles.add(file_hash(fd))
        except FileNotFoundError:
            continue
    mapped = [digest for name, digest in runtime["jars"] if name == MAPPED]
    check(len(mapped) == 1 and handles == set(mapped), "running JVM mapped Forge handle mismatch")
    # Setup and observation execute in different JVMs. Both must match before arming.
    shared = dict(runtime=runtime, loaded_mapped=mapped[0], loot=resources["loot"],
                  measurement=resources["measurement"], fixture=resources["fixture"])
    lock = Path(os.environ["HEARTHBOUND_HARVEST_PIN"])
    if not lock.exists():
        check(os.environ["HEARTHBOUND_TICK_SLOT"] == SLOTS[0] and out.name == SLOTS[0],
              "only the first setup may establish the runtime")
        persist(lock, canonical(shared))
    check(lock.read_bytes() == canonical(shared), "runtime differs from cohort pin")
    return (*bindings[:3], sha(canonical(resources["loot"])), sha(canonical(resources["measurement"])))


def replay_world(out, slot, source):
    plan = read(out / "cohort.json")
    sc = Scenario.from_manifest((out / "manifests" / slot).read_bytes())
    check(plan["source"] == source and plan["protocol"] == PROTOCOL and plan["slots"] == SLOTS
          and sc.seed == int(slot.split("-")[1]) and sc.mode == HARVEST_MODES[slot], "scenario identity")
    world, cohort, fixture, build, loot, measure, context = (out/"binding").read_text().splitlines()
    resources = read(out/"resources.json")
    shared = read(out.parent/"runtime.json")
    for stage in (resources, read(out/"observe-runtime/resources.json")):
        runtime = dict(stage["build"])
        props = runtime["properties"]
        runtime["properties"] = props.replace(f"level-seed={sc.seed}\n", "level-seed=<registered seed>\n")
        check(runtime["properties"] != props and runtime == shared["runtime"] and
              all(stage[k] == shared[k] for k in ("loot","fixture","measurement")) and
              [h for name,h in runtime["jars"] if name == MAPPED] == [shared["loaded_mapped"]], "runtime replay")
    check(sha((out/"cohort.json").read_bytes()) == cohort and
          (fixture, build, loot, measure) == (resources["fixture"], *[sha(canonical(resources[k])) for k in ("build","loot","measurement")]), "resource bindings")
    check(sha((out/"stopped/sidecar").read_bytes()) == context, "saved context")
    data = (out/"stopped/physical-witness").read_bytes()
    header = buffer_header((slot,cohort,sc.journal_run_id,world,context))
    check(len(data) == 15*STRIDE and data[:STRIDE] == header.ljust(STRIDE,b"\0"), "staging binding")
    previous = "genesis"
    hashes, counts = [], []
    for i in range(14):
        row = (out/"receiver"/f"{i:02}.json").read_bytes()
        check(data[(i+1)*STRIDE:(i+2)*STRIDE] == row.ljust(STRIDE,b"\0"), "receiver and staged record differ")
        previous = verify(row,i,previous,slot,sc,world,context)
        hashes.append(previous)
        if i >= 11:
            raw = json.loads(row)
            counts.append(harvest_items(raw["guard"],raw["items"]))
    check(counts[0] == counts[1] == counts[2], "native item totals changed through tick 1261")
    check_saved_template(out/"stopped", world, sc.seed, empty_plots=True)
    with sc.open_scheduler(out/"stopped/journal", world) as owner:
        wanted = [] if sc.mode == "no_event" else [(1200,hashes[3]),(1240,hashes[7])]
        check(owner.pending is None and [(r.effect_tick,r.evidence_id) for r in owner.receipts if r.outcome=="APPLIED"] == wanted
              and len(owner.receipts) == len(wanted), "scheduler receipts")
    return dict(slot=slot, seed=sc.seed, mode=sc.mode, world=world, wheat=counts[0]["minecraft:wheat"],
                seeds=counts[0]["minecraft:wheat_seeds"], observations=14)


def harvest_trial(out,password,sc,key):
    slot,cohort,_,world,context = key
    reserve_buffer(key, STRIDE)
    (out/"receiver").mkdir()
    registry.record(out/"owner.sqlite","begin-attempt",*key)
    previous = "genesis"
    with server(out,"observe","inspect",password) as (boot,r):
        pid = int(native(r,"inspect","READY")[1])
        for rule,value in RULES.items():
            r.require("gamerule "+rule,value)
        observed = out/"observe-runtime"
        observed.mkdir()
        res = read(out/"resources.json")["build"]
        pin_runtime(observed,r,pid,res["properties"],res["source"],cohort)
        verify_template(r,sc,out,"physical-guard","ready-before-arm")
        check(probe(r,"arm").startswith("RUNNING "), "arm refused")
        deadline = time.monotonic()+110
        for i in range(14):
            while True:
                state,n,*_ = probe(r,"status").split()
                if state not in ("RUNNING","AWAITING_ACK") or time.monotonic() > deadline:
                    raise ValueError((i,state,probe(r,"rejection")))
                if int(n)>i:
                    break
                time.sleep(.05)
            segment = STAGING.read_bytes()[(i+1)*STRIDE:(i+2)*STRIDE]
            row = segment.rstrip(b"\0")
            persist(out/"receiver"/f"{i:02}.json",row)
            previous = verify(row,i,previous,slot,sc,world,context)
            check(probe(r,"ack "+previous) == f"ACK {i+1}", "ACK mismatch")
        check(probe(r,"status").startswith("COMPLETE 14 14 "), "incomplete measurement")
        boot.end(r)
    retained_state(out,"stopped")
    return dict(status="passed", **replay_world(out,slot,os.environ["HEARTHBOUND_EXPECTED_COMMIT"]))


def suite(out, source):
    out.mkdir()
    save(out/"plan.json",dict(source=source,protocol=PROTOCOL,slots=SLOTS,expected_wheat=[4,8,8,4,8,8]))
    run_dir = WORLD.parent
    # ForgeGradle can create run/ during compilation. Preserve it separately.
    if run_dir.exists():
        check(not WORLD.exists() and not (run_dir/"server.properties").exists(), "existing server")
        run_dir.rename(out.parent/("pre-harvest-build-"+out.name))
    outcomes = []
    for slot in SLOTS:
        env = dict(os.environ, HEARTHBOUND_TICK_SLOT=slot, HEARTHBOUND_HARVEST_PIN=str(out/"runtime.json"))
        with (out/(slot+".log")).open("x") as stream:
            ret = subprocess.run([os.sys.executable,__file__,str(out),"--slot",slot],env=env,stdout=stream,stderr=subprocess.STDOUT)
        print(f"{slot} exited {ret.returncode}", flush=True)
        outcomes.append(dict(slot=slot,exit=ret.returncode))
        save(out/"executions.json",outcomes)
        if run_dir.exists():
            # World bytes stay isolated; server.properties includes a per-world RCON secret.
            quarantine = ROOT.parent/("harvest-world-"+out.name+"-"+slot)
            run_dir.rename(quarantine)
    check(all(x["exit"]==0 for x in outcomes),"incomplete cohort; inspect per-world records")
    rows = [replay_world(out/s,s,source) for s in SLOTS]
    check(len({x["world"] for x in rows}) == 6, "world reuse")
    save(out/"summary.json",dict(source=source,runtime_sha256=file_hash(out/"runtime.json"),worlds=rows))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--slot",choices=SLOTS)
    args=parser.parse_args()
    directory=args.out.resolve()
    source=os.environ["HEARTHBOUND_EXPECTED_COMMIT"]
    if args.slot:
        directory=directory/args.slot
        directory.mkdir()
        run(args.slot,directory,SLOTS,harvest_trial,modes=HARVEST_MODES,protocol=PROTOCOL,
            seeds={s:int(s.split("-")[1]) for s in SLOTS},resource_inputs=pin_runtime,
            build_fixture=setup,measurement=Path(__file__))
    else:
        suite(directory,source)
