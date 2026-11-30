"""Exercise exclusive crop admission alongside native farm work and an orphan-state fixture."""
import argparse
from pathlib import Path
import shutil
import time

import crop_fixture_registry as registry
from rcon_need_services_acceptance import response_json
from run_cf07_native import DATA, FILES, native, save, server
from run_crop_tick_witness import check, probe, run, vanilla

CASES = ("sham-custody-farm", "sham-custody-orphan")
ACTOR = "@e[type=minecraft:villager,tag=cf_custody,limit=1]"
KEY = 'ForgeData."hearthbound.village_economy.v0_23"'
SEED = "minecraft:wheat_seeds"
DEPOT = "5 64 -4"
COMMAND = "hearthbound-village"


def village(r, command):
    return r.require(f"{COMMAND} {command}", "VILLAGE_OK")


def status(r):
    return response_json(r.run(COMMAND+" status"), "VILLAGE_STATUS")


def phase(r, name):
    deadline = time.monotonic() + 15
    while True:
        s = status(r)
        check(not s["failure"], "village failure: " + s["failure"])
        if s["citizens"][0]["phase"] == name:
            return s
        check(time.monotonic() < deadline, f"native {name} missing: {s}")
        time.sleep(.15)


def setup_farm(r):
    # The first four district crop positions coincide with four enrolled candidates.
    r.run("gamerule doMobSpawning false")
    r.run("gamerule mobGriefing false")
    r.run("forceload add -5 -9 38 4")
    deadline = time.monotonic() + 20
    while "test passed" not in r.run("execute if loaded 37 64 -4").lower():
        check(time.monotonic() < deadline, "district chunk unavailable")
        time.sleep(.25)
    r.run("fill 4 63 -5 6 63 3 minecraft:stone")
    for pos, block in [(DEPOT, "minecraft:chest"), ("13 64 -4", "create:millstone"),
                       ("20 64 -4", "minecraft:chest"), ("21 64 -1", "minecraft:chest"),
                       ("24 64 -4", "minecraft:crafting_table"), ("27 64 -4", "minecraft:chest"),
                       ("31 64 -4", "minecraft:furnace"), ("37 64 -4", "minecraft:chest")]:
        r.run(f"setblock {pos} {block}")
    r.run(f"item replace block {DEPOT} container.0 with {SEED} 2")
    village(r, "district -5 64 -9")
    native(r, "preflight", "CUSTODY_DISTRICT")
    r.require("execute positioned 4.5 64 2.5 run sable spawn", "Sable spawned")
    r.run("tag @e[type=minecraft:villager,name=Sable,limit=1] add cf_custody")
    village(r, "enroll "+ACTOR)
    native(r, "preflight", "CUSTODY_VILLAGER")
    # Retain each real work phase long enough for independently issued RCON reads.
    # Only the fixture driver changes actor position and external crop condition.
    r.run(f"attribute {ACTOR} minecraft:generic.movement_speed base set 0")
    village(r, "policy authored")
    village(r, "keep-ticking on")
    village(r, "start")


def snapshot(r, expected_phase, seed_count):
    s = status(r)
    c, = s["citizens"]
    check(c["phase"] == expected_phase and c["loaded"] and c["alive"], "lost owned phase")
    owned = {} if expected_phase == "FARM_SEED" else {SEED: 1}
    check(c["cargo"] == owned and c["kind"] == "HARVEST_REPLANT", "unexpected actual cargo")
    check(len(s["leases"]) == 2 and len(set(s["leases"].values())) == 1, "farm lease pair missing")
    r.require(f'execute if data block {DEPOT} Items[{{Slot:0b,id:"{SEED}",Count:{seed_count}b}}]', "test passed")
    if owned:
        r.require(f'execute if data entity {ACTOR} {KEY}.cargo[{{id:"{SEED}",Count:1b}}]', "test passed")
    else:
        r.require(f'execute unless data entity {ACTOR} {KEY}.cargo', "test passed")
    values = {k: c[k] for k in ("citizen", "phase", "active", "reason", "samples", "learning_digest", "cargo")}
    return dict(**values, leases=s["leases"],
                option=r.require(f"data get entity {ACTOR} {KEY}.optionId", "entity data:"),
                actor_uuid=r.require(f"data get entity {ACTOR} UUID", "entity data:"),
                depot_nbt=r.require(f"data get block {DEPOT} Items", "block data:"),
                cargo_nbt=r.run(f"data get entity {ACTOR} {KEY}.cargo").strip())


