"""Independently replay physical crop observations at the seven scheduled boundaries."""
import base64
import hashlib
import json
import math
import uuid
from functools import lru_cache
from pathlib import Path

from crop_tick_evidence import TICKS

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/crop_context"
CELLS = tuple((x, y, z) for x in range(-3, 7) for y in range(61, 69) for z in range(-3, 5))
PLOTS = tuple((x, 64, z) for x in range(4) for z in range(2))
WHEAT = "minecraft:wheat[age=7]"
AIR = "minecraft:air"
STOCK = ["0,minecraft:stone,3"]
CRASH_BOUNDARIES = {
    "physical-23001-crash-before-write": "before-first-write",
    "physical-23001-crash-before-after": "after-full-before-witness",
}


def baseline(pos):
    x, y, z = pos
    if y == 68:
        return "minecraft:glowstone"
    if pos in PLOTS:
        return WHEAT
    if (x, y + 1, z) in PLOTS:
        return "minecraft:farmland[moisture=7]"
    if pos == (-1, 63, -1):
        return "minecraft:water[level=0]"
    if pos == (5, 64, 3):
        return "minecraft:chest[facing=north,type=single,waterlogged=false]"
    if x in (-3, 6) or z in (-3, 4) or y <= 63:
        return "minecraft:stone"
    return AIR


@lru_cache(maxsize=1)
def fixture_sha():
    rows = ["hearthbound:crop-guard-template:v1", "scope\t-3\t61\t-3\t6\t68\t4"]
    rows.extend(f"{x}\t{y}\t{z}\t{baseline((x, y, z))}" for x, y, z in CELLS)
    rows.extend(["chest\t5\t64\t3\t0\tminecraft:stone\t3", "entities\t0", "minimum-block-light\t9"])
    return hashlib.sha256(("\n".join(rows) + "\n").encode("ascii")).hexdigest()


@lru_cache(maxsize=1)
def registered_subsets():
    entries = {}
    for line in (FIXTURES / "expected.tsv").read_text(encoding="ascii").splitlines():
        seed, mode, _, _, positions = line.split("\t")
        entries[int(seed), mode] = tuple(tuple(map(int, p.split(","))) for p in positions.split(";"))
    return entries


HARVEST_MODES = {f"physical-{seed}-harvest-{label}": mode for seed in (23001, 23002)
                 for label, mode in (("treatment", "treatment"), ("sham", "sham"), ("noevent", "no_event"))}


def crop_states(scenario, slot, index):
    seed = scenario.seed
    prefix = f"physical-{seed}-"
    if not slot.startswith(prefix) or scenario.trial_id != slot or seed not in (23001, 23002):
        raise ValueError("unregistered physical slot")
    case = slot[len(prefix):]
    is_fault = case in ("cut-0", "cut-1", "cut-3", "crash-1", "drift")
    if slot in HARVEST_MODES:
        mode = HARVEST_MODES[slot]
    elif slot in CRASH_BOUNDARIES:
        if not 0 <= index < 3:
            raise ValueError("the crash precedes the START AFTER observation")
        mode = "treatment"
    elif is_fault:
        if seed != 23001 or index > 3:
            raise ValueError("unexpected fault cohort or chronology")
        mode = "treatment"
    elif case in ("treatment", "sham", "noevent"):
        mode = "no_event" if case == "noevent" else case
    else:
        raise ValueError("unknown physical case")
    if scenario.mode != mode:
        raise ValueError("manifest arm differs from slot")

    selected = registered_subsets()[seed, mode]
    states = dict.fromkeys(PLOTS, WHEAT)
    if index >= 3 and mode == "treatment":
        count = {"cut-0": 0, "cut-1": 1, "cut-3": 3, "crash-1": 1, "drift": 1}.get(case, 4)
        states.update(dict.fromkeys(selected[:count], AIR))
        if case == "drift":
            states[selected[1]] = "minecraft:wheat[age=6]"
    if slot in HARVEST_MODES and index >= 11:
        return dict.fromkeys(PLOTS, AIR)
    return states


def strict_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate witness field")
    return obj


def verify_guard(guard, states):
    expected_keys = {"version", "template", "palette", "blocks", "blockEntities", "entities", "light", "rejection"}
    if type(guard) is not dict or guard.keys() != expected_keys or type(guard["version"]) is not int:
        raise ValueError("invalid guard shape")
    reason = next((f"GUARD_BLOCK {x} {y} {z}" for (x, y, z), state in states.items()
                   if state == "minecraft:wheat[age=6]"), "")
    if guard["version"] != 1 or guard["template"] != fixture_sha() or guard["rejection"] != reason:
        raise ValueError("invalid guard identity or capture")
    expected_states = [states[p] if p in states else baseline(p) for p in CELLS]
    palette = list(dict.fromkeys(expected_states))
    indices = {state: i for i, state in enumerate(palette)}
    blocks = base64.b64encode(bytes(indices[s] for s in expected_states)).decode("ascii")
    if guard["palette"] != palette or guard["blocks"] != blocks:
        raise ValueError("physical block states differ from the registered guard")
    chest = {"x": 5, "y": 64, "z": 3, "type": "minecraft:chest", "stock": STOCK, "extra": False}
    if guard["entities"] != [] or guard["blockEntities"] != [chest]:
        raise ValueError("unexpected entity or inventory")
    observed = guard["blockEntities"][0]
    if observed["extra"] is not False or any(type(observed[k]) is not int for k in ("x", "y", "z")):
        raise ValueError("invalid container metadata or coordinate type")
    light = guard["light"]
    if type(light) is not list or len(light) != len(PLOTS) or any(type(v) is not int or not 9 <= v <= 15 for v in light):
        raise ValueError("plot light outside registered bounds")


