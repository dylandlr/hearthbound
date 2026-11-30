"""Offline CF-14 replay from the stopped save, parked JVM diagnostic and cold RCON trace."""
import argparse
import ast
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import struct
from tempfile import TemporaryDirectory
import zlib

from crop_fixture_registry import world_id
from crop_treatment_evidence import (AIR, CELLS, CRASH_BOUNDARIES, PLOTS, WHEAT, baseline,
                                     fixture_sha, strict_object, verify, verify_guard)
from event_scenarios import Scenario
from run_colony_reliability_trial import NbtReader
from test_event_scheduler_crop_context import fixture, oracle

CHUNKS = [(x, z) for x in (-1, 0) for z in (-1, 0)]
MARKER = "physical-crash-boundary.json"
SEGMENT = 4096
REARM = "REFUSED java.io.IOException: fixture has transition history"
MEASUREMENTS = {"run_crop_treatment.py", "crop_treatment_evidence.py", "run_crop_tick_witness.py",
                "run_cf07_native.py", "event_scenarios.py", "test_event_scheduler_crop_context.py"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(raw):
    return json.loads(raw, object_pairs_hook=strict_object)


def read_json(path):
    return load(path.read_bytes())


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("ascii")


def enrollment(directory, source, slot):
    cohort = (directory / "cohort.json").read_bytes()
    expected = {s: Scenario(fixture(), 23001, "treatment", s) for s in CRASH_BOUNDARIES}
    require(load(cohort) == dict(protocol="crop-physical-crash-boundaries-v1", source=source,
                                 seed=23001, slots=list(expected),
                                 manifests={s: sc.manifest_digest for s, sc in expected.items()}),
            "cohort or scenario digests differ from declared inputs")
    for name, sc in expected.items():
        require((directory / "manifests" / name).read_bytes() == sc.manifest, "changed manifest")
    sc = expected[slot]
    world, cohort_sha, template, build, loot, measure, context = (directory / "binding").read_text().splitlines()
    world_id(world)
    resources = read_json(directory / "resources.json")
    require(cohort_sha == sha(cohort) and template == resources["fixture"] == fixture_sha(), "fixture enrollment")
    require([build, loot, measure] == [sha(canonical(resources[k])) for k in ("build", "loot", "measurement")]
            and resources["build"]["source"] == source, "changed resource bindings")
    measurement = resources["measurement"]
    require(set(measurement) == MEASUREMENTS and all(
        sha(Path(__file__).with_name(name).read_bytes()) == digest for name, digest in measurement.items()),
            "receiver differs from the enrolled measurement")
    sidecar, points = oracle(sc, world, (cohort_sha, template, build, loot, measure))
    require(context == sha(sidecar) and (directory / "ready/cf07-context").read_bytes() == sidecar,
            "foreign native context or selected blocks")
    with sqlite3.connect((directory / "owner.sqlite").resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT trial,cohort,run,world,context,attempted FROM slots ORDER BY trial").fetchall()
    require(rows == [(s, cohort_sha, expected[s].journal_run_id, world if s == slot else None,
                      context if s == slot else None, int(s == slot)) for s in sorted(expected)], "registry mismatch")
    return sc, world, context, sidecar, [(p.x, p.y, p.z) for p in points]


def verify_prefix(staged, external, sc, world, context):
    require(len(external) == 3 and len(staged) == 15 * SEGMENT, "expected exactly three staged captures")
    header = f"HB-PHYSICAL-1\n{world}\n{sc.journal_run_id}\n{context}\n".encode("ascii")
    require(staged[:SEGMENT] == header.ljust(SEGMENT, b"\0"), "foreign staging header")
    require(not any(staged[4 * SEGMENT:]), "an AFTER frame or later bytes exist")
    previous = "genesis"
    for i, raw in enumerate(external):
        require(staged[(i+1)*SEGMENT:(i+2)*SEGMENT] == raw.ljust(SEGMENT, b"\0"), "external row differs from disk")
        previous = verify(raw, i, previous, sc.trial_id, sc, world, context)
    return previous


def diagnostic(raw, sc, world, context, subset):
    require(0 < len(raw) <= SEGMENT, "diagnostic too large")
    record = load(raw)
    live = dict.fromkeys(PLOTS, WHEAT)
    first = sc.trial_id == "physical-23001-crash-before-write"
    attempted = [] if first else subset
    live.update(dict.fromkeys(attempted, AIR))
    verify_guard(record.pop("guard", None), live)
    expected = dict(version=1, tick=1200, slot=sc.trial_id, world=world, run=sc.journal_run_id,
                    context=context, dimension="minecraft:overworld",
                    transition=f"{world}:{sc.journal_run_id}:{sc.schedule.timeline[0].transition_id}",
                    boundary=CRASH_BOUNDARIES[sc.trial_id], attempts=[f"{x},{y},{z}=true" for x, y, z in attempted])
    require(canonical(record) == canonical(expected), "diagnostic position, transition, or write order differs")
    return sum(block == WHEAT for block in live.values())


class ChunkReader(NbtReader):
    """Retain the unsigned longs in Anvil block-state storage."""
    def value(self, kind, depth=0):
        if kind != 12:
            return super().value(kind, depth)
        count = self.number("i")
        require(depth <= 64 and 0 <= count <= 4_000_000, "invalid packed array")
        return struct.unpack(f">{count}Q", self.take(8*count))


def block(section, x, y, z):
    palette = section["palette"]
    require(0 < len(palette) <= 4096, "invalid chunk palette")
    index = 0
    if len(palette) > 1:
        width = max(4, (len(palette)-1).bit_length())
        per_long = 64 // width
        packed = section["data"]
        require(len(packed) == (4096 + per_long-1)//per_long, "invalid packed section")
        coordinate = (y % 16)*256 + (z % 16)*16 + x % 16
        index = (packed[coordinate//per_long] >> ((coordinate % per_long)*width)) & ((1 << width)-1)
    state = palette[index]
    properties = state.get("Properties", {})
    return state["Name"] + ("[" + ",".join(k+"="+properties[k] for k in sorted(properties)) + "]" if properties else "")


def check_saved_chunk(chunk, cx, cz, *, empty_plots=False):
    require((chunk["xPos"], chunk["zPos"]) == (cx, cz), "wrong guard chunk")
    sections = {s["Y"]: s["block_states"] for s in chunk["sections"] if "block_states" in s}
    for x, y, z in CELLS:
        if (x//16, z//16) == (cx, cz):
            expected = AIR if empty_plots and (x, y, z) in PLOTS else baseline((x, y, z))
            require(block(sections[y//16], x, y, z) == expected, f"saved guard differs at {x},{y},{z}")


def check_saved_template(directory, world, seed, *, empty_plots=False):
    identity = NbtReader(gzip.decompress((directory / "hearthbound_world_identity_v1.dat").read_bytes())).root()
    level = NbtReader(gzip.decompress((directory / "level.dat").read_bytes())).root()
    require(identity["data"]["worldUuid"] == world and level["Data"]["WorldGenSettings"]["seed"] == seed,
            "foreign saved world")
    entities = []
    for cx, cz in CHUNKS:
        payload = (directory / f"chunk_{cx}_{cz}.anvil").read_bytes()
        decoder = {1: gzip.decompress, 2: zlib.decompress, 3: bytes}.get(payload[0])
        require(decoder is not None, "unsupported region encoding")
        chunk = ChunkReader(decoder(payload[1:])).root()
        check_saved_chunk(chunk, cx, cz, empty_plots=empty_plots)
        entities.extend(be for be in chunk["block_entities"] if (be["x"], be["y"], be["z"]) in CELLS)
    require(len(entities) == 1, "unexpected saved block entities")
    chest = entities[0]
    require((chest["x"], chest["y"], chest["z"], chest["id"]) == (5, 64, 3, "minecraft:chest") and
            chest["Items"] == [{"Slot": 0, "id": "minecraft:stone", "Count": 3}], "saved chest differs")
    extras = set(chest) - {"x", "y", "z", "id", "Items", "keepPacked"}
    require(all(k in ("ForgeData", "ForgeCaps") and chest[k] == {} for k in extras), "unexpected chest metadata")


def check_ownership(directory, sc, world, context, sidecar):
    ready = directory / "ready"
    pre = directory / "pre-arm-disk"
    stopped = directory / "stopped"
    cold = directory / "cold-state"
    start = sc.schedule.timeline[0]
    transition = f"{world}:{sc.journal_run_id}:{start.transition_id}"
    claim = "\t".join(("FIXTURE", "v1", world, sc.journal_run_id, context, sc.manifest_digest, "treatment")).encode("ascii")
    fixture_claim = claim + b"\t" + sha(claim).encode() + b"\n"
    active = ("ACTIVE\t"+transition).encode("ascii")
    active_claim = fixture_claim + active + b"\t" + sha(fixture_claim+active).encode() + b"\n"
    require((ready / "cf07-reservations").read_bytes() == (pre / "reservations").read_bytes() == fixture_claim
            and (stopped / "reservations").read_bytes() == active_claim, "wrong fixture or ACTIVE claim")
    marker = (ready / "hearthbound_cf07_v1.dat").read_bytes()
    require(NbtReader(gzip.decompress(marker)).root()["data"] ==
            dict(world=world, run=sc.journal_run_id, digest=context, state="READY"), "foreign READY marker")
    for stage in (pre, stopped, cold):
        require((stage / "sidecar").read_bytes() == sidecar and (stage / "marker").read_bytes() == marker,
                "saved context or marker changed")
    for field in ("reservations", "journal", "physical-witness", MARKER):
        require((stopped / field).read_bytes() == (cold / field).read_bytes(), "cold reopen altered " + field)
    require((directory / MARKER).read_bytes() == (stopped / MARKER).read_bytes(), "parked diagnostic replaced")
    require((ready / "cf07-journal").read_bytes() == (pre / "journal").read_bytes(), "READY journal changed")
    check_journals((pre / "journal").read_bytes(), (stopped / "journal").read_bytes(), sc, world)


def check_journals(initial, pending, sc, world):
    transition = f"{world}:{sc.journal_run_id}:{sc.schedule.timeline[0].transition_id}"
    with TemporaryDirectory() as temporary:
        # Generate the exact journal bytes without writing into the archived save.
        journal = Path(temporary) / "journal"
        with sc.create_scheduler(journal, world) as owner:
            require(journal.read_bytes() == initial, "unexpected journal before arming")
            owner.poll(1200)
        require(journal.read_bytes() == pending, "journal is not the sole exact START PREPARE")
        with sc.open_scheduler(journal, world) as owner:
            require(not owner.receipts and owner.pending.recovery_required and not owner.pending.executable and
                    owner.pending.transition.transition_id == transition, "pending transition is not quarantined")


def transcript_calls(path):
    calls = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("MULTI_CITIZEN_RCON "):
            command, response = line.split(" command=", 1)[1].split(" response=", 1)
            calls.append((ast.literal_eval(command), ast.literal_eval(response).strip()))
    return calls


def check_trace(directory, calls, context):
    def entries(command):
        return [(i, response) for i, (cmd, response) in enumerate(calls) if cmd == command]
    saves = entries("save-off")
    require(len(saves) == 2 and saves[1][0] == saves[0][0]+1 and [v for _,v in saves] ==
            ["Automatic saving is now disabled", "Saving is already turned off"], "save-off confirmation missing")
    arm, reopen = entries("hb-tick arm")
    native, = entries("hb-cf07 inspect")
    owner, = entries("hb-cf07 reservation-status")
    require(native[0] < saves[0][0] < saves[1][0] < arm[0] and arm[0]+1 == owner[0] and owner[0]+1 == reopen[0],
            "unexpected process boundary or RCON acknowledgement")
    old_pid = re.fullmatch(r"CF07 READY pid=(\d+)", native[1])
    new_pid = re.fullmatch(rf"CF07 OWNER {context} ACTIVE 8 pid=(\d+)", owner[1])
    require(old_pid and new_pid and old_pid[1] != new_pid[1] and
            re.fullmatch(r"CFT RUNNING \d+", arm[1]) and reopen[1] == "CFT "+REARM, "cold identity or refusal")
    admission = read_json(directory / "cold-admission.json")
    require(admission == dict(owner=owner[1], rearm=REARM), "cold replies disagree")
    guards = entries("hb-cf07 physical-guard")
    require(len(guards) == 2 and saves[1][0] < guards[0][0] < arm[0] and guards[1][0] == reopen[0]+1, "guard order")
    for (_, response), filename, process in zip(guards, ["ready-before-arm.json", "cold-guard.json"],
                                                 [old_pid[1], new_pid[1]], strict=True):
        raw = (directory / filename).read_bytes()
        require(response == "CF07 GUARD "+raw.decode("utf-8")+" pid="+process, "guard and trace differ")
        verify_guard(load(raw), dict.fromkeys(PLOTS, WHEAT))
    require(not any(cmd.startswith("hb-tick ack") for cmd, _ in calls), "unexpected receiver ACK")
    kill = read_json(directory / "kill.json")
    require(set(kill) == {"signal", "server_pid", "gradle_exit_code", "boundary_sha256"}
            and type(kill["server_pid"]) is int and kill["server_pid"] == int(old_pid[1])
            and kill["signal"] == "SIGKILL" and type(kill["gradle_exit_code"]) is int and kill["gradle_exit_code"] != 0
            and kill["boundary_sha256"] == sha((directory / MARKER).read_bytes()), "incorrect kill record")
    cold_scene = read_json(directory / "cold-scene.json")
    require(cold_scene["ages"] == [7]*8 and ("data get block 5 64 3 Items", cold_scene["chest"].strip()) in calls[reopen[0]:],
            "cold native scene disagrees with trace")
    return int(old_pid[1]), int(new_pid[1])


def replay(directory, slot, source, transcript):
    require(re.fullmatch(r"[0-9a-f]{40}", source) and slot in CRASH_BOUNDARIES, "invalid expected source or slot")
    sc, world, context, sidecar, selected = enrollment(directory, source, slot)
    names = sorted(p.name for p in (directory / "receiver").iterdir())
    require(names == ["00.json", "01.json", "02.json"], "receiver has missing or extra frames")
    external = [(directory / "receiver" / n).read_bytes() for n in names]
    staged = (directory / "stopped/physical-witness").read_bytes()
    verify_prefix(staged, external, sc, world, context)
    require((directory / "pre-arm-disk/physical-witness").read_bytes() ==
            staged[:SEGMENT].ljust(len(staged), b"\0"), "staging was populated before arming")
    live_mature = diagnostic((directory / MARKER).read_bytes(), sc, world, context, selected)
    check_ownership(directory, sc, world, context, sidecar)
    for name in ["level.dat"] + [f"chunk_{x}_{z}.anvil" for x, z in CHUNKS]:
        require((directory / "stopped" / name).read_bytes() == (directory / "pre-arm-disk" / name).read_bytes(),
                "unsaved interval changed " + name)
    for name in ("stopped", "cold-state"):
        check_saved_template(directory / name, world, sc.seed)
    old_pid, new_pid = check_trace(directory, transcript_calls(transcript), context)
    return dict(source=source, slot=slot, world=world, boundary=CRASH_BOUNDARIES[slot], live_mature=live_mature,
                saved_mature=8, cold_mature=8, staged_records=3, start_after_records=0, scheduler_receipts=0,
                reservation="ACTIVE", interrupted_pid=old_pid, reopened_pid=new_pid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--slot", choices=CRASH_BOUNDARIES, required=True)
    parser.add_argument("--transcript", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(replay(args.evidence, args.slot, args.source, args.transcript), indent=2))
