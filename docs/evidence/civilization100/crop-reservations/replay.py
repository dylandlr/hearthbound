"""Independent auditor for the four CF-10 native reservation slots."""
import argparse
import ast
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SLOTS = ("sham-reservation", "sham-reservation-cut", "sham-reservation-end-cut", "reservation-no-event")
PLOTS = {(x,64,z) for x in range(4) for z in range(2)}
TIMES = (1199,1200,1201,1240,1241,1260,1261)

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(raw):
    return sha256(raw).hexdigest()

def logrows(raw):
    rows = []
    for line in raw.decode().splitlines():
        if line.startswith("MULTI_CITIZEN_RCON "):
            command, response = line.split(" command=",1)[1].split(" response=",1)
            rows.append((ast.literal_eval(command), ast.literal_eval(response).strip()))
    return rows

def verify_native_world(read, prefix, world, context, run):
    from run_colony_reliability_trial import NbtReader
    parse=lambda name:NbtReader(gzip.decompress(read(prefix+"/"+name))).root()
    need(parse("hearthbound_world_identity_v1.dat")["data"]["worldUuid"]==world,"saved native identity")
    need(parse("level.dat")["Data"]["WorldGenSettings"]["seed"]==23001,"saved seed")
    need(parse("hearthbound_cf07_v1.dat")["data"]==dict(world=world,run=run,digest=context,state="READY"),"saved READY marker")

def verify_enrollment(read, result, slot, source, checkout, tmp):
    from event_scenarios import Scenario
    from test_event_scheduler_crop_context import oracle
    cohort_bytes = read("cohort.json")
    cohort = json.loads(cohort_bytes)
    need(cohort["source"]==source and set(cohort["slots"])==set(SLOTS) and len(cohort["slots"])==len(SLOTS),"cohort source or slots")
    scenarios={}
    for name in SLOTS:
        sc=Scenario.from_manifest(read("manifests/"+name))
        need(sc.trial_id==name and sc.seed==23001 and sc.mode==("sham" if name.startswith("sham-") else "no_event"),"foreign scenario")
        need(cohort["manifests"][name]==sc.manifest_digest,"manifest identity")
        need(len(sc.choices)==1 and {(p.x,p.y,p.z) for p in sc.choices[0].targets}==PLOTS,"candidate scope")
        scenarios[name]=sc
    sc=scenarios[slot]
    binding=read("binding").decode().splitlines()
    need(len(binding)==7 and binding[0]==result["world"] and binding[1]==digest(cohort_bytes),"binding")
    need(binding[2]==sc.config.digest and binding[5]==digest((checkout/"scripts/run_crop_reservations.py").read_bytes()),"bound measurement source and fixture")
    world, context=binding[0],binding[-1]
    canonical,subset=oracle(sc,world,binding[1:-1])
    need(len(subset)==4 and canonical==read("ready/cf07-context") and digest(canonical)==context,"context and ranked subset")
    verify_native_world(read,"ready",world,context,sc.journal_run_id)
    dbfile=tmp/"owner.sqlite"
    dbfile.write_bytes(read("owner.sqlite"))
    with sqlite3.connect(dbfile.as_uri()+"?mode=ro",uri=True) as db:
        entries=db.execute("select trial,cohort,run,world,context,attempted from slots order by trial").fetchall()
    expected=[(name,binding[1],scenarios[name].journal_run_id,world if name==slot else None,context if name==slot else None,int(name==slot)) for name in sorted(SLOTS)]
    need(entries==expected,"prospective custodian enrollment or attempts")
    return sc,world,context

def audit(args, slot, inventory):
    a,=[a for a in inventory if a["name"]=="reservation-"+slot]
    file=args.archives/(slot+".zip")
    sha=digest(file.read_bytes())
    need(file.stat().st_size==a["size_in_bytes"] and a["digest"]=="sha256:"+sha,"artifact identity")
    info=dict(slot=slot,artifact=a["id"],sha256=sha,bytes=file.stat().st_size)
    with ZipFile(file) as z, TemporaryDirectory() as tmp:
        need(len(z.namelist())==len(set(z.namelist())),"duplicate archive members")
        plan,=[n for n in z.namelist() if n.endswith("plan/slot.txt")]
        need(z.read(plan).decode().split()==[args.source,args.run,args.attempt,slot],"workflow declaration")
        read=lambda name:z.read("reservation-evidence/"+name)
        if "reservation-evidence/result.json" not in z.namelist():
            preflight,=[n for n in z.namelist() if n.endswith("/preflight.json")]
            build=json.loads(z.read(preflight))
            need(build["source_commit"]==args.source,"build identity")
            return dict(**info,status="unrun",build=build["status"])
        r=json.loads(read("result.json"))
        need([r.get(k) for k in ("slot","source","run_id","attempt")]==[slot,args.source,args.run,args.attempt],"native result identity")
        if r.get("status")!="passed":
            return dict(**info,status="failed",error=r.get("error"),world=r.get("world"))
        tmp=Path(tmp)
        sc,world,context=verify_enrollment(read,r,slot,args.source,args.checkout,tmp)
        return audit_claims(args,info,z,read,tmp,sc,world,context)