def exercise_farm(out, password):
    stages = []
    with server(out, "farm", "inspect", password) as (boot, r):
        native(r, "preflight", "ADMITTED")
        setup_farm(r)
        for name in ("FARM_SEED", "FARM_CROP", "FARM_RETURN_SEED", "HELD"):
            phase(r, name)
            seed_count = 2 if name == "FARM_SEED" else 1
            if name == "FARM_RETURN_SEED":
                r.run(f"setblock {target} minecraft:wheat[age=7]")
            before = snapshot(r, name, seed_count)
            native(r, "preflight", "CUSTODY_LEASE")
            after = snapshot(r, name, seed_count)
            check(before == after, "preflight altered native farm custody")
            stages.append(dict(phase=name, before=before, after=after))
            save(out/"stages.json", stages)
            if name == "FARM_SEED":
                r.run(f"tp {ACTOR} 5.5 64 -3.5")
            elif name == "FARM_CROP":
                crop_key, = [k for k in after["leases"] if k.startswith("crop:")]
                packed = int(crop_key[5:])
                x, y, z = packed >> 38, packed & 4095, (packed >> 12) & 0x3ffffff
                check(x in (0,1) and y == 64 and z in (0,1), "lease outside paired fixture")
                target = f"{x} {y} {z}"
                r.run(f"setblock {target} minecraft:wheat[age=6]")
                r.run(f"tp {ACTOR} {x+.5} 64 {z+.5}")
            elif name == "FARM_RETURN_SEED":
                village(r, "stop")
        check(stages[-1]["after"]["reason"] == "OPERATOR_STOP_WITH_OWNED_WORK", "unexpected held reason")
        vanilla(r)
        check(probe(r, "arm").startswith("RUNNING "), "custody fixture arm refused")
        deadline = time.monotonic()+100
        while True:
            state = probe(r, "status")
            if not state.startswith("RUNNING "):
                break
            check(time.monotonic() < deadline, "START deadline")
            time.sleep(.25)
        check(state == "PREFLIGHT_HELD 2 0 1200", "custody did not hold START: "+state)
        check(probe(r, "rejection") == "CUSTODY_LEASE", "START held for a different reason")
        check(snapshot(r, "HELD", 1) == stages[-1]["after"], "START changed owned state")
        vanilla(r)
        r.require("save-all flush", "saved")
        boot.end(r)
    shutil.copyfile(DATA/"hearthbound_village_economy_v0_23.dat", out/"village.dat")
    return dict(phases=[s["phase"] for s in stages], start=state)


def orphan_snapshot(r):
    r.require(f'execute if data entity {ACTOR} {KEY}{{phase:"HARVESTING",cargo:[{{id:"{SEED}",Count:1b}}]}}', "test passed")
    return dict(actor_uuid=r.require(f"data get entity {ACTOR} UUID", "entity data:"),
                memory=r.require(f"data get entity {ACTOR} {KEY}", "entity data:"))


def exercise_orphan(out, password):
    # A declared synthetic interrupted save exercises a state that normally begins and
    # ends in one native callback. No actual crash during HARVESTING is inferred.
    tag = '{Tags:["cf_custody"],NoAI:1b,NoGravity:1b,PersistenceRequired:1b,ForgeData:{"hearthbound.village_economy.v0_23":{phase:"HARVESTING",cargo:[{id:"minecraft:wheat_seeds",Count:1b}]}}}'
    with server(out, "orphan-setup", "inspect", password) as (boot,r):
        native(r, "preflight", "ADMITTED")
        r.run("summon minecraft:villager 4.5 65 2.5 "+tag)
        before = orphan_snapshot(r)
        native(r, "preflight", "CUSTODY_WORK")
        check(orphan_snapshot(r) == before, "orphan work was rewritten")
        r.require("save-all flush", "saved")
        boot.end(r)
    with server(out, "orphan-reopen", "inspect", password) as (boot,r):
        native(r, "preflight", "CUSTODY_WORK")
        after = orphan_snapshot(r)
        check(after == before, "orphan state changed across reopen")
        vanilla(r)
        boot.end(r)
    save(out/"stages.json", [dict(phase="HARVESTING", before=before, after=after)])
    return dict(phases=["HARVESTING"], origin="synthetic-interrupted-state")


def trial(out, password, scenario, key):
    registry.record(out/"owner.sqlite", "begin-attempt", *key)
    evidence = exercise_farm(out, password) if key[0] == CASES[0] else exercise_orphan(out, password)
    shutil.copyfile(FILES["journal"], out/"final.journal")
    with scenario.open_scheduler(out/"final.journal", key[3]) as owner:
        check((owner.cursor, owner.next_index, owner.pending, len(owner.receipts)) == (-1,0,None,0),
              "admission advanced the crop journal")
    return dict(status="passed", world=key[3], **evidence)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("slot", choices=CASES)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    run(args.slot, args.output.resolve(), CASES, trial, protocol="crop-custody-v1", measurement=Path(__file__))
