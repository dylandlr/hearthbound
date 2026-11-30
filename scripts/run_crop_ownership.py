"""Run or independently replay one preregistered native crop-ownership world.

The 24 slots cover all 19 contract cases, including each named corruption/cut
variant. Every execution begins from a fresh world; failed/unstarted slots remain.
"""
import argparse
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time

from crop_ownership_protocol import (ACTOR, CASES, COMMAND, END_OFFSET, PREFIX, PROTOCOL,
                                     SCHEMA, SEED, SLOTS, START_TICK, cold_load_commands, cold_ticket_commands, declared_cases, geometry)
from crop_ownership_evidence import check, read_json, sha
from run_cf07_native import ROOT, WORLD, INPUT, server
from run_colony_reliability_trial import world_evidence
from run_crop_worker_probe import wait_loaded
from rcon_private_communication_trial import MultipartRcon
from run_crop_tick_witness import persist
from run_crop_treatment import inputs

OWNERSHIP = WORLD / "crop-ownership-v1"
MARKER = WORLD / "data/hearthbound_crop_ownership_v1.dat"
CRASH = WORLD.parent / "ownership-crash.json"
LEDGER = OWNERSHIP / "crop-ownership-v1.log"
MATERIAL_BEFORE = {"ow-n04-worker-before-pickup", "ow-n05-worker-cargo", "ow-n07-disjoint",
                   "ow-n08-guard-alias", "ow-n14-crash-worker-cargo", "ow-n19-refusal-retry"}
MATERIAL_AFTER = {"ow-n06-event-first", "ow-n10-start-release", "ow-n16-foreign-release"}
CRASH_SLOTS = {s for s,c in CASES.items() if c.restart and not s.startswith("ow-n18-")}
RULES = {"doMobSpawning":"false", "doTileDrops":"true", "randomTickSpeed":"0",
         "mobGriefing":"false", "doDaylightCycle":"false", "doWeatherCycle":"false"}
TERMINAL = {"COMPLETE", "REFUSED", "QUARANTINED", "FENCED", "FAILED"}
MEASUREMENTS = ("run_crop_ownership.py", "crop_ownership_protocol.py", "crop_ownership_evidence.py",
                "run_cf07_native.py", "run_crop_worker_probe.py", "run_crop_treatment.py",
                "run_crop_tick_witness.py", "run_colony_reliability_trial.py",
                "rcon_private_communication_trial.py", "replay_crop_crash_boundary.py",
                "crop_treatment_evidence.py")


def save(path, value):
    path=Path(path);raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
    if path.exists():
        check(path.name in {"result.json","resources.json"} and not path.is_symlink(),"immutable evidence already exists")
        pending=path.with_name(path.name+".next")
        persist(pending,raw);os.replace(pending,path)
        descriptor=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(descriptor)
        finally:os.close(descriptor)
    else:
        persist(path,raw)


class RecordedRcon(MultipartRcon):
    def __init__(self,sock,transcript):
        super().__init__(sock);self.transcript=transcript;self.sequence=0

    def run(self,command):
        self.sequence+=1
        row=dict(sequence=self.sequence,command=command,response=None)
        try:
            row["response"]=self.stop_server() if command=="stop" else super().run(command)
            return row["response"]
        except Exception as exc:
            row["error"]=repr(exc)
            raise
        finally:
            self.transcript.write(json.dumps(row,sort_keys=True)+"\n")
            self.transcript.flush();os.fsync(self.transcript.fileno())


