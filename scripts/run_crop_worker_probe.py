"""Ordinary LivingTick crop sensing, with no armed crop experiment or direct sensor call."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time

from crop_treatment_evidence import strict_object
from rcon_private_communication_trial import MultipartRcon
from run_cf07_native import ROOT, WORLD, INPUT, server, sha
from run_colony_reliability_trial import world_evidence
from run_crop_tick_witness import check, persist
from run_crop_treatment import inputs

SLOTS = ("worker-loaded-treatment", "worker-loaded-sham", "worker-stale-unloaded")
PROTOCOL = "crop-worker-livingtick-v1"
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
    (out/"stages").mkdir()
    (out/"frames").mkdir()
    with (out/"commands.jsonl").open("x") as transcript:
        with server(out,"worker","inspect",password) as (boot,plain):
            r = RecordedRcon(plain.sock,transcript)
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
            probe(r,"stop",out/"capture-stop.json")
            capture(r,out,"stopped")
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
    plan = dict(protocol=PROTOCOL,source=source,slot=slot,slots=list(SLOTS),seed=SEED,geometry=GEOMETRY,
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
        retained = json.loads((out/"result.json").read_bytes())
        result.update(world=retained.get("world"),status="failed",error=repr(exc))
        raise
    finally:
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
