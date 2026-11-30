"""Preregistered native ownership cases. These definitions are not execution evidence."""
from dataclasses import dataclass
from math import floor

PROTOCOL = "crop-ownership-native-v1"
SEED = 23001
START_TICK = 1200
END_OFFSET = 40
COMMAND = "hb-crop-ownership"
PREFIX = "CFO "
SCHEMA = "hearthbound-crop-ownership-probe-v1"

@dataclass(frozen=True)
class Case:
    case_id: str
    mode: str = "treatment"
    restart: bool = False
    fault: str = ""
    expected_writes: int | None = None

CASES = {
    "ow-n01-treatment": Case("OW-N01", expected_writes=2),
    "ow-n02-sham": Case("OW-N02", mode="sham", expected_writes=0),
    "ow-n03-noevent": Case("OW-N03", mode="no_event", expected_writes=0),
    "ow-n04-worker-before-pickup": Case("OW-N04", expected_writes=0),
    "ow-n05-worker-cargo": Case("OW-N05", expected_writes=0),
    "ow-n06-event-first": Case("OW-N06", expected_writes=0),
    "ow-n07-disjoint": Case("OW-N07", expected_writes=2),
    "ow-n08-guard-alias": Case("OW-N08", expected_writes=0),
    "ow-n09-foreign-entity": Case("OW-N09", expected_writes=0),
    "ow-n10-start-release": Case("OW-N10", expected_writes=2),
    "ow-n11-cut-0": Case("OW-N11", fault="cut-0", expected_writes=0),
    "ow-n12-cut-1": Case("OW-N12", fault="cut-1", expected_writes=1),
    "ow-n12-cut-3": Case("OW-N12", fault="cut-3", expected_writes=3),
    "ow-n13-crash-prepared": Case("OW-N13", restart=True, fault="prepared", expected_writes=0),
    "ow-n13-crash-activated": Case("OW-N13", restart=True, fault="activated", expected_writes=0),
    "ow-n14-crash-worker-cargo": Case("OW-N14", restart=True, fault="worker-cargo", expected_writes=0),
    "ow-n15-crash-release": Case("OW-N15", restart=True, fault="release-pending", expected_writes=2),
    "ow-n16-foreign-release": Case("OW-N16", expected_writes=0),
    "ow-n17-reentrant": Case("OW-N17", fault="reentrant", expected_writes=1),
    "ow-n18-missing": Case("OW-N18", restart=True, fault="missing-ledger"),
    "ow-n18-corrupt": Case("OW-N18", restart=True, fault="corrupt-ledger"),
    "ow-n18-orphan": Case("OW-N18", fault="orphan"),
    "ow-n18-rollback": Case("OW-N18", restart=True, fault="rollback"),
    "ow-n19-refusal-retry": Case("OW-N19", expected_writes=0),
}
SLOTS = tuple(CASES)

EVENT_CROPS = tuple((x, 64, z) for x in (2048, 2049) for z in (0, 1))
EVENT_GUARD = tuple((x, y, z) for x in range(2047, 2051)
                    for y in range(63, 66) for z in range(-1, 3))
ACTOR = "@e[type=minecraft:villager,tag=cf_ownership,limit=1]"

def geometry(slot):
    origin = (2107,64,-9) if slot == "ow-n07-disjoint" else (2037,64,-6) if slot == "ow-n08-guard-alias" else (2043,64,-9)
    x,y,z = origin
    offsets = {"depot":(10,0,5),"mill":(18,0,5),"flour":(25,0,5),"water":(26,0,8),
               "table":(29,0,5),"dough":(32,0,5),"furnace":(36,0,5),"pantry":(42,0,5),"well":(26,-1,10)}
    nodes = {name:[x+dx,y+dy,z+dz] for name,(dx,dy,dz) in offsets.items()}
    crops = [[x+dx,y,z+dz] for dx,dz in ((5,9),(6,9),(5,10),(6,10))]
    return {"district":list(origin),"actor":[x+13.5,y,z+9.5],"worker_crops":crops,
            "event_crops":[list(p) for p in EVENT_CROPS],"event_guard":[list(p) for p in EVENT_GUARD],"nodes":nodes}

def declared_cases():
    return {slot: {"case_id": case.case_id, "mode": case.mode, "restart": case.restart,
                   "fault": case.fault, "expected_writes": case.expected_writes}
            for slot, case in CASES.items()}


def cold_ticket_commands(slot):
    """Loading fixed public geometry never reacquires crop or material ownership."""
    x,_,z=geometry(slot)["district"]
    return [f"forceload add {x-1} {z-1} {x+44} {z+13}","forceload add 2047 -1 2050 2"]


def cold_load_commands(slot):
    g=geometry(slot);positions=g["event_guard"]+g["worker_crops"]+list(g["nodes"].values())+[g["actor"]]
    chunks={}
    for x,y,z in sorted({tuple(floor(v) for v in p) for p in positions}):
        chunks.setdefault((x//16,z//16),(x,y,z))
    return ["execute if loaded "+" ".join(map(str,chunks[c])) for c in sorted(chunks)]