def plan(slot, source):
    return dict(protocol=PROTOCOL, source=source, slot=slot, seed=SEED, case=declared_cases()[slot],
                cohort=declared_cases(), geometry=geometry(slot), start_tick=START_TICK, end_offset=END_OFFSET,
                n19_start_rule="1200 + floorMod(20-floorMod(bindActorTick+1200-bindGameTick,20),20)",
                policy="authored", productive_kinds=["HARVEST_REPLANT"], read_only_kinds=["WAIT","OBSERVE"],
                worker_physics="ordinary-gravity",
                cold_chunk_tickets=cold_ticket_commands(slot) if CASES[slot].restart else [],
                cold_chunk_reads=cold_load_commands(slot) if CASES[slot].restart else [],
                cold_entity_rule="sole enrolled UUID from BIND; loaded before inspect",cold_readiness_seconds=30,
                cold_process_witness="unique-proc-java-cwd-starttime-plus-authenticated-rcon-list",
                other_material_kinds="fail-closed-before-pickup", retries=0,
                crash="actual-SIGKILL" if slot in CRASH_SLOTS else "none",
                restart=CASES[slot].restart, reenable_after_restart=False,
                rules=RULES, onset_retry=False, maximum_case_seconds=180)


def declare(slot, out, source):
    check(source is not None and len(source)==40, "independently supplied source required")
    out.mkdir(parents=True, exist_ok=False)
    save(out/"plan.json", plan(slot, source))
    save(out/"result.json", dict(slot=slot, source=source, status="not_started", world=None,
                               run_id=os.environ.get("GITHUB_RUN_ID"), attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),
                               plan_sha256=sha((out/"plan.json").read_bytes())))


def probe(r, operation, path=None):
    raw=r.run(COMMAND+" "+operation)
    check(raw.strip().startswith(PREFIX), "missing ownership native response: "+raw[:180])
    payload=raw.strip()[len(PREFIX):].encode()
    value=json.loads(payload, object_pairs_hook=__import__("crop_treatment_evidence").strict_object)
    if path is not None:
        persist(path,payload)
    check(value.get("schema")==SCHEMA and value.get("status")=="OK", "native ownership command refused: "+str(value))
    return value


def village(r, operation):
    return r.require("hearthbound-village "+operation, "VILLAGE_OK")


def position(p):
    return " ".join(str(v) for v in p)


def prepare_world():
    check(not WORLD.exists() and not INPUT.exists() and not CRASH.exists(), "refusing reused ownership world or inputs")
    WORLD.parent.mkdir(exist_ok=True)
    password=secrets.token_hex(24)
    props=(f"server-ip=127.0.0.1\nonline-mode=false\nlevel-name={WORLD.name}\nlevel-seed={SEED}\n"
           "level-type=minecraft:flat\nenable-rcon=true\nrcon.port=25575\n")
    with (WORLD.parent/"server.properties").open("x") as stream:
        stream.write(props+"rcon.password="+password+"\n")
    if not (WORLD.parent/"eula.txt").exists():
        (WORLD.parent/"eula.txt").write_text("eula=true\n")
    return props,password


