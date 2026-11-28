"""Replay CF-11/16/21 artifacts at a specified workflow identity. Run with an exact implementation checkout."""
import argparse
import ast
import copy
import errno
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

TIMES = [1199,1200,1201,1240,1241,1260,1261]
# Independently specified terminal condition, captured, persisted and acknowledged.
EXPECTED = dict(nominal=("COMPLETE",14,14,14), duplicate=("DUPLICATE",3,3,0), backward=("BACKWARD",3,3,0))
EXPECTED.update({"miss-start":("MISSED",2,2,0), "miss-end":("MISSED",6,6,0),
                 "late-arm":("LATE_ARM",0,0,0), "receiver-failure":("RECEIVER_FAILED",14,2,2),
                 "lost-ack":("AWAITING_ACK",14,14,13)})
sha = lambda data: hashlib.sha256(data).hexdigest()


def check(value, meaning):
    if not value:
        raise ValueError(meaning)


def parse_log(data):
    rows = []
    for line in data.decode().splitlines():
        if line.startswith("MULTI_CITIZEN_RCON "):
            command, reply = line.partition(" command=")[2].split(" response=", 1)
            rows.append((ast.literal_eval(command), ast.literal_eval(reply).strip()))
    return rows


def audit(args, slot, inventory, seen):
    from event_scenarios import Scenario
    from run_colony_reliability_trial import NbtReader
    from crop_tick_evidence import verify
    artifact, = [a for a in inventory if a["name"] == "tick-" + slot]
    raw = (args.archives / (slot + ".zip")).read_bytes()
    check(len(raw) == artifact["size_in_bytes"] and "sha256:"+sha(raw) == artifact["digest"], "ZIP identity")
    info = dict(slot=slot, artifact_id=artifact["id"], archive_sha256=sha(raw), archive_bytes=len(raw))
    with zipfile.ZipFile(io.BytesIO(raw)) as z, tempfile.TemporaryDirectory() as tmp:
        names = z.namelist()
        check(len(names) == len(set(names)), "duplicate ZIP paths")
        check(z.read("tick-plan/slot.txt").decode().split() == [args.sha,args.run,args.attempt,slot], "plan")
        read = lambda name: z.read("tick-evidence/"+name)
        result = json.loads(read("result.json"))
        check((result["source"],result["run_id"],result["attempt"],result["slot"],result["status"]) ==
              (args.sha,args.run,args.attempt,slot,"passed"), "result provenance or failure: "+str(result.get("error")))
        cohort = read("cohort.json")
        declaration = json.loads(cohort)
        check(declaration["source"]==args.sha and declaration["slots"]=={k:list(v) for k,v in EXPECTED.items()}, "slots")
        ids = {}
        for name in EXPECTED:
            s = Scenario.from_manifest(read("manifests/"+name))
            check((s.mode,s.seed,s.trial_id,len(s.schedule.events))==("no_event",23001,name,0),"scenario")
            check(s.manifest_digest == declaration["manifests"][name],"manifest")
            ids[name]=s.journal_run_id
        scenario = Scenario.from_manifest(read("manifests/"+slot))
        parts = read("binding").decode().splitlines()
        world, context = parts[0],parts[-1]
        check(len(parts)==7 and parts[1]==sha(cohort) and parts[2]==sha((args.checkout/"tests/fixtures/crop_context/eight-plots.config").read_bytes())
              and parts[5]==sha((args.checkout/"scripts/run_crop_tick_witness.py").read_bytes()),"resource binding")
        check(world==result["world"] and world not in seen,"world UUID")
        tmp = Path(tmp)
        dbpath = tmp/"owner.sqlite"
        dbpath.write_bytes(read("owner.sqlite"))
        with sqlite3.connect(dbpath.as_uri()+"?mode=ro",uri=True) as db:
            regs=db.execute("select trial,cohort,run,world,context,attempted from slots").fetchall()
        check(len(regs)==len(EXPECTED) and {r[0] for r in regs}==set(EXPECTED),"registry slots")
        for name,ch,run,uid,ctx,claimed in regs:
            check((ch,run,uid,ctx,claimed)==(sha(cohort),ids[name],world if name==slot else None,
                  context if name==slot else None,int(name==slot)), "registry contents")
        persisted = []
        for directory in ("ready","final"):
            root=lambda f: read(directory+"/"+f)
            def nbt(f):
                return NbtReader(gzip.decompress(root(f))).root()
            check(nbt("level.dat")["Data"]["WorldGenSettings"]["seed"]==23001,"saved seed")
            check(nbt("hearthbound_world_identity_v1.dat")["data"]["worldUuid"]==world,"saved UUID")
            marker=root("hearthbound_cf07_v1.dat")
            check(nbt("hearthbound_cf07_v1.dat")["data"] == dict(world=world,run=ids[slot],digest=context,state="READY"),"READY")
            side, journal = root("cf07-context"),root("cf07-journal")
            check(sha(side)==context,"sidecar")
            jp=tmp/(directory+".journal")
            jp.write_bytes(journal)
            with scenario.open_scheduler(jp, world) as scheduler:
                check((scheduler.cursor,scheduler.next_index,scheduler.pending)==(-1,0,None),"journal advanced")
            persisted.append((marker,side,journal))
        check(persisted[0]==persisted[1],"cold publication changed")
        rc=parse_log(z.read("tick-rcon.log"))
        cm=lambda cmd: [reply for k,reply in rc if k==cmd]
        arms=cm("hb-tick arm")
        check(len(arms)==2 and arms[-1]=="CFT REFUSED","one arm")
        arm_state,tick=arms[0].removeprefix("CFT ").split()
        check((arm_state=="LATE_ARM" and int(tick)>1000) if slot=="late-arm" else
              (arm_state=="RUNNING" and int(tick)<=1000),"setup cutoff")
        want,captured,stored,acks=EXPECTED[slot]
        states=cm("hb-tick status")
        term,n,a,observed=states[-1].removeprefix("CFT ").split()
        check((term,int(n),int(a))==(want,captured,acks),"terminal RCON state")
        check((result["disposition"],result["captured"],result["durable"],result["acked"])==EXPECTED[slot],"result counts")
        check(slot!="miss-start" or int(observed)==1201,"missed START")
        check(slot!="miss-end" or int(observed)==1241,"missed END")
        check(slot!="receiver-failure" or (result["write_errno"]==errno.ENOSPC and cm("hb-tick receiver-failed")==["CFT RECEIVER_FAILED"]),"actual receiver error")
        for x in range(4):
            for zz in range(2):
                for y, block in ((63,"farmland[moisture=7]"),(64,"wheat[age=7]")):
                    replies=cm(f"execute if block {x} {y} {zz} minecraft:{block}")
                    check(len(replies)>=3 and all("test passed" in v.lower() for v in replies),"native plot check")
        for command in ('execute if data block 5 64 3 Items[{Slot:0b,id:"minecraft:stone",Count:3b}]',
                        'execute unless entity @e[type=item,x=-3,y=61,z=-3,dx=9,dy=7,dz=7]'):
            replies=cm(command)
            check(len(replies)==3 and all("test passed" in v.lower() for v in replies),"vanilla custody probes")
        files={v for v in names if re.fullmatch(r'tick-evidence/receiver/\d+\.json',v)}
        check(files=={f"tick-evidence/receiver/{i:02d}.json" for i in range(stored)},"durable prefix")
        previous="genesis"
        orders=set()
        digests=[]
        for i in range(stored):
            data=read(f"receiver/{i:02d}.json")
            row=json.loads(data)
            check(cm(f"hb-tick record {i}")==["CFT "+data.decode()],"raw bytes differ from native response")
            check((row["tick"],row["phase"],row["sequence"],row["previous"]) ==
                  (TIMES[i//2],("before","after")[i%2],i,previous),"chronology")
            check((row["world"],row["dimension"],row["context"],row["run"],row["slot"]) ==
                  (world,"minecraft:overworld",context,ids[slot],slot),"record identity")
            check(row["plots"]==[f"{x},{zz},minecraft:wheat,7,minecraft:farmland,7" for x in range(4) for zz in range(2)]
                  and row["items"]==[] and row["chest"]==["0,minecraft:stone,3"],"native state")
            order=row["order"].split(",")
            if i%2:
                check(order[0]=="highest" and order[-1]=="lowest" and sorted(order[1:-1])==["communication","perception-watch"],"native hook order")
                orders.add(row["order"])
            else:
                check(order==["highest"],"initial hook order")
            previous=sha(data)
            digests.append(previous)
        accepted=[(k,v) for k,v in rc if k.startswith("hb-tick ack ") and v.startswith("CFT ACK ")]
        check(accepted==[(f"hb-tick ack {d}",f"CFT ACK {i+1}") for i,d in enumerate(digests[:acks])],"ACK not tied to stored bytes")
        check(slot!="lost-ack" or len(digests)==14 and not cm("hb-tick ack "+digests[-1]),"withheld final acknowledgement")
        negatives=[]
        if slot=="nominal":
            data=read("receiver/01.json")
            original=json.loads(data)
            chain=sha(read("receiver/00.json"))
            check(verify(data,1,chain,slot,world,ids[slot],context)==sha(data),"positive verifier")
            alternative = {"world":"00000000-0000-4000-8000-000000000000","tick":1200,"dimension":"minecraft:the_nether",
                           "plots":original["plots"][:-1]+["3,1,minecraft:air,-1,minecraft:farmland,7"],
                           "support":original["plots"][:-1]+["3,1,minecraft:wheat,7,minecraft:dirt,-1"],
                           "items":["11111111-0000-4000-8000-000000000000,minecraft:wheat,1,0,64,0"],
                           "chest":["0,minecraft:stone,4"],"order":"lowest,highest","previous":"0"*64,"sequence":0,"phase":"before"}
            for field,value in alternative.items():
                bad=copy.deepcopy(original)
                bad["plots" if field=="support" else field]=value
                try:
                    verify(json.dumps(bad).encode(),1,chain,slot,world,ids[slot],context)
                except ValueError:
                    negatives.append(field)
                else:
                    raise ValueError("accepted altered native evidence: "+field)
            try:
                verify(data[:-1],1,chain,slot,world,ids[slot],context)
            except ValueError:
                negatives.append("truncated")
            else:
                raise ValueError("accepted truncated native evidence")
        seen.add(world)
        return dict(**info,status="verified",cohort=sha(cohort),world=world,disposition=term,captured=captured,
                    durable=stored,acknowledged=acks,armed_at=int(tick),hook_orders=sorted(orders),rejected_edits=negatives)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("checkout","archives"): p.add_argument(k,type=Path)
    for k in ("sha","run","attempt"): p.add_argument(k)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    check(subprocess.check_output(["git","rev-parse","HEAD"],cwd=args.checkout,text=True).strip()==args.sha,"wrong checkout")
    sys.path.insert(0,str(args.checkout.resolve()/"scripts"))
    inventory=json.loads((args.archives/"inventory.json").read_text())
    rows=[]; seen=set()
    for slot in EXPECTED:
        try:
            rows.append(audit(args,slot,inventory,seen))
        except Exception as exc:
            rows.append(dict(slot=slot,status="unverified",error=repr(exc)))
    valid=sum(r["status"]=="verified" for r in rows)
    ok=valid==len(EXPECTED) and len({r.get("cohort") for r in rows})==1
    args.output.write_text(json.dumps(dict(source=args.sha,run_id=args.run,attempt=args.attempt,
                                          planned=len(rows),verified=valid,all_verified=ok,slots=rows),indent=2)+"\n")
    print(valid,"of",len(rows),"slots verified")
    return 0 if ok else 1


if __name__=="__main__":
    raise SystemExit(main())
