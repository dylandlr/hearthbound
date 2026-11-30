"""Native sham scheduler START/END and cold reconciliation, one fresh world per slot."""
from dataclasses import replace
from hashlib import sha256
import argparse
from pathlib import Path
import shutil
import time

import crop_fixture_registry as registry
from crop_tick_evidence import TICKS, verify
from run_cf07_native import FILES, native, server
from run_crop_tick_witness import check, persist, probe, run, vanilla

CASES = ["sham-preflight", "sham-nominal", *[f"sham-{phase}-{cut}" for phase in ("start","end") for cut in ("capture","receipt","ack")]]


def preflight_trial(out, password, scenario, key):
    with server(out, "admission", "inspect", password) as (boot, r):
        native(r, "inspect", "READY")
        vanilla(r)
        registry.record(out/"owner.sqlite", "begin-attempt", *key)
        native(r, "preflight", "ADMITTED")
        r.run("worldborder center 0 0")
        r.run("worldborder set 4")
        native(r, "preflight", "BOUNDS")
        r.run("worldborder set 59999968")
        native(r, "preflight", "ADMITTED")
        r.run("setblock 3 63 1 minecraft:farmland[moisture=6]")
        native(r, "preflight", "SUPPORT 3 64 1")
        r.run("setblock 3 63 1 minecraft:farmland[moisture=7]")
        for block in ("minecraft:air", "minecraft:chest", "minecraft:wheat[age=6]"):
            r.run(f"setblock 3 64 1 {block}")
            native(r, "preflight", "CROP 3 64 1")
        check(probe(r, "arm").startswith("RUNNING "), "arm refused")
        deadline = time.monotonic() + 100
        while True:
            state, count, ack, tick = probe(r, "status").split()
            if state != "RUNNING":
                break
            check(time.monotonic() < deadline, "preflight START deadline")
            time.sleep(.25)
        check((state, count, ack, tick) == ("PREFLIGHT_HELD", "2", "0", "1200"), "unexpected START state")
        for x in range(4):
            for z in range(2):
                age = 6 if (x, z) == (3, 1) else 7
                r.require(f"execute if block {x} 64 {z} minecraft:wheat[age={age}]", "test passed")
                r.require(f"execute if block {x} 63 {z} minecraft:farmland[moisture=7]", "test passed")
        boot.end(r)
    with scenario.open_scheduler(FILES["journal"], key[3]) as owner:
        check(owner.pending is None and not owner.receipts and owner.cursor == -1, "held START advanced journal")
    return dict(status="passed", disposition=state, tick=int(tick), world=key[3], surviving_plots=8)


def trial(out, password, scenario, key):
    slot, _, run_id, world, context = key
    if slot == "sham-preflight":
        return preflight_trial(out, password, scenario, key)
    receiver = out / "receiver"
    receiver.mkdir()
    cut = slot.split("-")[-1]
    boundary = 3 if slot.startswith("sham-start") else 7
    timeline = {t.tick: replace(t, transition_id=f"{world}:{run_id}:{t.transition_id}")
                for t in scenario.schedule.timeline}
    index = 0
    previous = "genesis"
    with server(out, "observe", "inspect", password) as (boot, r):
        pid = int(native(r, "inspect", "READY")[1])
        vanilla(r)
        registry.record(out/"owner.sqlite", "begin-attempt", *key)
        check(probe(r,"arm").startswith("RUNNING "), "arm refused")
        deadline = time.monotonic()+120
        while index < 14:
            state,count,*_ = probe(r,"status").split()
            check(state in ("RUNNING","AWAITING_ACK") and time.monotonic()<deadline,"missed native acquisition: "+state)
            if index >= int(count):
                time.sleep(.1)
                continue
            raw = probe(r,f"record {index}").encode()
            transition = timeline.get(TICKS[index//2])
            digest = verify(raw,index,previous,slot,world,run_id,context,transition.transition_id if transition else None)
            if index == boundary and cut=="capture": break
            persist(receiver/f"{index:02}.json",raw)
            if index == boundary and cut=="receipt": break
            check(probe(r,"ack "+digest)==f"ACK {index+1}","missing ACK")
            if index == boundary and cut=="ack": break
            previous=digest
            index+=1
        if cut=="nominal":
            check(probe(r,"status").startswith("COMPLETE 14 14 "), "incomplete sham")
        boot.end(r,None if cut=="nominal" else pid)
    journal=FILES["journal"]
    shutil.copyfile(journal,out/"interrupted.journal")
    with scenario.open_scheduler(journal,world) as owner:
        receipts_before=len(owner.receipts)
        expected=2 if cut=="nominal" else int(boundary==7)+int(cut=="ack")
        check(receipts_before==expected,"unexpected prior settlement")
        if cut in ("receipt","capture"):
            held=owner.pending
            target=timeline[TICKS[boundary//2]]
            check(held and held.recovery_required and not held.executable and held.transition==target,"lost held intent")
            if cut=="receipt":
                # Replay the entire externally retained chain before explicit reconciliation.
                last="genesis"
                for i in range(boundary+1):
                    tr=timeline.get(TICKS[i//2])
                    last=verify((receiver/f"{i:02}.json").read_bytes(),i,last,slot,world,run_id,context,
                                tr.transition_id if tr else None)
                check(owner.reconcile(target.transition_id,"APPLIED",last,target.tick),"reconciliation failed")
                check(not owner.reconcile(target.transition_id,"APPLIED",last,target.tick),"duplicate receipt")
            else:
                check(not (receiver/f"{boundary:02}.json").exists(),"unexpected durable evidence")
        else:
            check(owner.pending is None,"unexpected pending transition")
        for receipt in owner.receipts:
            tr=timeline[scenario.schedule.timeline[receipt.index].tick]
            idx=3 if tr.phase=="start" else 7
            check(receipt.transition_id==tr.transition_id and receipt.effect_tick==tr.tick
                  and receipt.evidence_id==sha256((receiver/f"{idx:02}.json").read_bytes()).hexdigest(),"foreign receipt")
        settled=len(owner.receipts)
    with server(out,"cold-reopen","inspect",password) as (boot,r):
        check(probe(r,"arm").startswith("REFUSED"),"advanced journal admitted")
        vanilla(r)
        boot.end(r)
    with scenario.open_scheduler(journal,world) as owner:
        check(len(owner.receipts)==settled and (owner.pending is not None)==(cut=="capture"),"reopen changed outcome")
    shutil.copyfile(journal,out/"final.journal")
    return dict(status="passed",world=world,previous_receipts=receipts_before,final_receipts=settled,held=cut=="capture")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("slot",choices=CASES)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    run(args.slot,args.output.resolve(),CASES,trial)