def setup(r, slot):
    g=geometry(slot); x,y,z=g["district"]
    for rule,value in RULES.items():
        r.require(f"gamerule {rule} {value}",value)
    r.run("time set 6000"); r.run("weather clear")
    r.require(f"forceload add {x-1} {z-1} {x+44} {z+13}","force loaded")
    r.run("forceload add 2047 -1 2050 2")
    wait_loaded(r,x+42,y,z+5);wait_loaded(r,2048,64,0)
    r.run(f"fill {x-1} 63 {z-1} {x+44} 63 {z+13} minecraft:stone")
    r.run("fill 2046 63 -2 2052 63 3 minecraft:stone")
    blocks={"depot":"minecraft:chest","mill":"create:millstone","flour":"minecraft:chest",
            "water":"minecraft:chest","table":"minecraft:crafting_table","dough":"minecraft:chest",
            "furnace":"minecraft:furnace","pantry":"minecraft:chest","well":"minecraft:water[level=0]"}
    for name,block in blocks.items():
        r.require(f"setblock {position(g['nodes'][name])} {block}","changed the block")
    plots={tuple(p) for p in g["worker_crops"]+g["event_crops"]}
    for px,py,pz in sorted(plots):
        r.run(f"setblock {px} {py-1} {pz} minecraft:farmland[moisture=7]")
        r.run(f"setblock {px} {py} {pz} minecraft:wheat[age=7]")
    r.require(f"item replace block {position(g['nodes']['depot'])} container.0 with minecraft:wheat_seeds 4","replaced")
    village(r,"district "+position(g["district"]))
    village(r,"target 0");village(r,"policy authored")
    r.require(f"execute positioned {position(g['actor'])} run sable spawn","Sable spawned")
    r.require("tag @e[type=minecraft:villager,name=Sable,limit=1] add cf_ownership","added tag")
    r.run(f"data merge entity {ACTOR} {{Invulnerable:1b,PersistenceRequired:1b,NoGravity:0b}}")
    village(r,"enroll "+ACTOR)
    r.require(f"tp {ACTOR} {position(g['actor'])}","teleported")
    if slot == "ow-n09-foreign-entity":
        r.require("summon minecraft:villager 2048.5 64 0.5 {NoAI:1b,NoGravity:1b,Invulnerable:1b,Tags:[\"cf_foreign\"]}","summoned")
    for px,py,pz in sorted(plots):
        r.require(f"execute if block {px} {py} {pz} minecraft:wheat[age=7]","test passed")


def capture(r,out,name):
    return probe(r,"snapshot",out/"stages"/(name+".json"))


def export_records(r,out):
    status=probe(r,"status",out/"status.json")
    count=status.get("recordCount")
    check(type(count) is int and 0<=count<=4096,"native record count bound")
    for offset in range(count):
        row=probe(r,f"records {offset}",out/"records"/f"{offset:04d}.json")
        check(row.get("offset")==offset and row.get("next")==offset+1 and row.get("total")==count,
              "native record pagination changed")
    return count


def safe_copy(source,target):
    source=Path(source);target=Path(target)
    check(source.is_file() and not source.is_symlink() and source.resolve().is_relative_to(WORLD.resolve()),
          "saved evidence missing or outside fixture")
    target.parent.mkdir(parents=True,exist_ok=True)
    with source.open("rb") as src,target.open("xb") as dst:
        shutil.copyfileobj(src,dst);dst.flush();os.fsync(dst.fileno())


def native_process_identity():
    """Read only process identity; never record command lines or environment."""
    found=[]
    for directory in Path("/proc").iterdir():
        if not directory.name.isdecimal():continue
        try:
            if (directory/"comm").read_text().strip()!="java" or (directory/"cwd").resolve()!=WORLD.parent.resolve():continue
            raw=(directory/"stat").read_text();fields=raw[raw.rfind(")")+2:].split()
            if fields[0]=="Z":continue
            found.append(dict(pid=int(directory.name),start_ticks=int(fields[19]),cwd=str(WORLD.parent.resolve()),comm="java"))
        except (FileNotFoundError,PermissionError,ProcessLookupError):continue
    check(len(found)==1,"native fixture Java process not uniquely identified")
    return found[0]


def wait_cold_loaded(r,slot,actor):
    deadline=time.monotonic()+30;observed=[]
    for command in [*cold_load_commands(slot),"execute if entity "+actor]:
        while True:
            response=r.run(command)
            check(time.monotonic()<deadline,"cold fixture chunk/entity readiness deadline")
            if "test passed" in response.lower():
                observed.append(dict(command=command,response=response));break
            check("test failed" in response.lower(),"unexpected cold readiness response")
            time.sleep(.1)
    return observed