def harvest_items(guard, copies):
    entities = guard["entities"]
    if guard["rejection"] != "GUARD_ENTITY" or not 1 <= len(entities) <= 32 or len(copies) != len(entities):
        raise ValueError("missing or incomplete native drops")
    seen = set()
    totals = {"minecraft:wheat": 0, "minecraft:wheat_seeds": 0}
    for entity, copy in zip(entities, copies, strict=True):
        if entity.keys() != {"uuid", "type", "item", "count", "x", "y", "z"} or entity["type"] != "minecraft:item":
            raise ValueError("unexpected entity in harvest guard")
        identifier, item, count = entity["uuid"], entity["item"], entity["count"]
        if str(uuid.UUID(identifier)) != identifier or identifier in seen or item not in totals or type(count) is not int or not 1 <= count <= 64:
            raise ValueError("unexpected material, duplicate identity or invalid stack")
        pos = [entity[k] for k in ("x","y","z")]
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in pos) or not (
                -2 <= pos[0] < 6 and 64 <= pos[1] < 68 and -2 <= pos[2] < 4):
            raise ValueError("item escaped collection volume")
        fields = copy.split(",")
        if fields[:3] != [identifier,item,str(count)] or list(map(float, fields[3:])) != pos:
            raise ValueError("material observations disagree")
        seen.add(identifier)
        totals[item] += count
    return totals


def verify(raw, index, previous, slot, scenario, world, context):
    if type(index) is not int or not 0 <= index < 14 or not 0 < len(raw) <= (16383 if slot in HARVEST_MODES else 3500):
        raise ValueError("physical witness bounds exceeded")
    states = crop_states(scenario, slot, index)
    row = json.loads(raw, object_pairs_hook=strict_object)
    if type(row) is not dict:
        raise ValueError("expected witness object")
    guard = row.pop("guard", None)
    if slot in HARVEST_MODES and index >= 11:
        totals = harvest_items(guard, row["items"])
        if totals["minecraft:wheat"] != (4 if scenario.mode == "treatment" else 8):
            raise ValueError("unexpected native wheat yield")
        guard = dict(guard, entities=[], rejection="")
        row["items"] = []
    verify_guard(guard, states)
    tick = TICKS[index // 2]
    plots = []
    for (x, _, z), state in states.items():
        block = "minecraft:air,-1" if state == AIR else f"minecraft:wheat,{6 if state.endswith('[age=6]') else 7}"
        plots.append(f"{x},{z},{block},minecraft:farmland,7")
    expected = dict(version=1, slot=slot, world=world, dimension="minecraft:overworld", run=scenario.journal_run_id,
                    context=context, tick=tick, phase=("before", "after")[index % 2], sequence=index,
                    previous=previous, plots=plots, items=[], chest=STOCK)
    for transition in scenario.schedule.timeline:
        if transition.tick == tick:
            expected["transition"] = f"{world}:{scenario.journal_run_id}:{transition.transition_id}"
    order = row.pop("order", None)
    allowed = ("highest",) if index % 2 == 0 else (
        "highest,communication,perception-watch,lowest", "highest,perception-watch,communication,lowest")
    if order not in allowed or expected != row or any(type(row[k]) is not int for k in ("version", "sequence", "tick")):
        raise ValueError("native chronology, context, or measured plots or materials differ")
    return hashlib.sha256(raw).hexdigest()


def verify_crash_boundary(raw, slot, scenario, world, context):
    """Check the out-of-band diagnostic independently of the three scheduled observations."""
    if not 0 < len(raw) <= 4096 or slot not in CRASH_BOUNDARIES:
        raise ValueError("invalid crash boundary")
    states = crop_states(scenario, slot, 2)
    selected = registered_subsets()[scenario.seed, scenario.mode] if CRASH_BOUNDARIES[slot] == "after-full-before-witness" else ()
    states.update(dict.fromkeys(selected, AIR))
    row = json.loads(raw, object_pairs_hook=strict_object)
    if type(row) is not dict:
        raise ValueError("invalid crash diagnostic")
    verify_guard(row.pop("guard", None), states)
    start = scenario.schedule.timeline[0]
    expected = dict(version=1, slot=slot, world=world, dimension="minecraft:overworld",
                    run=scenario.journal_run_id, context=context, tick=start.tick,
                    transition=f"{world}:{scenario.journal_run_id}:{start.transition_id}",
                    boundary=CRASH_BOUNDARIES[slot], attempts=[f"{x},{y},{z}=true" for x, y, z in selected])
    if row != expected or type(row["version"]) is not int or type(row["tick"]) is not int:
        raise ValueError("crash diagnostic disagrees with the registered boundary")
    return states
