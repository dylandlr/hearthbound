"""Native crop START/END and quarantined-prefix trials. Harvest scoring is a later protocol."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
import zipfile

import crop_fixture_registry as registry
from crop_treatment_evidence import (CRASH_BOUNDARIES, WHEAT, crop_states, fixture_sha, registered_subsets,
                                     strict_object, verify, verify_crash_boundary, verify_guard)
from run_cf07_native import FILES, ROOT, WORLD, native, save, server, sha
from run_crop_tick_witness import check, persist, probe, run

SEEDS = (23001, 23002)
MODES = {f"physical-{seed}-{label}": mode for seed in SEEDS for label, mode in
         (("treatment", "treatment"), ("sham", "sham"), ("noevent", "no_event"))}
FAULTS = {"physical-23001-"+label for label in ("cut-0", "cut-1", "cut-3", "drift", "crash-1")}
MODES.update(dict.fromkeys(sorted(FAULTS), "treatment"))
GUARD = "x=-3,y=61,z=-3,dx=9,dy=7,dz=7"
STAGING = WORLD.parent / "physical-witness"
BOUNDARY_FILE = WORLD.parent / "physical-crash-boundary.json"
WHEAT_LOOT = "data/minecraft/loot_tables/blocks/wheat.json"
RULES = {"doMobSpawning":"false", "doTileDrops":"true", "randomTickSpeed":"0", "mobGriefing":"false"}
STAGE_BYTES = 4096


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def inputs(out, r, pid, props, source, cohort):
    cp = ROOT / "build/classpath/runServer_minecraftClasspath.txt"
    paths = {Path(line).resolve() for line in cp.read_text().splitlines() if line.strip()}
    # ForgeGradle also supplies mod dependencies to the live Java launch. Include JARs
    # held by the dedicated server in addition to its generated Minecraft classpath.
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        try:
            target = Path(os.readlink(fd))
        except FileNotFoundError:
            continue
        if target.suffix == ".jar" and target.is_file():
            paths.add(target.resolve())
    debug = (WORLD.parent / "logs/debug.log").read_text(errors="replace")
    discovered = {}
    for name in re.findall(r"Considering mod file candidate (.+?\.jar)$", debug, re.M):
        path = Path(name)
        if path.is_absolute() and path.is_file():
            discovered[path.name] = path.resolve()
    selected = sorted(set(re.findall(r"Selected file (.+?\.jar) for modid (\S+) with version (\S+)", debug)))
    paths.update(discovered[name] for name, _, _ in selected if name in discovered)
    jars, loot = [], []
    for path in sorted(paths):
        if not path.is_file() or path.suffix not in (".jar", ".zip"):
            raise ValueError(f"unresolved native JAR: {path.name}")
        digest = file_hash(path)
        jars.append((path.name, digest))
        with zipfile.ZipFile(path) as jar:
            if WHEAT_LOOT in jar.namelist():
                loot.append((path.name, sha(jar.read(WHEAT_LOOT))))
    check(loot and any("create-" in name.lower() for name, _ in jars), "missing native wheat loot or Create JAR")
    trees = {}
    for rel in ("build/classes/java/main", "build/resources/main", "run/cf07-world/datapacks", "run/config"):
        directory = ROOT / rel
        trees[rel] = {str(p.relative_to(directory)):file_hash(p) for p in sorted(directory.rglob("*")) if p.is_file()}
    check(trees["build/classes/java/main"] and trees["build/resources/main"], "missing compiled mod")
    pack_list = r.run("datapack list enabled").strip()
    check("enabled" in pack_list.lower() and "vanilla" in pack_list, "missing native datapack list")
    build = dict(source=source, properties=props, rules=RULES, selected_mods=selected, jars=sorted(jars), trees=trees, enabled_packs=pack_list)
    measure = {name:file_hash(ROOT / "scripts" / name) for name in (
        "run_crop_treatment.py", "crop_treatment_evidence.py", "run_crop_tick_witness.py",
        "run_cf07_native.py", "event_scenarios.py", "test_event_scheduler_crop_context.py")}
    no_harvest = dict(operation="no-drop AIR at START; no harvest in this protocol", wheat_loot=sorted(loot),
                      datapacks=trees["run/cf07-world/datapacks"], enabled_packs=pack_list)
    save(out/"resources.json", dict(build=build, loot=no_harvest, measurement=measure, fixture=fixture_sha()))
    return cohort, fixture_sha(), sha(canonical(build)), sha(canonical(no_harvest)), sha(canonical(measure))


def wait_for_light(r, minimum_tick=0):
    deadline = time.monotonic() + 20
    while True:
        reply = native(r, "physical-light", r"LIGHT (\d+)((?: \d+){8})")
        tick = int(reply[1])
        values = [int(v) for v in reply[2].split()]
        check(tick <= 1000 and time.monotonic() < deadline, "physical light readiness deadline")
        if min(values) >= 9 and tick >= minimum_tick:
            return dict(tick=tick, lights=values)
        time.sleep(.1)


def verify_template(r, scenario, out, command, stage):
    raw = native(r, command, r"GUARD (.+)")[1].encode()
    persist(out/(stage+".json"), raw)
    verify_guard(json.loads(raw, object_pairs_hook=strict_object), crop_states(scenario, scenario.trial_id, 0))


def setup(r, scenario, out):
    for name, value in RULES.items():
        r.require(f"gamerule {name} {value}", value)
    r.require("forceload add -3 -3 6 4", "force loaded")
    deadline = time.monotonic()+20
    for x,z in ((-3,-3),(-3,4),(6,-3),(6,4)):
        while "test passed" not in r.run(f"execute if loaded {x} 64 {z}").lower():
            check(time.monotonic() < deadline, "fixture guard chunks unavailable")
            time.sleep(.1)

    # Clear only preexisting loose items, before constructing or planting any plot.
    initial = r.run(f"execute if entity @e[type=minecraft:item,{GUARD}]")
    if "test passed" in initial.lower():
        r.require(f"kill @e[type=minecraft:item,{GUARD}]", "killed")
    else:
        check("test failed" in initial.lower(), "unexpected item census response")
    r.require(f"execute unless entity @e[{GUARD}]", "test passed")
    r.require("fill -3 61 -3 6 68 4 minecraft:stone", "successfully filled")
    r.require("fill -2 64 -2 5 67 3 minecraft:air", "successfully filled 192 block")
    r.require("fill -3 68 -3 6 68 4 minecraft:glowstone", "successfully filled 80 block")
    r.require("setblock -1 63 -1 minecraft:water[level=0]", "changed the block")
    r.require("fill 0 63 0 3 63 1 minecraft:farmland[moisture=7]", "successfully filled 8 block")
    r.require("setblock 5 64 3 minecraft:chest[facing=north,type=single,waterlogged=false]", "changed the block")
    r.require("item replace block 5 64 3 container.0 with minecraft:stone 3", "replaced a slot")
    before = wait_for_light(r)
    save(out/"light-before-plant.json", before)
    r.require("fill 0 64 0 3 64 1 minecraft:wheat[age=7]", "successfully filled 8 block")
    verify_template(r, scenario, out, "physical-template", "setup-immediate")
    first = wait_for_light(r)
    settled = wait_for_light(r, first["tick"]+20)
    save(out/"light-after-plant.json", dict(first=first,settled=settled))
    verify_template(r, scenario, out, "physical-template", "setup-settled")


def buffer_header(key):
    _, _, run_id, world, context = key
    return f"HB-PHYSICAL-1\n{world}\n{run_id}\n{context}\n".encode("ascii")


def reserve_buffer(key, stride=STAGE_BYTES):
    header = buffer_header(key)
    with STAGING.open("xb", buffering=0) as f:
        os.posix_fallocate(f.fileno(), 0, 15 * stride)
        check(f.write(header) == len(header), "receiver header short write")
        os.fsync(f.fileno())
    fd = os.open(STAGING.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    check(STAGING.read_bytes() == header.ljust(15*stride, b"\0"), "unexpected staged bytes")


def cold_scene(r, out):
    plots = []
    for x in range(4):
        for z in range(2):
            found = []
            for name, value in (("air",-1), ("wheat[age=6]",6), ("wheat[age=7]",7)):
                if "test passed" in r.run(f"execute if block {x} 64 {z} minecraft:{name}").lower():
                    found.append(value)
            check(len(found) == 1, "unknown cold crop state")
            plots.append(found[0])
            r.require(f"execute if block {x} 63 {z} minecraft:farmland[moisture=7]", "test passed")
    r.require(f"execute unless entity @e[{GUARD}]", "test passed")
    chest = r.require('data get block 5 64 3 Items', 'block data:')
    r.require('execute if data block 5 64 3 Items[{Slot:0b,id:"minecraft:stone",Count:3b}]', "test passed")
    save(out/"cold-scene.json", dict(ages=plots, chest=chest))
    return plots


def retained_state(out, stage):
    directory = out / stage
    directory.mkdir()
    for key, path in FILES.items():
        shutil.copyfile(path, directory/key)
    shutil.copyfile(STAGING, directory/"physical-witness")
    if BOUNDARY_FILE.exists():
        shutil.copyfile(BOUNDARY_FILE, directory / BOUNDARY_FILE.name)
    shutil.copyfile(WORLD/"level.dat", directory/"level.dat")
    identity = WORLD/"data/hearthbound_world_identity_v1.dat"
    shutil.copyfile(identity, directory/identity.name)
    for cx in (-1, 0):
        for cz in (-1, 0):
            region = WORLD / "region" / f"r.{cx // 32}.{cz // 32}.mca"
            with region.open("rb") as stream:
                stream.seek(4 * ((cx % 32) + (cz % 32) * 32))
                entry = stream.read(4)
                offset, sectors = int.from_bytes(entry[:3], "big"), entry[3]
                check(offset >= 2 and sectors, "guard chunk absent from region")
                stream.seek(offset * 4096)
                length = int.from_bytes(stream.read(4), "big")
                check(1 < length <= sectors * 4096 - 4, "invalid region chunk size")
                payload = stream.read(length)
                check(len(payload) == length and payload[0] in (1, 2, 3), "unsupported native chunk")
                persist(directory/f"chunk_{cx}_{cz}.anvil", payload)



def check_attempts(out, r, slot, scenario):
    observed = probe(r, "treatment")
    persist(out / "adapter.txt", observed.encode())
    if scenario.mode != "treatment":
        check(observed == "ABSENT", "control ran the physical adapter")
        return
    case = slot.split("-", 2)[-1]
    count, disposition = {
        "treatment": (4, "COMPLETE"), "cut-0": (0, "CUT_0"), "cut-1": (1, "CUT_1"),
        "cut-3": (3, "CUT_3"), "drift": (1, "DRIFT"), "crash-1": (1, "CUT_1"),
    }[case]
    points = registered_subsets()[scenario.seed, scenario.mode][:count]
    attempts = [f"{x},{y},{z}=true" for x, y, z in points]
    check(json.loads(observed, object_pairs_hook=strict_object) == dict(disposition=disposition, attempts=attempts),
          "adapter attempts disagree with registered case")


def physical_trial(out, password, scenario, key):
    slot, _, _, world, context = key
    failed = slot in FAULTS
    cut = slot.endswith("-crash-1")
    receiver = out / "receiver"
    receiver.mkdir()
    reserve_buffer(key)
    registry.record(out/"owner.sqlite", "begin-attempt", *key)
    previous = "genesis"
    evidence = {}
    nrows = 4 if failed else 14
    with server(out, "observe", "inspect", password) as (boot, r):
        pid = int(native(r, "inspect", "READY")[1])
        for name, value in RULES.items():
            r.require("gamerule "+name, value)
        verify_template(r, scenario, out, "physical-guard", "ready-before-arm")
        check(probe(r, "arm").startswith("RUNNING "), "arm refused")
        deadline = time.monotonic()+110
        for index in range(nrows):
            while True:
                status = probe(r, "status").split()
                if status[0] not in ("RUNNING", "AWAITING_ACK", "AWAITING_FAILURE") or time.monotonic() >= deadline:
                    rejection = probe(r, "rejection")
                    raise ValueError(f"native capture {index}: {status}, rejection={rejection}")
                if int(status[1]) > index:
                    break
                time.sleep(.05)
            raw = probe(r, f"record {index}").encode()
            persist(receiver/f"{index:02}.json", raw)
            start = (index+1)*STAGE_BYTES
            staged = STAGING.read_bytes()[start:start+STAGE_BYTES]
            check(len(raw) < STAGE_BYTES and staged == raw.ljust(STAGE_BYTES,b"\0"), "staged record mismatch")
            previous = verify(raw, index, previous, slot, scenario, world, context)
            if index == 3:
                evidence["start"] = previous
                if failed:
                    check(status[0] == "AWAITING_FAILURE", "partial mutation did not stop")
                check_attempts(out, r, slot, scenario)
                if failed:
                    check(probe(r, "ack "+previous) == "REFUSED", "partial START accepted as APPLIED")
                if cut:
                    boot.end(r, pid)
                    break
            if index == 7:
                evidence["end"] = previous
            command = "ack-failed" if failed and index == 3 else "ack"
            check(probe(r, f"{command} {previous}") == f"ACK {index+1}", "missing native ACK")
        if not cut:
            final_state = probe(r, "status").split()
            check(final_state[:3] == (["QUARANTINED","4","4"] if failed else ["COMPLETE","14","14"]),
                  "unexpected final hook disposition")
            boot.end(r)
    retained_state(out, "stopped")
    with scenario.open_scheduler(out/"stopped/journal", world) as owner:
        receipts = owner.receipts
        if cut:
            check(owner.pending and owner.pending.recovery_required and not owner.pending.executable
                  and not receipts, "interrupted START was reissued or settled")
        else:
            check(owner.pending is None, "unexpected pending intent")
            expected = [] if scenario.mode == "no_event" else (
                [("FAILED",None,evidence["start"])] if failed else
                [("APPLIED",1200,evidence["start"]), ("APPLIED",1240,evidence["end"])])
            check([(rr.outcome,rr.effect_tick,rr.evidence_id) for rr in receipts] == expected,
                  "receipt outcomes, ticks or witnesses disagree")
    with server(out, "cold", "inspect", password) as (boot, r):
        wanted = "ACTIVE" if failed else ("FIXTURE" if scenario.mode == "no_event" else "ENDED")
        native(r, "reservation-status", f"OWNER {context} {wanted} 8")
        check(probe(r,"arm").startswith(("REFUSED","LATE_ARM")), "cold replay admitted")
        cold_raw = native(r, "physical-guard", r"GUARD (.+)")[1].encode()
        persist(out/"cold-guard.json", cold_raw)
        if not cut:
            verify_guard(json.loads(cold_raw, object_pairs_hook=strict_object), crop_states(scenario, slot, 3))
        ages = cold_scene(r, out)
        if not cut:
            check(ages == [int(plot.split(",")[3]) for plot in json.loads(raw)["plots"]],
                  "post-stop blocks differ from final verified native scene")
        boot.end(r)
    retained_state(out, "cold-state")
    for name in (*FILES, "physical-witness"):
        check((out/"cold-state"/name).read_bytes() == (out/"stopped"/name).read_bytes(), "reopen altered "+name)
    return dict(status="passed", world=world, seed=scenario.seed, mode=scenario.mode, captured=nrows,
                scheduler_receipts=len(receipts), quarantined=failed, killed_before_ack=cut,
                cold_ages=ages, harvest_performed=False)


def interrupted_frames(staged, key, scenario):
    slot, _, _, world, context = key
    check(len(staged) == 15 * STAGE_BYTES and staged[:STAGE_BYTES] == buffer_header(key).ljust(STAGE_BYTES, b"\0"),
          "invalid physical receiver size or enrollment")
    check(not any(staged[4 * STAGE_BYTES:]), "unexpected START AFTER or later witness")
    previous = "genesis"
    frames = []
    for index in range(3):
        row = staged[(index + 1) * STAGE_BYTES:(index + 2) * STAGE_BYTES].rstrip(b"\0")
        previous = verify(row, index, previous, slot, scenario, world, context)
        frames.append(row)
    return frames


def crash_boundary_trial(out, password, scenario, key):
    slot, _, run_id, world, context = key
    check(not BOUNDARY_FILE.exists(), "prior crash diagnostic")
    receiver = out / "receiver"
    receiver.mkdir()
    reserve_buffer(key)
    registry.record(out / "owner.sqlite", "begin-attempt", *key)
    with server(out, "observe", "inspect", password) as (boot, r):
        pid = int(native(r, "inspect", "READY")[1])
        r.require("save-off", "automatic saving is now disabled")
        r.require("save-off", "saving is already turned off")
        for name, value in RULES.items():
            r.require("gamerule " + name, value)
        retained_state(out, "pre-arm-disk")
        verify_template(r, scenario, out, "physical-guard", "ready-before-arm")
        check(probe(r, "arm").startswith("RUNNING "), "arm refused")
        # The server thread parks at the registered boundary. RCON cannot service a query there.
        deadline = time.monotonic() + 110
        while not BOUNDARY_FILE.exists():
            check(boot.process.poll() is None and time.monotonic() < deadline, "native crash boundary missing")
            time.sleep(.05)
        # The server links a fully written file. Flush the directory from the observing process
        # too, since the link can be visible before the publishing thread finishes its own fsync.
        parent_fd = os.open(BOUNDARY_FILE.parent, os.O_DIRECTORY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
        raw = BOUNDARY_FILE.read_bytes()
        persist(out / BOUNDARY_FILE.name, raw)
        live = verify_crash_boundary(raw, slot, scenario, world, context)
        boot.end(r, pid)
        save(out / "kill.json", dict(signal="SIGKILL", server_pid=pid, gradle_exit_code=boot.process.returncode,
                                    boundary_sha256=sha(raw)))
        check(BOUNDARY_FILE.read_bytes() == raw, "native boundary expired before the process kill")

    retained_state(out, "stopped")
    stopped = out / "stopped"
    frames = interrupted_frames((stopped / "physical-witness").read_bytes(), key, scenario)
    for index, row in enumerate(frames):
        persist(receiver / f"{index:02}.json", row)
    start = scenario.schedule.timeline[0]
    with scenario.open_scheduler(stopped / "journal", world) as owner:
        pending = owner.pending
        check(pending and pending.recovery_required and not pending.executable and pending.index == 0
              and pending.observed_tick == start.tick and pending.transition.phase == "start"
              and pending.transition.transition_id == f"{world}:{run_id}:{start.transition_id}"
              and not owner.receipts, "interrupted START was changed or settled")
    names = ["level.dat", *(f"chunk_{x}_{z}.anvil" for x in (-1, 0) for z in (-1, 0))]
    same = {name: (out / "pre-arm-disk" / name).read_bytes() == (stopped / name).read_bytes() for name in names}
    save(out / "disk-comparison.json", same)
    check(all(same.values()), "world or guard chunks changed on disk during the save-disabled interval")

    with server(out, "cold", "inspect", password) as (boot, r):
        owner_reply = native(r, "reservation-status", f"OWNER {context} ACTIVE 8")
        rearm = probe(r, "arm")
        save(out / "cold-admission.json", dict(owner=owner_reply[0], rearm=rearm))
        check(rearm == "REFUSED java.io.IOException: fixture has transition history",
              "cold server did not refuse rearm on the retained claim")
        verify_template(r, scenario, out, "physical-guard", "cold-guard")
        ages = cold_scene(r, out)
        check(ages == [7] * 8, "cold plots differ from the last saved template")
        boot.end(r)
    retained_state(out, "cold-state")
    for name in (*FILES, "physical-witness"):
        check((out / "cold-state" / name).read_bytes() == (stopped / name).read_bytes(), "reopen altered " + name)
    check(BOUNDARY_FILE.read_bytes() == raw, "reopen changed the diagnostic")
    enrollment = registry.inspect(out / "owner.sqlite", slot)
    check(tuple(enrollment[k] for k in ("trial", "cohort", "run", "world", "context", "attempted")) == (*key, 1),
          "registry no longer owns the single attempt")
    return dict(status="passed", world=world, seed=scenario.seed, mode=scenario.mode,
                boundary=CRASH_BOUNDARIES[slot], live_mature=sum(block == WHEAT for block in live.values()),
                cold_ages=ages, captured=len(frames), external_copies_after_kill=len(frames),
                acknowledged=0, scheduler_receipts=0,
                pending_start=True, claim="ACTIVE", rearm=rearm, harvest_performed=False)


def trial(out, password, scenario, key):
    try:
        if key[0] in CRASH_BOUNDARIES:
            return crash_boundary_trial(out, password, scenario, key)
        return physical_trial(out, password, scenario, key)
    except Exception:
        # The server context manager has stopped its process before this snapshot.
        failed = out / "failure-state"
        failed.mkdir()
        for path in (*FILES.values(), STAGING, BOUNDARY_FILE):
            if path.exists():
                shutil.copyfile(path, failed/path.name)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot", choices=(*MODES, *CRASH_BOUNDARIES))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    modes = dict.fromkeys(CRASH_BOUNDARIES, "treatment") if args.slot in CRASH_BOUNDARIES else MODES
    protocol = "crop-physical-crash-boundaries-v1" if args.slot in CRASH_BOUNDARIES else "crop-physical-start-v1"
    run(args.slot, args.output.resolve(), list(modes), trial, modes=modes, protocol=protocol,
        seeds={k:int(k.split("-")[1]) for k in modes}, resource_inputs=inputs, build_fixture=setup,
        measurement=Path(__file__))