def region_payload(directory,cx,cz):
    path=WORLD/directory/f"r.{cx//32}.{cz//32}.mca"
    if directory=="entities" and path.stat().st_size==0:
        return None  # Minecraft's empty entity-region placeholder, not a truncated block region.
    with path.open("rb") as stream:
        stream.seek(4*((cx%32)+(cz%32)*32));entry=stream.read(4)
        check(len(entry)==4,"region index truncated")
        offset,sectors=int.from_bytes(entry[:3],"big"),entry[3]
        if offset==0 and sectors==0:
            return None
        check(offset>=2 and sectors,"saved region entry invalid")
        stream.seek(offset*4096);length=int.from_bytes(stream.read(4),"big")
        check(1<length<=sectors*4096-4,"saved region payload bound")
        payload=stream.read(length)
        check(len(payload)==length and payload[0] in (1,2,3),"unsupported saved region payload")
        return payload


def retain_disk(out,name,slot,expected_world=None):
    dest=out/name;dest.mkdir()
    copied=[];missing=[];errors=[];empty_entities=[]
    sources=[WORLD/"level.dat",WORLD/"level.dat_old",WORLD/"data/hearthbound_world_identity_v1.dat",
             WORLD/"data/hearthbound_village_economy_v0_23.dat",MARKER,WORLD/"ownership-scheduler-v1.log"]
    if OWNERSHIP.exists():
        files=sorted(p for p in OWNERSHIP.rglob("*") if p.is_file())
        check(len(files)<=4096 and sum(p.stat().st_size for p in files)<=128*1024*1024,"ownership artifact capacity")
        sources+=files
    for source in sources:
        relative=source.relative_to(WORLD)
        if not source.is_file():
            missing.append(relative.as_posix());continue
        safe_copy(source,dest/relative)
        copied.append(dict(path=relative.as_posix(),sha256=sha(source.read_bytes()),bytes=source.stat().st_size))
    g=geometry(slot)
    positions=g["worker_crops"]+g["event_guard"]+list(g["nodes"].values())+[g["actor"]]
    chunks=sorted({(math.floor(p[0])>>4,math.floor(p[2])>>4) for p in positions})
    for directory in ("region","entities"):
        for cx,cz in chunks:
            region=WORLD/directory/f"r.{cx//32}.{cz//32}.mca"
            if not region.exists():
                continue
            if directory=="entities" and region.stat().st_size==0:
                relative="empty-entity-regions/"+region.name
                if relative not in empty_entities:
                    safe_copy(region,dest/relative);empty_entities.append(relative)
                    copied.append(dict(path=relative,sha256=sha(b""),bytes=0))
                continue
            try:
                payload=region_payload(directory,cx,cz)
            except Exception as exc:
                errors.append(dict(stage="chunk_decode",directory=directory,cx=cx,cz=cz,error=repr(exc)))
                relative="unparsed-region/"+str(region.relative_to(WORLD)).replace("\\","/")
                if not (dest/relative).exists():
                    safe_copy(region,dest/relative)
                    copied.append(dict(path=relative,sha256=sha(region.read_bytes()),bytes=region.stat().st_size))
                continue
            if payload is None:
                continue
            relative=f"chunks/{directory}_{cx}_{cz}.anvil"
            (dest/"chunks").mkdir(exist_ok=True)
            persist(dest/relative,payload);copied.append(dict(path=relative,sha256=sha(payload),bytes=len(payload)))
    if (WORLD/"level.dat").exists() and (WORLD/"data/hearthbound_world_identity_v1.dat").exists():
        try:
            identity=world_evidence(WORLD,WORLD.name,SEED)
            check(expected_world is None or identity["world_uuid"]==expected_world,"saved world identity changed")
            save(dest/"metadata.json",identity)
        except Exception as exc:
            errors.append(dict(stage="world_metadata",error=repr(exc)))
    save(dest/"manifest.json",dict(copied=copied,missing=missing,case=slot,extraction_errors=errors,empty_entity_regions=empty_entities))
    return dest


