"""Ordinary LivingTick crop sensing, with no armed crop experiment or direct sensor call."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time

from crop_treatment_evidence import strict_object
from rcon_private_communication_trial import MultipartRcon
from run_cf07_native import ROOT, WORLD, INPUT, server, sha
from run_colony_reliability_trial import world_evidence
from run_crop_tick_witness import check, persist
from run_crop_treatment import inputs

SLOTS = ("worker-loaded-treatment", "worker-loaded-sham", "worker-stale-unloaded")
PROTOCOL = "crop-worker-livingtick-v3"
SEED = 23001
ACTOR = "@e[type=minecraft:villager,tag=cf_worker,limit=1]"
CROPS = [[x, 64, z] for x in (2048, 2049) for z in (0, 1)]
GEOMETRY = dict(district=[2043,64,-9], near=[2056.5,64,.5], far=[2304.5,64,.5], crops=CROPS)
RULES = {"doMobSpawning":"false", "doTileDrops":"true", "randomTickSpeed":"0", "mobGriefing":"false"}


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")


class RecordedRcon(MultipartRcon):
    def __init__(self, sock, transcript):
        super().__init__(sock)
        self.transcript = transcript
        self.sequence = 0

    def run(self, command):
        response = self.stop_server() if command == "stop" else super().run(command)
        self.sequence += 1
        self.transcript.write(json.dumps(dict(sequence=self.sequence,command=command,response=response),sort_keys=True)+"\n")
        self.transcript.flush()
        os.fsync(self.transcript.fileno())
        return response


def probe(r, command, destination=None):
    raw = r.run("hb-crop-worker " + command).strip()
    check(raw.startswith("CFW "), "missing worker response: " + raw[:180])
    payload = raw[4:].encode()
    if destination is not None:
        persist(destination, payload)
    value = json.loads(payload, object_pairs_hook=strict_object)
    check(value["status"] == "OK", "worker probe refused: " + str(value))
    check(value["state"] != "HELD" and not value["reason"], "worker capture held: " + str(value))
    return value


def village(r, command):
    return r.require("hearthbound-village " + command, "VILLAGE_OK")


def prepare_world():
    check(not WORLD.exists() and not INPUT.exists(), "refusing reused worker world or crop inputs")
    WORLD.parent.mkdir(exist_ok=True)
    password = secrets.token_hex(24)
    props = (f"server-ip=127.0.0.1\nonline-mode=false\nlevel-name={WORLD.name}\nlevel-seed={SEED}\n"
             "level-type=minecraft:flat\nenable-rcon=true\nrcon.port=25575\n")
    with (WORLD.parent / "server.properties").open("x") as f:
        f.write(props + "rcon.password=" + password + "\n")
    eula = WORLD.parent / "eula.txt"
    if not eula.exists():
        eula.write_text("eula=true\n")
    return props, password


def loaded(r, x, y, z):
    return "test passed" in r.run(f"execute if loaded {x} {y} {z}").lower()


def wait_loaded(r, x, y, z):
    deadline = time.monotonic() + 25
    while not loaded(r,x,y,z):
        check(time.monotonic() < deadline, "required fixture chunk unavailable")
        time.sleep(.25)


def setup(r):
    for name,value in RULES.items():
        r.require(f"gamerule {name} {value}",value)
    r.run("gamerule doDaylightCycle false")
    r.run("time set 6000")
    r.require("forceload add 2043 -9 2086 4", "force loaded")
    wait_loaded(r,2085,64,-4)
    r.run("fill 2047 63 -5 2086 63 3 minecraft:stone")
    for pos, block in [
        ("2053 64 -4","minecraft:chest"),("2061 64 -4","create:millstone"),
        ("2068 64 -4","minecraft:chest"),("2069 64 -1","minecraft:chest"),
        ("2072 64 -4","minecraft:crafting_table"),("2075 64 -4","minecraft:chest"),
        ("2079 64 -4","minecraft:furnace"),("2085 64 -4","minecraft:chest")]:
        r.require(f"setblock {pos} {block}", "changed the block")
    r.require("fill 2048 63 0 2049 63 1 minecraft:farmland[moisture=7]", "successfully filled 4 block")
    r.require("fill 2048 64 0 2049 64 1 minecraft:wheat[age=7]", "successfully filled 4 block")
    village(r,"district 2043 64 -9")
    village(r,"target 0")
    village(r,"policy authored")
    r.require("execute positioned 2056.5 64 0.5 run sable spawn", "Sable spawned")
    r.require("tag @e[type=minecraft:villager,name=Sable,limit=1] add cf_worker", "added tag")
    r.run(f"data merge entity {ACTOR} {{NoGravity:1b,Invulnerable:1b,PersistenceRequired:1b}}")
    r.run(f"attribute {ACTOR} minecraft:generic.movement_speed base set 0")
    village(r,"enroll " + ACTOR)
    r.require(f"tp {ACTOR} 2056.5 64 0.5", "teleported")
    for x,y,z in CROPS:
        r.require(f"execute if block {x} {y} {z} minecraft:wheat[age=7]", "test passed")


def wait_frames(r, count):
    deadline = time.monotonic() + 20
    while True:
        state = probe(r,"status")
        check(state["state"] == "CAPTURING", "worker capture is not active: " + str(state))
        if state["frameCount"] >= count:
            return state
        check(time.monotonic() < deadline,"ordinary LivingTick evidence did not arrive")
        time.sleep(.25)


def capture(r, out, name):
    return probe(r,"snapshot",out/"stages"/(name+".json"))["snapshot"]


def crop_nodes(snapshot):
    # Native probe reports only already-present full chunks; never issue a block
    # command while waiting for unload because such a query could reload a chunk.
    return [node for node in snapshot["nodes"] if node["crop"]]


def retention_error(errors, operation, exc):
    errors.append(dict(operation=operation,error=repr(exc)))


def retention_report(out, original, errors):
    # A second evidence I/O failure must never replace the experiment's failure.
    try:
        save(out/"failure-retention-errors.json",dict(status="failed",original_error=repr(original),
             acceptance=False,errors=errors))
    except Exception as exc:
        try:
            print("WORKER_FAILURE_RETENTION_REPORT_ERROR " + repr(exc),file=sys.stderr,flush=True)
        except Exception:
            pass


def attempt_retention(errors, operation, action):
    try:
        return action()
    except Exception as exc:
        retention_error(errors,operation,exc)
        return None


def retain_response(dest, name, response, errors):
    # Keep the exact response, including HELD/REFUSED results. These files are
    # diagnostics under failure/, never accepted normal frame/stage evidence.
    attempt_retention(errors,name+"-raw-write",
                      lambda:persist(dest/(name+".response.txt"),response.encode()))
    if not response.strip().startswith("CFW "):
        return None
    payload=response.strip()[4:]
    value=attempt_retention(errors,name+"-decode",
                            lambda:json.loads(payload,object_pairs_hook=strict_object))
    if not isinstance(value,dict):
        retention_error(errors,name+"-response-shape",ValueError("CFW payload must be a JSON object"))
        return None
    attempt_retention(errors,name+"-json-write",
                      lambda:persist(dest/(name+".json"),payload.encode()))
    if value.get("status") != "OK":
        retention_error(errors,name+"-refused",ValueError(str(value.get("reason",value))))
    return value


def retain_live_failure(out,r,boot,original,errors):
    dest=out/"failure"
    attempt_retention(errors,"failure-directory",lambda:dest.mkdir(exist_ok=True))
    frame_dest=dest/"frames"
    attempt_retention(errors,"failure-frame-directory",lambda:frame_dest.mkdir(exist_ok=True))
    # Standard production stop owns cancellation/settlement. Probe stop merely
    # freezes observation and releases its own ticket; it cannot clear HELD.
    response=attempt_retention(errors,"village-stop",lambda:village(r,"stop"))
    if response is not None:
        retain_response(dest,"village-stop",response,errors)
    # Identity is still checkable while the probe's own chunk ticket is held.
    response=attempt_retention(errors,"probe-snapshot",lambda:r.run("hb-crop-worker snapshot"))
    snapshot=retain_response(dest,"snapshot",response,errors) if response is not None else None
    response=attempt_retention(errors,"probe-stop",lambda:r.run("hb-crop-worker stop"))
    if response is not None:
        retain_response(dest,"probe-stop",response,errors)
    response=attempt_retention(errors,"probe-status",lambda:r.run("hb-crop-worker status"))
    status=retain_response(dest,"status",response,errors) if response is not None else None
    candidates=[value.get("frameCount") for value in (snapshot,status) if isinstance(value,dict)]
    counts=[n for n in candidates if type(n) is int and 0<=n<=192]
    if len(counts)!=len(candidates) or not counts:
        retention_error(errors,"frame-count",ValueError("available frame count missing or outside 0..192"))
    available=max(counts,default=0)
    offset=0
    while offset<available and offset<192:
        response=attempt_retention(errors,f"frame-{offset}",lambda:r.run(f"hb-crop-worker frames {offset}"))
        page=retain_response(frame_dest,f"{offset:03}",response,errors) if response is not None else None
        # If production stop failed, retain any additionally available bounded
        # prefix too. Missing/refused pages stay explicit errors, never passes.
        if isinstance(page,dict) and type(page.get("total")) is int and 0<=page["total"]<=192:
            available=max(available,page["total"])
        offset+=1
    response=attempt_retention(errors,"save-flush",lambda:r.require("save-all flush","saved"))
    if response is not None:
        retain_response(dest,"save-flush",response,errors)
    attempt_retention(errors,"clean-server-stop",lambda:boot.end(r))


def saved_chunk_payload(cx,cz):
    with (WORLD/"region"/f"r.{cx//32}.{cz//32}.mca").open("rb") as stream:
        stream.seek(4*((cx%32)+(cz%32)*32))
        entry=stream.read(4)
        offset,sectors=int.from_bytes(entry[:3],"big"),entry[3]
        check(offset>=2 and sectors,"saved crop chunk absent")
        stream.seek(offset*4096)
        length=int.from_bytes(stream.read(4),"big")
        check(1<length<=sectors*4096-4,"invalid saved chunk size")
        payload=stream.read(length)
        check(len(payload)==length and payload[0] in (1,2,3),"unsupported saved chunk encoding")
        return payload


def retain_saved_failure(out,original,errors):
    dest=out/"failure"/"saved-prefix"
    attempt_retention(errors,"saved-prefix-directory",lambda:dest.mkdir(parents=True,exist_ok=True))
    copied=[]
    missing=[]
    def copy(source,relative):
        if not source.is_file():
            missing.append(str(source.relative_to(WORLD.parent)))
            return
        check(not source.is_symlink() and source.resolve().is_relative_to(WORLD.parent.resolve()),
              "refusing symlink or escaped path in retained native prefix")
        target=dest/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        with source.open("rb") as src,target.open("xb") as dst:
            shutil.copyfileobj(src,dst)
            dst.flush()
            os.fsync(dst.fileno())
        copied.append(dict(path=str(relative),sha256=sha(target.read_bytes()),bytes=target.stat().st_size))
    for source in (WORLD/"level.dat",WORLD/"level.dat_old",WORLD/"data/hearthbound_world_identity_v1.dat",
                   WORLD/"data/hearthbound_village_economy_v0_23.dat",WORLD/"data/chunks.dat",
                   WORLD/"data/forcedchunks.dat"):
        attempt_retention(errors,"copy-"+source.name,lambda p=source:copy(p,Path(p.name)))
    def retain_chunk(cx,cz):
        payload=saved_chunk_payload(cx,cz)
        name=f"chunk_{cx}_{cz}.anvil"
        persist(dest/name,payload)
        copied.append(dict(path=name,sha256=sha(payload),bytes=len(payload)))
    for cx,cz in ((128,0),(144,0)):
        attempt_retention(errors,f"saved-chunk-{cx}-{cz}",lambda x=cx,z=cz:retain_chunk(x,z))
    if (WORLD/"level.dat").is_file() and (WORLD/"data/hearthbound_world_identity_v1.dat").is_file():
        metadata=attempt_retention(errors,"saved-world-metadata",lambda:world_evidence(WORLD,WORLD.name,SEED))
        if metadata is not None:
            attempt_retention(errors,"saved-world-metadata-write",lambda:save(dest/"metadata.json",metadata))
    debug=WORLD.parent/"debug"
    if debug.is_dir() and not debug.is_symlink() and debug.resolve().is_relative_to(WORLD.parent.resolve()):
        used=0
        files=[p for p in sorted(debug.rglob("*")) if p.is_file()]
        for index,path in enumerate(files):
            size=path.stat().st_size
            if index>=128 or used+size>64*1024*1024:
                retention_error(errors,"debug-report-bound",ValueError(str(path.relative_to(debug))))
                continue
            used+=size
            if path.is_symlink() or not path.resolve().is_relative_to(debug.resolve()):
                retention_error(errors,"debug-report-symlink",ValueError(str(path)))
                continue
            attempt_retention(errors,"copy-debug-report",lambda p=path:copy(p,Path("debug")/p.relative_to(debug)))
    attempt_retention(errors,"saved-prefix-manifest",lambda:save(dest/"manifest.json",dict(
        status="failed",original_error=repr(original),acceptance=False,
        interpretation="Saved prefix after failed run shutdown attempt; not evidence that the experiment completed.",
        copied=copied,missing=missing)))


@contextmanager
def retain_live_on_failure(out,r,boot,errors):
    try:
        yield
    except Exception as original:
        attempt_retention(errors,"live-retention",lambda:retain_live_failure(out,r,boot,original,errors))
        retention_report(out,original,errors)
        raise


@contextmanager
def retain_disk_on_failure(out,errors):
    try:
        yield
    except Exception as original:
        attempt_retention(errors,"disk-retention",lambda:retain_saved_failure(out,original,errors))
        retention_report(out,original,errors)
        raise


@contextmanager
def failure_preserving_server(out,password,errors):
    # Keep the ordinary server lifecycle. Its socket/process/log cleanup may
    # raise while unwinding; retain the already-observed trial failure first.
    original=None
    original_traceback=None
    try:
        with server(out,"worker","inspect",password) as running:
            try:
                yield running
            except Exception as exc:
                original=exc
                original_traceback=exc.__traceback__
                raise
    except Exception as exc:
        if original is not None and exc is not original:
            retention_error(errors,"server-context-cleanup",exc)
            raise original.with_traceback(original_traceback) from exc
        raise


def stopped(out, expected_world):
    dest = out / "stopped"
    dest.mkdir()
    for source in (WORLD/"level.dat",WORLD/"data/hearthbound_world_identity_v1.dat",
                   WORLD/"data/hearthbound_village_economy_v0_23.dat"):
        shutil.copyfile(source,dest/source.name)
    metadata = world_evidence(WORLD,WORLD.name,SEED)
    check(metadata["world_uuid"] == expected_world,"saved worker world identity changed")
    save(dest/"metadata.json",metadata)
    # All configured crops and supports are in native chunk (128,0).
    cx,cz = 128,0
    with (WORLD/"region"/f"r.{cx//32}.{cz//32}.mca").open("rb") as stream:
        stream.seek(4*((cx%32)+(cz%32)*32))
        entry = stream.read(4)
        offset,sectors = int.from_bytes(entry[:3],"big"),entry[3]
        check(offset>=2 and sectors,"saved crop chunk absent")
        stream.seek(offset*4096)
        length = int.from_bytes(stream.read(4),"big")
        check(1<length<=sectors*4096-4,"invalid saved chunk size")
        payload = stream.read(length)
        check(len(payload)==length and payload[0] in (1,2,3),"unsupported saved chunk encoding")
        persist(dest/f"chunk_{cx}_{cz}.anvil",payload)
    forbidden = [WORLD/"cf07-context",WORLD/"cf07-journal",WORLD/"cf07-reservations",
                 WORLD/"data/hearthbound_cf07_v1.dat",WORLD.parent/"physical-witness"]
    check(not INPUT.exists() and all(not p.exists() for p in forbidden),"crop scheduler fixture unexpectedly published")
    save(dest/"no-crop-scheduler.json",dict(input_exists=False,artifacts={p.name:False for p in forbidden}))


def trial(slot,out,source):
    props,password = prepare_world()
    errors=[]
    with retain_disk_on_failure(out,errors):
        (out/"stages").mkdir()
        (out/"frames").mkdir()
        with (out/"commands.jsonl").open("x") as transcript:
            with failure_preserving_server(out,password,errors) as (boot,plain):
                r = RecordedRcon(plain.sock,transcript)
                with retain_live_on_failure(out,r,boot,errors):
                    setup(r)
                    identity = probe(r,"bind " + ACTOR,out/"bind.json")
                    world,pid = identity["world"],identity["pid"]
                    result = json.loads((out/"result.json").read_bytes())
                    result["world"] = world
                    save(out/"result.json",result)
                    inputs(out,r,pid,props,source,sha((out/"plan.json").read_bytes()))
                    resources = json.loads((out/"resources.json").read_bytes())
                    resources["fixture"] = sha(json.dumps(GEOMETRY,sort_keys=True,separators=(",",":")).encode())
                    resources["loot"]["operation"] = "external native fill to AIR; no C14 adapter, harvest or drop collection"
                    resources["measurement"].update({name:sha((ROOT/"scripts"/name).read_bytes()) for name in
                        ("run_crop_worker_probe.py","crop_worker_evidence.py","rcon_private_communication_trial.py")})
                    resources["measurement"]["protocol"] = PROTOCOL
                    save(out/"resources.json",resources)
                    probe(r,"reticket",out/"ticket-near.json")
                    capture(r,out,"initial")
                    village(r,"start")
                    wait_frames(r,4)
                    before = capture(r,out,"sensed-before")
                    if slot == "worker-stale-unloaded":
                        r.require("forceload add 2304 0", "force loaded")
                        wait_loaded(r,2304,64,0)
                        r.require(f"tp {ACTOR} 2304.5 64 0.5", "teleported")
                        # Vanilla repeats its support check on this identical
                        # relocation, clearing the old near support reference.
                        r.require(f"tp {ACTOR} 2304.5 64 0.5", "teleported")
                        probe(r,"reticket",out/"ticket-far.json")
                        far = capture(r,out,"far")
                        crop_ticks = [row["known"]["fact"]["tick"] for row in far["actor"]["book"]
                                      if [row["x"],row["y"],row["z"]] in CROPS]
                        check(len(crop_ticks)==4,"distant phase lost its original crop facts")
                        expiry_tick = max(crop_ticks)+601
                    if slot != "worker-loaded-sham":
                        r.require("fill 2048 64 0 2048 64 1 minecraft:air replace", "successfully filled 2 block")
                    else:
                        r.require("execute if block 2048 64 0 minecraft:wheat[age=7]", "test passed")
                    capture(r,out,"changed")
                    if slot == "worker-stale-unloaded":
                        r.require("forceload remove 2043 -9 2086 4", "unmarked")
                        r.require("forceload remove 2304 0", "unmarked")
                        deadline = time.monotonic()+70
                        while True:
                            current = probe(r,"snapshot")["snapshot"]
                            nodes = crop_nodes(current)
                            if len(nodes)==4 and all(not n["loaded"] for n in nodes) and current["tick"]>=expiry_tick:
                                break
                            check(time.monotonic()<deadline,"genuine unloaded and expired interval did not occur")
                            time.sleep(.5)
                        start_count = probe(r,"status")["frameCount"]
                        wait_frames(r,start_count+4)
                        capture(r,out,"unloaded-expired")
                        r.require("forceload add 2048 0", "force loaded")
                        wait_loaded(r,2048,64,0)
                        r.require(f"tp {ACTOR} 2056.5 64 0.5", "teleported")
                        probe(r,"reticket",out/"ticket-return.json")
                        r.require("forceload remove 2048 0", "unmarked")
                        capture(r,out,"returned")
                    count = probe(r,"status")["frameCount"]
                    wait_frames(r,count+4)
                    if slot != "worker-stale-unloaded":
                        capture(r,out,"observed")
                    capture(r,out,"final")
                    village(r,"stop")
                    capture(r,out,"stopped")
                    probe(r,"stop",out/"capture-stop.json")
                    frame_count = probe(r,"status")["frameCount"]
                    for offset in range(frame_count):
                        value = probe(r,f"frames {offset}",out/"frames"/f"{offset:03}.json")
                        check(value["next"] == offset+1 and value["total"] == frame_count,"frame pagination changed")
                    r.require("save-all flush","saved")
                    boot.end(r)
        stopped(out,world)
        return dict(status="passed",world=world,frame_count=frame_count,scheduler_armed=False,
                    harvest_performed=False,ordinary_worker_sensing_only=True)


def run(slot,out,source):
    actual = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    check(source is not None and actual == source,"worker source differs from declared revision")
    check(subprocess.call(["git","diff","--quiet","HEAD"],cwd=ROOT)==0,"worker checkout is dirty")
    check(os.environ.get("HEARTHBOUND_CROP_WORKER_PROBE")=="1","worker probe flag missing")
    check(not os.environ.get("HEARTHBOUND_TICK_SLOT") and not os.environ.get("HEARTHBOUND_CROP_ACTOR_PROBE"),
          "competing crop experiment enabled")
    relocation = dict(strategy="vanilla-double-teleport-v1" if slot=="worker-stale-unloaded" else "none",
                      far_teleports=2 if slot=="worker-stale-unloaded" else 0,near_initial_teleports=1,
                      near_return_teleports=1 if slot=="worker-stale-unloaded" else 0)
    plan = dict(protocol=PROTOCOL,source=source,slot=slot,slots=list(SLOTS),seed=SEED,geometry=GEOMETRY,
                relocation=relocation,
                teardown=dict(strategy="snapshot-before-ticket-release-v1"),
                policy="authored",food_target=0,keep_ticking=False,scheduler_armed=False,
                mutation="native fill replaces two crops after initial actual LivingTick observations",
                unloaded_interpretation="combined distant and unloaded condition; no isolated in-range unload claim")
    persist(out/"plan.json",(json.dumps(plan,sort_keys=True,indent=2)+"\n").encode())
    result = dict(slot=slot,source=source,world=None,status="started",run_id=os.environ.get("GITHUB_RUN_ID"),
                  attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),plan_sha256=sha((out/"plan.json").read_bytes()))
    save(out/"result.json",result)
    try:
        result.update(trial(slot,out,source))
    except Exception as exc:
        cleanup_errors=[]
        retained=attempt_retention(cleanup_errors,"failure-result-read",
                                   lambda:json.loads((out/"result.json").read_bytes()))
        result.update(world=retained.get("world") if isinstance(retained,dict) else result.get("world"),
                      status="failed",error=repr(exc))
        attempt_retention(cleanup_errors,"failure-result-write",lambda:save(out/"result.json",result))
        if cleanup_errors:
            prior=attempt_retention(cleanup_errors,"failure-error-report-read",
                                    lambda:json.loads((out/"failure-retention-errors.json").read_bytes()))
            if isinstance(prior,dict):
                cleanup_errors=prior.get("errors",[])+cleanup_errors
            retention_report(out,exc,cleanup_errors)
        raise
    else:
        save(out/"result.json",result)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot",choices=SLOTS)
    parser.add_argument("output",type=Path)
    parser.add_argument("--source",default=os.environ.get("HEARTHBOUND_EXPECTED_COMMIT"))
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    if args.replay:
        from crop_worker_evidence import replay
        check(args.source is not None,"replay requires an independently supplied source")
        print(json.dumps(replay(args.output,args.source,args.slot),sort_keys=True))
    else:
        args.output.mkdir(parents=True,exist_ok=False)
        run(args.slot,args.output.resolve(),args.source)
