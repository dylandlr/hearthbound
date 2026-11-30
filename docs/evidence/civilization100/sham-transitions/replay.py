"""Audit one source-pinned Forge sham cohort using downloaded GitHub archives."""
from dataclasses import replace
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import zipfile

def check(ok, msg):
    if not ok: raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def audit(slot, artifact, args):
    from event_scenarios import Scenario
    from crop_tick_evidence import verify, TICKS
    from run_colony_reliability_trial import NbtReader
    import gzip
    raw=(args.archives/(slot+".zip")).read_bytes()
    check(artifact["size_in_bytes"]==len(raw) and artifact["digest"]=="sha256:"+sha(raw),"artifact identity")
    with zipfile.ZipFile(io.BytesIO(raw)) as z, tempfile.TemporaryDirectory() as tmp:
        check(z.read("tick-plan/slot.txt").decode().split()==[args.source,args.run,args.attempt,slot],"plan")
        read=lambda name:z.read("sham-evidence/"+name)
        result=json.loads(read("result.json"))
        check(result["status"]=="passed",str(result))
        check((result["source"],result["run_id"],result["attempt"],result["slot"])==(args.source,args.run,args.attempt,slot),"runner identity")
        scenario=Scenario.from_manifest(read("manifests/"+slot))
        world=result["world"]
        uid,cohort,_,_,_,_,context=read("binding").decode().splitlines()
        check(uid==world and sha(read("cohort.json"))==cohort and sha(read("ready/cf07-context"))==context,"enrollment")
        check(NbtReader(gzip.decompress(read("ready/hearthbound_world_identity_v1.dat"))).root()["data"]["worldUuid"]==world,"saved UUID")
        check(scenario.mode=="sham" and scenario.trial_id==slot and len(scenario.schedule.timeline)==2,"sham plan")
        root=Path(tmp)
        (root/"db").write_bytes(read("owner.sqlite"))
        with sqlite3.connect((root/"db").as_uri()+"?mode=ro",uri=True) as db:
            check(db.execute("select trial,run,world,context,attempted from slots where world is not null").fetchall()
                  == [(slot,scenario.journal_run_id,world,context,1)],"owner history")
        cut=slot.split("-")[-1]
        index=3 if slot.startswith("sham-start") else 7
        durable=14 if cut=="nominal" else index+(cut!="capture")
        digest="genesis"
        digests=[]
        check(len([p for p in z.namelist() if p.startswith("sham-evidence/receiver/") and p.endswith(".json")])==durable,"durable prefix")
        transitions={t.tick:replace(t,transition_id=f"{world}:{scenario.journal_run_id}:{t.transition_id}") for t in scenario.schedule.timeline}
        transcript=z.read("tick-rcon.log").decode().splitlines()
        calls=[]
        for line in transcript:
            if line.startswith("MULTI_CITIZEN_RCON "):
                c,r=line.split(" command=",1)[1].split(" response=",1)
                calls.append((ast.literal_eval(c),ast.literal_eval(r).strip()))
        for i in range(durable):
            row=read(f"receiver/{i:02}.json")
            t=transitions.get(TICKS[i//2])
            check((f"hb-tick record {i}","CFT "+row.decode()) in calls,"native record")
            digest=verify(row,i,digest,slot,world,scenario.journal_run_id,context,t.transition_id if t else None)
            digests.append(digest)
        rejected=[]
        if slot=="sham-nominal":
            # Keep the scheduler journal fixed and vary only the receiver evidence.
            for i in (3,7):
                row=json.loads(read(f"receiver/{i:02}.json"))
                tr=transitions[TICKS[i//2]]
                for field,value in (("transition",transitions[1240 if i==3 else 1200].transition_id),
                                    ("previous","0"*64),("tick",tr.tick+1),("chest",[])):
                    altered={**row,field:value}
                    try:
                        verify(json.dumps(altered).encode(),i,digests[i-1],slot,world,scenario.journal_run_id,context,tr.transition_id)
                    except ValueError:
                        rejected.append([tr.phase,field])
                    else:
                        raise ValueError("altered receipt admissible")
        observed=[]
        for stage in ("interrupted","final"):
            p=root/(stage+".journal")
            p.write_bytes(read(p.name))
            with scenario.open_scheduler(p,world) as owner:
                prior=2 if cut=="nominal" else int(index==7)+int(cut=="ack")
                want=prior+int(stage=="final" and cut=="receipt")
                check(len(owner.receipts)==want,"settlements")
                for r in owner.receipts:
                    t=transitions[scenario.schedule.timeline[r.index].tick]
                    i=3 if t.phase=="start" else 7
                    check((r.transition_id,r.effect_tick,r.evidence_id,r.outcome)==(t.transition_id,t.tick,digests[i],"APPLIED"),"receipt binding")
                    mode="RECONCILE" if cut=="receipt" and stage=="final" and i==index else "ACK"
                    check(r.mode==mode,"wrong settlement method")
                held=owner.pending
                pending=cut=="capture" or (stage=="interrupted" and cut=="receipt")
                check(bool(held)==pending,"pending state")
                if held: check(held.recovery_required and not held.executable and held.transition==transitions[TICKS[index//2]],"pending identity")
                observed.append(dict(settled=want,held=pending))
        refusal=[i for i,(c,r) in enumerate(calls) if c=="hb-tick arm" and r.startswith("CFT REFUSED")]
        check(len(refusal)==1,"cold rearm rejection")
        cold=calls[refusal[0]+1:]
        for x in range(4):
            for zz in range(2):
                for y,block in ((63,"farmland[moisture=7]"),(64,"wheat[age=7]")):
                    check(any(c==f"execute if block {x} {y} {zz} minecraft:{block}" and "test passed" in r.lower() for c,r in cold),"cold crop")
        for snippet in ("execute if data block 5 64 3 Items","execute unless entity @e[type=item"):
            check(any(c.startswith(snippet) and "test passed" in r.lower() for c,r in cold),"cold inventory")
        return dict(slot=slot,world=world,artifact=artifact["id"],sha256=sha(raw),durable=durable,interrupted=observed[0],final=observed[1],rejected_edits=rejected,verified=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout",type=Path); p.add_argument("archives",type=Path)
    for name in ("source","run","attempt"): p.add_argument(name)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    sys.path.insert(0,str(args.checkout.resolve()/"scripts"))
    slots=["sham-nominal"]+[f"sham-{phase}-{cut}" for phase in ("start","end") for cut in ("capture","receipt","ack")]
    artifacts=json.loads((args.archives/"inventory.json").read_text())
    rows=[]
    for slot in slots:
        try:
            artifact,=[x for x in artifacts if x["name"]=="sham-"+slot]
            rows.append(audit(slot,artifact,args))
        except Exception as e:
            rows.append(dict(slot=slot,verified=False,error=repr(e)))
    ok=all(r["verified"] for r in rows) and len({r.get("world") for r in rows})==len(slots)
    args.output.write_text(json.dumps(dict(source=args.source,run=args.run,attempt=args.attempt,all_verified=ok,slots=rows),indent=2)+"\n")
    print(sum(r["verified"] for r in rows),"of",len(slots),"verified")
    sys.exit(0 if ok else 1)
