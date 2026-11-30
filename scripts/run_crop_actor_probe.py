"""CF-19/20 method boundary: real crop adapter plus isolated native observers.

Observers are not enrolled workers. Commands invoke the existing village sensor,
exchange and policy menu; this deliberately does not certify LivingTick or C03.
"""
import argparse
import json
import os
from pathlib import Path
import re
import time

import crop_fixture_registry as registry
from crop_actor_evidence import replay, verify_actor_snapshots, verify_private_plans, verify_private_plan_phase
from crop_treatment_evidence import strict_object, verify
from run_cf07_native import INPUT, ROOT, native, save, server, sha
from run_crop_tick_witness import check, persist, probe, run
from run_crop_treatment import (RULES, STAGING, inputs, reserve_buffer, retained_state,
                                setup, verify_template, check_attempts)
from test_crop_actor_boundaries import private_plan_variants
from rcon_private_communication_trial import MultipartRcon

MODES = {"physical-23001-"+label:mode for label,mode in
         (("treatment","treatment"),("sham","sham"),("noevent","no_event"))}
PROTOCOL = "crop-actor-method-boundary-v1"


class ActorRcon(MultipartRcon):
    def run(self, command):
        return self.stop_server() if command == "stop" else super().run(command)


def actor(r, command, destination):
    raw = r.run("hb-crop-actor " + command).strip()
    check(raw.startswith("CFA "), "missing actor probe response: " + raw[:200])
    payload = raw[4:].encode()
    persist(destination, payload)
    data = json.loads(payload, object_pairs_hook=strict_object)
    check(data["status"] == "OK", "actor probe refused: " + str(data))
    return data


def actor_inputs(out, r, pid, props, source, cohort):
    bindings = inputs(out,r,pid,props,source,cohort)
    resources = json.loads((out/"resources.json").read_bytes())
    for name in ("run_crop_actor_probe.py", "crop_actor_evidence.py", "test_crop_actor_boundaries.py",
                 "rcon_private_communication_trial.py"):
        resources["measurement"][name] = sha((ROOT/"scripts"/name).read_bytes())
    resources["measurement"]["actor_protocol"] = PROTOCOL
    resources["measurement"]["private_plans"] = [s.manifest_digest for s in private_plan_variants()]
    resources["measurement"]["public_actor_geometry"] = {
        "district":[-5,64,-9],"near":[8.5,64,.5],"stale":[9.5,64,.5],
        "stale_moved":[40.5,64,.5],"peer":[19.5,64,.5],"depot":[5,64,-4],"seeds":2}
    save(out/"resources.json",resources)
    canonical = json.dumps(resources["measurement"],sort_keys=True,separators=(",",":")).encode()
    return (*bindings[:4],sha(canonical))


def actor_setup(r, scenario, out):
    setup(r,scenario,out)
    r.run("forceload add 0 -16 47 15")
    deadline = time.monotonic()+20
    for x in (8,19,40):
        while "test passed" not in r.run(f"execute if loaded {x} 64 0").lower():
            check(time.monotonic()<deadline,"observer chunk unavailable")
            time.sleep(.1)
    r.require("setblock 5 64 -4 minecraft:chest", "changed the block")
    r.require("item replace block 5 64 -4 container.0 with minecraft:wheat_seeds 2", "replaced a slot")
    plans = INPUT/"actor-plans"
    plans.mkdir()
    copies = out/"private-plans"
    copies.mkdir()
    for i, scenario in enumerate(private_plan_variants()):
        (plans/f"{i}.manifest").write_bytes(scenario.manifest)
        (copies/f"{i}.manifest").write_bytes(scenario.manifest)