def crash_ready(out,slot,world):
    check(CRASH.is_file() and not CRASH.is_symlink(),"native crash marker missing")
    marker=read_json(CRASH)
    check(marker.get("schema")=="ownership-native-crash-v1" and marker.get("slot")==slot
          and marker.get("world")==world and type(marker.get("pid")) is int,"foreign crash marker")
    persist(out/"crash-marker.json",CRASH.read_bytes())
    check(sha(LEDGER.read_bytes())==marker.get("journalSha256"),"crash journal differs from acknowledged boundary")
    check(sha(MARKER.read_bytes())==marker.get("checkpointSha256"),"crash checkpoint differs from acknowledged boundary")
    return marker


class CrashWatch:
    """External kill does not depend on an RCON response from a paused server."""
    def __init__(self,boot,out,slot,world):
        self.boot,self.out,self.slot,self.world=boot,out,slot,world
        self.stop=threading.Event();self.done=threading.Event();self.error=None;self.marker=None
        self.thread=threading.Thread(target=self.run,name="ownership-declared-crash",daemon=True)

    def run(self):
        try:
            deadline=time.monotonic()+180
            while not self.stop.wait(.025):
                check(time.monotonic()<deadline,"declared native crash boundary did not arrive")
                if CRASH.exists():
                    self.marker=crash_ready(self.out,self.slot,self.world)
                    self.boot.end(None,self.marker["pid"])
                    save(self.out/"process-loss.json",dict(method="pidfd-SIGKILL",pid=self.marker["pid"],
                         world=self.world,slot=self.slot,crash_marker_sha256=sha((self.out/"crash-marker.json").read_bytes()),
                         driver_exit_code=self.boot.process.returncode,validated_java_cwd=str(WORLD.parent)))
                    return
        except Exception as exc:
            self.error=exc
        finally:
            self.done.set()

    def finish(self):
        check(self.done.wait(60),"native crash termination did not finish")
        if self.error is not None:
            raise self.error
        check(self.marker is not None and self.boot.ended,"no validated process-loss boundary")

    def close(self):
        self.stop.set();self.thread.join(timeout=5)


def fault_files(out,slot):
    fault=out/"file-fault";fault.mkdir()
    if slot in ("ow-n18-missing","ow-n18-corrupt"):
        check(LEDGER.resolve().is_relative_to(WORLD.resolve()) and LEDGER.is_file() and not LEDGER.is_symlink(),
              "invalid declared ledger fault target")
        before=LEDGER.read_bytes();persist(fault/"original-ledger.log",before)
        if slot.endswith("missing"):
            LEDGER.unlink()
            after=None
        else:
            with LEDGER.open("ab") as stream:
                stream.write(b"CORRUPT\n");stream.flush();os.fsync(stream.fileno())
            after=sha(LEDGER.read_bytes())
        save(fault/"operation.json",dict(operation=CASES[slot].fault,path=str(LEDGER.relative_to(WORLD)),
                                        before_sha256=sha(before),after_sha256=after))
    elif slot=="ow-n18-rollback":
        check(MARKER.resolve().is_relative_to(WORLD.resolve()) and MARKER.is_file() and not MARKER.is_symlink(),
              "invalid declared marker rollback target")
        before=MARKER.read_bytes();older=(out/"initial-marker.dat").read_bytes()
        check(before!=older,"rollback fixture did not advance saved marker")
        persist(fault/"newer-marker.dat",before)
        with MARKER.open("wb") as stream:
            stream.write(older);stream.flush();os.fsync(stream.fileno())
        save(fault/"operation.json",dict(operation="rollback",path=str(MARKER.relative_to(WORLD)),
                                        before_sha256=sha(before),after_sha256=sha(older)))


@contextmanager
def retained_server(out,phase,password):
    original=None
    try:
        with server(out,phase,"inspect",password) as running:
            try:
                yield running
            except Exception as exc:
                original=exc
                raise
    except Exception as cleanup:
        if original is not None and cleanup is not original:
            save(out/(phase+"-cleanup-error.json"),dict(original=repr(original),cleanup=repr(cleanup)))
            raise original from cleanup
        raise


