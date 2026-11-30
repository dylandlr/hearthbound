"""Run one effects-disabled timing slot with native READY enrollment and a separate receiver."""
import argparse
import errno
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

import crop_fixture_registry as registry
from crop_tick_evidence import CASES, verify
from event_scenarios import Config, Scenario
from run_cf07_native import (CONFIG, INPUT, ROOT, SEED, native, oracle, plots, prepare_plots, prepare_world,
                             save, server, sha, stopped)


def probe(rcon, command):
    ans = rcon.run("hb-tick " + command).strip()
    if not ans.startswith("CFT "):
        raise ValueError(f"unexpected reply {ans}")
    return ans[4:]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def vanilla(rcon):
    plots(rcon)
    for x in range(4):
        for z in range(2):
            rcon.require(f"execute if block {x} 63 {z} minecraft:farmland[moisture=7]", "test passed")
    rcon.require("execute if data block 5 64 3 Items[{Slot:0b,id:\"minecraft:stone\",Count:3b}]", "test passed")
    rcon.require("execute unless entity @e[type=item,x=-3,y=61,z=-3,dx=9,dy=7,dz=7]", "test passed")


def persist(path, payload):
    with path.open("xb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    directory = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def run(slot, out, cases=CASES, sham_trial=None, *, configs=None, protocol=None, measurement=None, setup=None, modes=None,
        seeds=None, resource_inputs=None, build_fixture=None):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    check(commit == os.environ["HEARTHBOUND_EXPECTED_COMMIT"] and slot == os.environ["HEARTHBOUND_TICK_SLOT"],
          "workflow and checkout disagree")
    if configs is None:
        default = Config.from_bytes(CONFIG.read_bytes())
        configs = dict.fromkeys(cases, default)
    if measurement is None:
        measurement = ROOT / "scripts/run_crop_sham.py" if sham_trial else Path(__file__)
    if modes is None:
        modes = dict.fromkeys(cases, "sham" if sham_trial else "no_event")
    if seeds is None:
        seeds = dict.fromkeys(cases, SEED)
    scenarios = {k: Scenario(configs[k], seeds[k], modes[k], k) for k in cases}
    s = scenarios[slot]
    plan = dict(protocol=protocol or ("crop-sham-v1" if sham_trial else "crop-tick-witness-v1"), source=commit, seed=SEED, slots=cases,
                manifests={k: v.manifest_digest for k, v in scenarios.items()})
    if len(set(seeds.values())) > 1:
        del plan["seed"]
        plan["seeds"] = seeds
    save(out / "cohort.json", plan)
    manifests = out / "manifests"
    manifests.mkdir()
    for k, v in scenarios.items():
        (manifests / k).write_bytes(v.manifest)
    cohort = sha((out / "cohort.json").read_bytes())
    db = out / "owner.sqlite"
    registry.declare(db, cohort, manifests.iterdir())
    result = dict(slot=slot, source=commit, run_id=os.environ.get("GITHUB_RUN_ID"),
                  attempt=os.environ.get("GITHUB_RUN_ATTEMPT"), status="started")
    save(out / "result.json", result)
    try:
        props, password = prepare_world(s)
        resources = (cohort, s.config.digest, sha((commit + "\n" + props).encode()),
                     sha(b"no-event witness, no harvesting v1\n"), sha(measurement.read_bytes()))
        with server(out, "setup", "setup", password) as (boot, r):
            identity = native(r, "identity", r"identity ([0-9a-f-]{36})")
            world = identity[1]
            if resource_inputs is not None:
                resources = resource_inputs(out, r, int(identity[2]), props, commit, cohort)
            canonical, _ = oracle(s, world, resources)
            key = (slot, cohort, s.journal_run_id, world, sha(canonical))
            registry.record(db, "enroll", *key)
            (INPUT / "binding").write_text("\n".join((world, *resources, key[-1], "")))
            shutil.copyfile(INPUT / "binding", out / "binding")
            result["world"] = world
            if build_fixture is None:
                prepare_plots(r)
                r.run("forceload add -3 -3 6 4")
                r.run("setblock 5 64 3 minecraft:chest")
                r.run("item replace block 5 64 3 container.0 with minecraft:stone 3")
                r.run("kill @e[type=item,x=-3,y=61,z=-3,dx=9,dy=7,dz=7]")
                vanilla(r)
            else:
                build_fixture(r, s, out)
            if setup is not None:
                setup(r, s)
            native(r, "incomplete", "incomplete")
            r.require("save-all flush", "saved")
            boot.end(r)
        stopped(out, "incomplete", 1, s, key, canonical)
        with server(out, "publish", "publish", password) as (boot, r):
            for step in ("sidecar", "journal", "ready"):
                native(r, step, step)
            r.require("save-all flush", "saved")
            boot.end(r)
        original = stopped(out, "ready", 4, s, key, canonical)
        if sham_trial:
            result.update(sham_trial(out, password, s, key))
            return
        copies = out / "receiver"
        copies.mkdir()
        with server(out, "observe", "inspect", password) as (boot, r):
            native(r, "inspect", "READY")
            vanilla(r)
            if slot == "border-hold":
                native(r, "preflight", "ADMITTED")
                r.run("worldborder center 0 0")
                r.run("worldborder set 4")
                native(r, "preflight", "BOUNDS")
            if slot == "late-arm":
                deadline = time.monotonic() + 100
                while int(re.search(r"(\d+)\D*$", r.run("time query gametime"))[1]) <= 1000:
                    check(time.monotonic() < deadline, "late-arm clock timeout")
                    time.sleep(1)
            registry.record(db, "begin-attempt", *key)
            status, tick = probe(r, "arm").split()
            result["armed_at"] = int(tick)
            check((status == "LATE_ARM" and int(tick) > 1000) if slot == "late-arm"
                  else (status == "RUNNING" and int(tick) <= 1000), "arm or clock mismatch")
            deadline = time.monotonic() + 125
            while True:
                state, count, ack, seen = probe(r, "status").split()
                if state != "RUNNING":
                    break
                check(time.monotonic() < deadline, "native witness deadline")
                time.sleep(1)
            want, captured, stored, acknowledged = CASES[slot]
            check(int(count) == captured and int(ack) == 0, "wrong pre-receipt prefix")
            previous = "genesis"
            for i in range(captured):
                raw = probe(r, f"record {i}").encode("utf-8")
                digest = verify(raw, i, previous, slot, world, s.journal_run_id, key[-1])
                if slot == "receiver-failure" and i == stored:
                    try:
                        with open("/dev/full", "wb", buffering=0) as full:
                            full.write(raw)
                    except OSError as exc:
                        check(exc.errno == errno.ENOSPC, "wrong receiver failure")
                        result["write_errno"] = exc.errno
                    else:
                        raise ValueError("capacity fault missing")
                    check(probe(r, "receiver-failed") == want, "receiver failure not held")
                    break
                persist(copies / f"{i:02d}.json", raw)
                previous = digest
                if i < acknowledged:
                    check(probe(r, "ack " + digest) == f"ACK {i+1}", "receiver acknowledgement")
                if i == 0:
                    check(probe(r, "ack " + "0"*64) == "REFUSED", "unbound ACK accepted")
            final, nf, nacks, last = probe(r, "status").split()
            check((final, int(nf), int(nacks), len(list(copies.iterdir()))) ==
                  (want, captured, acknowledged, stored), "unexpected terminal evidence")
            if slot == "border-hold":
                check(probe(r, "rejection") == "BOUNDS", "wrong no-event refusal")
                check(int(last) == 1200, "no-event admission checked on wrong tick")
            if slot.startswith("miss-"):
                check(int(last) == (1201 if slot == "miss-start" else 1241), "miss reported on wrong tick")
            check(probe(r, "arm") == "REFUSED", "second arm accepted")
            vanilla(r)
            boot.end(r)
        check(stopped(out, "final", 4, s, key, canonical, attempted=1) == original, "publication changed")
        result.update(status="passed", disposition=final, captured=captured, durable=stored, acked=acknowledged,
                      last_observed_tick=int(last))
    except Exception as exc:
        result.update(status="failed", error=repr(exc))
        raise
    finally:
        save(out / "result.json", result)
        print("CROP_TICK_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("slot", choices=CASES)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    run(args.slot, args.output.resolve())
