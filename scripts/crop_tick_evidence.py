"""External receiver's no-event timing fixture oracle. Shares no Forge snapshot code."""
import hashlib
import json

TICKS = (1199, 1200, 1201, 1240, 1241, 1260, 1261)
# Native outcome, number captured, durably stored, acknowledged.
CASES = {
    "nominal": ("COMPLETE", 14, 14, 14),
    "border-hold": ("PREFLIGHT_HELD", 2, 2, 0),
    "miss-start": ("MISSED", 2, 2, 0),
    "miss-end": ("MISSED", 6, 6, 0),
    "duplicate": ("DUPLICATE", 3, 3, 0),
    "backward": ("BACKWARD", 3, 3, 0),
    "late-arm": ("LATE_ARM", 0, 0, 0),
    "receiver-failure": ("RECEIVER_FAILED", 14, 2, 2),
    "lost-ack": ("AWAITING_ACK", 14, 14, 13),
}


def verify(raw, index, previous, slot, world, run, context, transition=None):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate witness field")
        return obj

    if len(raw) > 3500 or not 0 <= index < 14:
        raise ValueError("record capacity")
    row = json.loads(raw, object_pairs_hook=unique)
    fixture = [f"{x},{z},minecraft:wheat,7,minecraft:farmland,7" for x in range(4) for z in range(2)]
    expected = dict(version=1, slot=slot, world=world, dimension="minecraft:overworld", run=run,
                    context=context, tick=TICKS[index // 2], phase=("before", "after")[index % 2],
                    sequence=index, previous=previous, plots=fixture, items=[], chest=["0,minecraft:stone,3"])
    if transition is not None:
        expected["transition"] = transition
    order = row.pop("order", None)
    allowed = ("highest",) if index % 2 == 0 else (
        "highest,communication,perception-watch,lowest", "highest,perception-watch,communication,lowest")
    if order not in allowed or row != expected or any(type(row[k]) is not int for k in ("sequence", "tick", "version")):
        raise ValueError("native witness differs from bound fixture, chronology or hook order")
    return hashlib.sha256(raw).hexdigest()