def trial(out,password,sc,key):
    slot,_,_,world,context = key
    reserve_buffer(key)
    (out/"receiver").mkdir()
    (out/"actors").mkdir()
    registry.record(out/"owner.sqlite","begin-attempt",*key)
    snapshots = {}
    def capture(r,name,command):
        snapshots[name] = actor(r,command,out/"actors"/(name+".json"))
        return snapshots[name]
    with server(out,"observe","inspect",password) as (boot,r):
        # Actor snapshots exceed one Minecraft RCON fragment. Use the existing
        # bounded multipart client for this connection before its first command.
        r = ActorRcon(r.sock)
        native(r,"inspect","READY")
        verify_template(r,sc,out,"physical-guard","ready-before-arm")
        capture(r,"initial","init")
        native(r,"preflight","ADMITTED")
        check(probe(r,"arm").startswith("RUNNING "),"arm refused")
        deadline = time.monotonic()+75
        while True:
            now = int(re.search(r"(\d+)\D*$",r.run("time query gametime"))[1])
            if now >= 1080:
                break
            check(time.monotonic()<deadline,"pre-effect sensing deadline")
            time.sleep(.15)
        check(now < 1090,"missed prespecified sensing window")
        capture(r,"sensed-before","sense")
        differential = actor(r,"compare-plans",out/"private-plan-comparison.json")
        verify_private_plans(differential,private_plan_variants(),world)
        capture(r,"moved-stale","move-stale")
        verify_private_plan_phase(differential,snapshots,world)
        previous = "genesis"
        deadline = time.monotonic()+110
        for i in range(14):
            while True:
                state,n,*_ = probe(r,"status").split()
                check(state in ("RUNNING","AWAITING_ACK") and time.monotonic()<deadline,
                      f"native capture {i}: {state}")
                if int(n)>i:
                    break
                time.sleep(.05)
            raw = probe(r,f"record {i}").encode()
            persist(out/"receiver"/f"{i:02}.json",raw)
            segment = STAGING.read_bytes()[(i+1)*4096:(i+2)*4096]
            check(segment == raw.ljust(4096,b"\0"),"physical witness disagreement")
            previous = verify(raw,i,previous,slot,sc,world,context)
            check(probe(r,"ack "+previous)==f"ACK {i+1}","ACK mismatch")
            if i == 3:
                check_attempts(out,r,slot,sc)
                capture(r,"after-effect-before-sense","snapshot")
                capture(r,"sensed-after","sense")
                capture(r,"exchanged","exchange")
        check(probe(r,"status").startswith("COMPLETE 14 14 "),"physical cohort incomplete")
        # All historical crop books stay present; known() must expire them without sensing.
        expiry = snapshots["sensed-after"]["tick"] + 601
        deadline = time.monotonic()+40
        while True:
            reply = r.run("time query gametime")
            now = int(re.search(r"(\d+)\D*$",reply)[1])
            if now >= expiry:
                break
            check(time.monotonic()<deadline,"expiry observation deadline")
            time.sleep(.25)
        capture(r,"expired","snapshot")
        verify_actor_snapshots(snapshots,sc,world)
        r.require('execute if data block 5 64 -4 Items[{Slot:0b,id:"minecraft:wheat_seeds",Count:2b}]',"test passed")
        boot.end(r)
    retained_state(out,"stopped")
    return dict(status="passed",method_boundary_only=True,harvest_performed=False,
                world=world,mode=sc.mode,actor_observations=7,physical_observations=14)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("slot",choices=MODES)
    p.add_argument("output",type=Path)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--source",default=os.environ.get("HEARTHBOUND_EXPECTED_COMMIT"))
    a=p.parse_args()
    if a.replay:
        check(a.source is not None,"offline replay requires independently supplied --source")
        print(json.dumps(replay(a.output,a.source,a.slot),sort_keys=True))
    else:
        a.output.mkdir(parents=True,exist_ok=False)
        run(a.slot,a.output.resolve(),list(MODES),trial,modes=MODES,protocol=PROTOCOL,
            resource_inputs=actor_inputs,build_fixture=actor_setup,measurement=Path(__file__))