def trial(slot,out,source):
    props,password=prepare_world()
    (out/"stages").mkdir();(out/"records").mkdir()
    context=sha((out/"plan.json").read_bytes())
    os.environ["HEARTHBOUND_OWNERSHIP_CONTEXT"]=context
    os.environ["HEARTHBOUND_OWNERSHIP_SLOT"]=slot
    world=None
    with (out/"commands.jsonl").open("x") as transcript:
        with retained_server(out,"native",password) as (boot,plain):
            r=RecordedRcon(plain.sock,transcript)
            setup(r,slot)
            bound=probe(r,f"bind {slot} {context}",out/"bind.json")
            world,pid=bound["world"],bound["pid"]
            result=read_json(out/"result.json");result["world"]=world;save(out/"result.json",result)
            inputs(out,r,pid,props,source,context)
            resources=read_json(out/"resources.json")
            resources["build"]["rules"]=RULES
            resources["measurement"]={name:sha((ROOT/"scripts"/name).read_bytes()) for name in MEASUREMENTS}
            resources["measurement"]["protocol"]=PROTOCOL
            resources["fixture"]=sha(json.dumps(geometry(slot),sort_keys=True,separators=(",",":")).encode())
            resources["loot"]["operation"]="native scheduler crop loss and ordinary worker harvest/custody; case-bound"
            save(out/"resources.json",resources)
            r.require("save-all flush","saved")
            if MARKER.exists():
                persist(out/"initial-marker.dat",MARKER.read_bytes())
            capture(r,out,"bound")
            if slot=="ow-n18-orphan":
                probe(r,"orphan",out/"orphan.json")
            watcher=CrashWatch(boot,out,slot,world) if slot in CRASH_SLOTS else None
            if watcher:
                watcher.thread.start()
            try:
                probe(r,"arm",out/"arm.json")
                if slot in MATERIAL_BEFORE:
                    village(r,"target 1")
                if slot not in MATERIAL_AFTER and slot!="ow-n18-orphan":
                    village(r,"start")
                deadline=time.monotonic()+180
                material_started=False
                while True:
                    if watcher and watcher.done.is_set():
                        watcher.finish();break
                    state=probe(r,"status")
                    eligible=(state.get("eventState")=="RELEASED" if slot=="ow-n10-start-release"
                              else state["tick"]>=state.get("startTick",START_TICK))
                    if slot in MATERIAL_AFTER and not material_started and eligible:
                        village(r,"target 1");village(r,"start");material_started=True
                        capture(r,out,"worker-started-after-event")
                    if state["state"] in TERMINAL:
                        check(watcher is None,"crash case ended without declared process loss")
                        capture(r,out,"terminal")
                        export_records(r,out)
                        r.require("save-all flush","saved")
                        boot.end(r)
                        break
                    check(time.monotonic()<deadline,"native ownership deadline")
                    time.sleep(.15)
            except (ConnectionError,OSError,EOFError):
                if watcher and watcher.marker is not None:
                    watcher.finish()
                else:
                    raise
            finally:
                if watcher:
                    watcher.close()
        retain_disk(out,"before-reopen" if CASES[slot].restart else "stopped",slot,world)
        if CASES[slot].restart:
            fault_files(out,slot) if slot.startswith("ow-n18-") else None
            with retained_server(out,"reopened",password) as (boot,plain):
                r=RecordedRcon(plain.sock,transcript)
                # Continue raw command sequence across actual JVM process change.
                r.sequence=sum(1 for _ in (out/"commands.jsonl").open())
                process=native_process_identity()
                check(process["pid"]!=pid,"cold readiness reused original JVM")
                ready_response=r.run("list")
                check("players online" in ready_response.lower(),"authenticated cold readiness response missing")
                check(native_process_identity()==process,"cold JVM identity changed during readiness")
                save(out/"cold-process-ready.json",dict(schema="ownership-cold-process-v1",world=world,context=context,
                     process=process,list_sequence=r.sequence,list_response=ready_response))
                tickets=[]
                for command in cold_ticket_commands(slot):
                    response=r.run(command)
                    check("force load" in response.lower(),"cold chunk ticket response missing")
                    tickets.append(dict(command=command,response=response))
                save(out/"cold-tickets.json",dict(world=world,context=context,tickets=tickets))
                actor=bound["snapshot"]["actors"][0]["uuid"]
                loaded=wait_cold_loaded(r,slot,actor)
                save(out/"cold-loaded.json",dict(world=world,context=context,actor=actor,observations=loaded))
                reopened=probe(r,f"inspect {slot} {context}",out/"reopened.json")
                check(reopened["world"]==world and reopened["state"]=="FENCED" and reopened["pid"]==process["pid"],"reopen did not retain global fence/process")
                check(native_process_identity()==process,"cold JVM identity changed during ticketing/inspect")
                save(out/"cold-process-confirmed.json",dict(world=world,context=context,process=process))
                capture(r,out,"reopened")
                probe(r,"challenge-restart",out/"restart-challenge.json")
                r.require("save-all flush","saved")
                boot.end(r)
            retain_disk(out,"stopped",slot,world)
    return dict(world=world,restarted=CASES[slot].restart,coexistence_case=CASES[slot].case_id)