def audit_claims(args, info, z, read, tmp, sc, world, context):
    slot=info["slot"]
    sham=sc.mode=="sham"
    cut=slot=="sham-reservation-cut"
    end_cut=slot=="sham-reservation-end-cut"
    terminal="ACTIVE" if cut or end_cut else ("ENDED" if sham else "FIXTURE")
    stages={"ready-before":"FIXTURE","ready-after":"FIXTURE",
            "start-before":"ACTIVE" if sham else "FIXTURE","start-after":"ACTIVE" if sham else "FIXTURE",
            "terminal-before":terminal,"terminal-after":terminal,
            "cold-before":terminal,"cold-after":terminal,"final":terminal}
    if sham and not cut:
        stages["end-pending"]="ACTIVE"
    calls=logrows(z.read("reservation-rcon.log"))
    evidence={}
    num=4 if cut else (8 if end_cut else 14)
    timeline={tr.tick:tr for tr in sc.schedule.timeline}
    chain="genesis"
    for i in range(num):
        raw=read(f"receiver/{i:02}.json")
        row=json.loads(raw)
        need(("hb-tick record "+str(i),"CFT "+raw.decode()) in calls,"receiver/console mismatch")
        tick=TIMES[i//2]
        need((row["tick"],row["phase"],row["sequence"],row["previous"])==(tick,("before","after")[i%2],i,chain),"capture chain")
        need((row["world"],row["run"],row["context"],row["slot"])==(world,sc.journal_run_id,context,slot),"native row identity")
        expected=[f"{x},{zz},minecraft:wheat,7,minecraft:farmland,7" for x in range(4) for zz in range(2)]
        need(row["plots"]==expected and row["chest"]==["0,minecraft:stone,3"] and row["items"]==[],"native scene")
        tr=timeline.get(tick)
        need(row.get("transition")== (f"{world}:{sc.journal_run_id}:{tr.transition_id}" if tr else None),"foreign transition")
        chain=digest(raw)
        if i%2:
            evidence[tick]=chain
    acknowledgements=[(k,v) for k,v in calls if k.startswith("hb-tick ack ")]
    want=[]
    for i in range(num):
        if cut and i==3:
            break
        v="CFT END_ACK_HELD" if end_cut and i==7 else f"CFT ACK {i+1}"
        want.append(("hb-tick ack "+digest(read(f"receiver/{i:02}.json")),v))
    need(acknowledgements==want,"ACK sequence or digest")
    need(len([1 for c,r in calls if c.startswith("hb-tick record ")])==num,"unexpected record count")
    data={}
    replay={}
    for stage,state in stages.items():
        parts={k:read("proof/"+stage+"/"+k) for k in ("reservations","marker","sidecar","journal")}
        data[stage]=parts
        need(parts["sidecar"]==read("ready/cf07-context") and parts["marker"]==read("ready/hearthbound_cf07_v1.dat"),"enclosing fixture changed")
        check_record(parts["reservations"],sc,world,context,state)
        if state=="ENDED":
            fields=parts["reservations"].decode().splitlines()[-1].split("\t")
            need(fields[2:4]==[evidence[1200],evidence[1240]],"END ledger witness hashes disagree with native receiver")
        path=tmp/(stage+".journal")
        path.write_bytes(parts["journal"])
        before=0 if stage.startswith("ready") or not sham else (0 if stage.startswith("start") or cut else (1 if stage=="end-pending" else 2))
        pending=sham and (stage.startswith("start") or stage=="end-pending" or cut and not stage.startswith("ready"))
        with sc.open_scheduler(path,world) as journal:
            need(len(journal.receipts)==before,"unexpected settlement count at "+stage)
            for rc in journal.receipts:
                tr=timeline[rc.effect_tick]
                need(rc.transition_id==f"{world}:{sc.journal_run_id}:{tr.transition_id}" and rc.evidence_id==evidence[rc.effect_tick] and rc.outcome=="APPLIED","settlement evidence")
            need(bool(journal.pending)==pending,"unexpected pending stage "+stage)
            if pending:
                tr=timeline[1240 if stage=="end-pending" else 1200]
                need(journal.pending.recovery_required and not journal.pending.executable and journal.pending.transition.transition_id==f"{world}:{sc.journal_run_id}:{tr.transition_id}","uncertain transition became executable")
        replay[stage]=dict(owner=state,settled=before,held=pending,claim_sha256=digest(parts["reservations"]))
    for phase in ("ready","start","terminal","cold"):
        need(data[phase+"-before"]==data[phase+"-after"],"challenger changed "+phase)
    need(data["terminal-before"]==data["cold-before"]==data["final"],"cold reopen changed bytes")
    if not sham:
        need(all(parts==data["ready-before"] for parts in data.values()),"no-event wrote a transition")
    if sham and not cut and not end_cut:
        need(("hb-tick foreign-release","CFT REFUSED_ACTIVE "+digest(data["end-pending"]["reservations"])) in calls,
             "foreign-END refusal on the same authenticated active bytes")
    if cut or end_cut:
        need(any(c=="hb-tick arm" and r.startswith("CFT REFUSED") for c,r in calls),"held rearm")
    statuses=[r for c,r in calls if c=="hb-cf07 reservation-status"]
    observations=[re.fullmatch(r"CF07 OWNER ([0-9a-f]{64}) (FIXTURE|ACTIVE|ENDED) (\d+) pid=(\d+)",v) for v in statuses]
    need(all(observations) and all(m[1]==context and m[3]=="8" for m in observations),"owner status binding")
    observed_states = [m[2] for m in observations]
    active_state = "ACTIVE" if sham else "FIXTURE"
    wanted_states = ["FIXTURE"]*2+[active_state]*2+(["ACTIVE"] if sham and not cut else [])+[terminal]*4
    need(observed_states==wanted_states,"ownership status sequence")
    need(len({m[4] for m in observations})==2 and observations[0][4]!=observations[-1][4],"independent cold process")
    def conflicts(command, count):
        replies=[v for k,v in calls if k=="hb-cf07 reservation-foreign"+command]
        need(len(replies)==count and all(re.fullmatch(r"CF07 CONFLICT pid=\d+",v) for v in replies),"foreign probe "+command)
    conflicts("",4)
    conflicts("-acquire",int(sham))
    conflicts("-release",4 if sham else 0)
    return dict(**info,status="verified",world=world,context=context,terminal=terminal,cohort=digest(read("cohort.json")),receiver_count=num,proof=replay)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout",type=Path);p.add_argument("archives",type=Path)
    p.add_argument("source");p.add_argument("run");p.add_argument("attempt");p.add_argument("output",type=Path)
    args=p.parse_args()
    need(subprocess.check_output(["git","rev-parse","HEAD"],cwd=args.checkout,text=True).strip()==args.source,"wrong checkout")
    sys.path.insert(0,str((args.checkout/"scripts").resolve()))
    metadata=json.loads((args.archives/"inventory.json").read_text())
    rows=[]
    for slot in SLOTS:
        try: rows.append(audit(args,slot,metadata))
        except Exception as e: rows.append(dict(slot=slot,status="unverified",error=repr(e)))
    verified=[r for r in rows if r["status"]=="verified"]
    ok=len(verified)==len(SLOTS) and len({r["world"] for r in verified})==len(SLOTS) and len({r["cohort"] for r in verified})==1
    args.output.write_text(json.dumps(dict(source=args.source,run=args.run,attempt=args.attempt,all_verified=ok,slots=rows),indent=2)+"\n")
    print(len(verified),"of",len(rows),"verified",[(r["slot"],r["status"],r.get("error","")) for r in rows if r not in verified])
    return 0 if ok else 1

def check_record(raw,scenario,world,context,state):
    lines = raw.decode("ascii").splitlines(keepends=True)
    count = ("FIXTURE","ACTIVE","ENDED").index(state)+1
    need(len(lines)==count, "reservation has extra/missing transitions")
    prefix=b""
    for i,line in enumerate(lines):
        need(line.endswith("\n") and not line.endswith("\r\n"),"noncanonical reservation row")
        payload, checksum=line[:-1].rsplit("\t",1)
        need(checksum==digest(prefix+payload.encode("ascii")),"reservation hash chain")
        tokens=payload.split("\t")
        if i==0:
            need(tokens==["FIXTURE","v1",world,scenario.journal_run_id,context,scenario.manifest_digest,scenario.mode],"fixture ownership identity")
        else:
            transition=scenario.schedule.timeline[i-1]
            uid=f"{world}:{scenario.journal_run_id}:{transition.transition_id}"
            if i==1:
                need(tokens==["ACTIVE",uid],"START ownership identity")
            else:
                need(len(tokens)==4 and tokens[:2]==["ENDED",uid],"END ownership identity")
        prefix+=line.encode("ascii")

if __name__=="__main__":
    raise SystemExit(main())