def run(slot,out,source):
    check(read_json(out/"plan.json")==plan(slot,source),"preregistered plan changed")
    result=read_json(out/"result.json")
    check(result["status"]=="not_started" and result["plan_sha256"]==sha((out/"plan.json").read_bytes()),
          "slot reused or declaration changed")
    check(not (out/"execution-attempt.json").exists(),"declared slot already attempted")
    check(subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()==source,"source head differs")
    check(subprocess.call(["git","diff","--quiet","HEAD"],cwd=ROOT)==0,"dirty source")
    check(os.environ.get("HEARTHBOUND_CROP_OWNERSHIP_PROBE")=="1"
          and os.environ.get("HEARTHBOUND_CROP_OWNERSHIP")=="1","ownership native bridge/probe flags missing")
    check(not os.environ.get("HEARTHBOUND_TICK_SLOT") and not os.environ.get("HEARTHBOUND_CROP_WORKER_PROBE")
          and not os.environ.get("HEARTHBOUND_CROP_ACTOR_PROBE"),"competing fixture enabled")
    save(out/"execution-attempt.json",dict(slot=slot,source=source,plan_sha256=result["plan_sha256"]))
    result["status"]="started";save(out/"result.json",result)
    try:
        result.update(trial(slot,out,source))
        result["status"]="captured";save(out/"result.json",result)
        from crop_ownership_evidence import replay
        result["verification"]=replay(out,source,slot)
        result["status"]="passed";save(out/"result.json",result)
    except Exception as exc:
        observed=read_json(out/"result.json")
        result.update(world=observed.get("world"),status="failed",error=repr(exc))
        save(out/"result.json",result)
        try:
            retain_disk(out,"failed-saved-prefix",slot,result.get("world"))
        except Exception as retention:
            save(out/"retention-error.json",dict(original=repr(exc),retention=repr(retention)))
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot",choices=SLOTS);parser.add_argument("output",type=Path)
    parser.add_argument("--source",default=os.environ.get("HEARTHBOUND_EXPECTED_COMMIT"))
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--declare-only",action="store_true");mode.add_argument("--execute",action="store_true")
    mode.add_argument("--replay",action="store_true")
    args=parser.parse_args();out=args.output.resolve()
    if args.declare_only:
        declare(args.slot,out,args.source)
    elif args.execute:
        run(args.slot,out,args.source)
    else:
        from crop_ownership_evidence import replay
        print(json.dumps(replay(out,args.source,args.slot),sort_keys=True))


if __name__=="__main__":
    main()

