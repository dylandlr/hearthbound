"""Independent replay of actual worker LivingTick observations, not C14 dispatch."""
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import uuid
import zlib

from crop_actor_evidence import packed
from crop_treatment_evidence import strict_object

SCHEMA = "hearthbound.crop-worker-probe.v1"
PROTOCOL = "crop-worker-livingtick-v3"
SLOTS = ("worker-loaded-treatment", "worker-loaded-sham", "worker-stale-unloaded")
PLOTS = ((2048,64,0),(2048,64,1),(2049,64,0),(2049,64,1))
TARGETS = {packed(p) for p in PLOTS[:2]}
POSITIONS = {packed(p):p for p in PLOTS}
NEAR = (2056.5,64,.5)
FAR = (2304.5,64,.5)
ORIGIN = (2043,64,-9)
OFFSETS = dict(depot=(10,0,5),mill=(18,0,5),flour=(25,0,5),water=(26,0,8),
               table=(29,0,5),dough=(32,0,5),furnace=(36,0,5),pantry=(42,0,5),well=(26,-1,10))
DISTRICT = dict(index=0,origin=packed(ORIGIN),
                **{k:packed(tuple(ORIGIN[i]+v[i] for i in range(3))) for k,v in OFFSETS.items()},
                crops=[packed(p) for p in ((2048,64,0),(2049,64,0),(2048,64,1),(2049,64,1))])


def check(value, reason):
    if not value:
        raise ValueError(reason)


def read(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=strict_object)


def canonical_id(value):
    check(type(value) is str and str(uuid.UUID(value)) == value, "noncanonical UUID")


def book(snapshot):
    rows = snapshot["actor"]["book"]
    result = {r["position"]:r["known"] for r in rows}
    check(len(result) == len(rows), "duplicate book position")
    return result


def unwrap(response):
    check(response["schema"] == SCHEMA and response["status"] == "OK", "worker response refused")
    return response["snapshot"]


def validate_snapshot(s, world, actor_id):
    check(s["world"] == world and s["dimension"] == "minecraft:overworld"
          and type(s["tick"]) is int and type(s["actorTick"]) is int, "snapshot identity/time")
    canonical_id(s["session"])
    check(not s["failure"] and not s["draining"] and not s["adaptive"]
          and s["foodTarget"] == 0 and not s["keepTicking"]
          and s["leases"] == {} and s["totals"] == {}, "worker mode, custody or material work")
    a = s["actor"]
    check(a["uuid"] == actor_id and a["alive"] and a["enrolled"] and a["noAi"]
          and a["noGravity"] and a["cargo"] == {}, "worker identity or cargo")
    check((a["x"],a["y"],a["z"]) in (NEAR,FAR), "unexpected worker pose")
    check(a["kind"] in ("", "WAIT") and a["phase"] in ("IDLE", "START")
          and 0 <= a["satiety"] <= 70, "productive or held work")
    check(s["citizens"] == [actor_id] and len(s["districts"]) == 1, "worker/district count")
    district = s["districts"][0]
    check(district == DISTRICT, "configured crop geometry")
    expected = {district[k] for k in ("depot","flour","water","dough","furnace","pantry","well")}
    expected.update(POSITIONS)
    nodes = {n["position"]:n for n in s["nodes"]}
    check(len(nodes) == len(s["nodes"]) == 11 and set(nodes) == expected, "native node coverage")
    for pos,n in nodes.items():
        xyz = (n["x"],n["y"],n["z"])
        check(packed(xyz) == pos and (n["chunkX"],n["chunkZ"]) == (xyz[0]//16,xyz[2]//16), "native node position")
        distance = math.sqrt(sum((xyz[i]+.5-a[k])**2 for i,k in enumerate(("x","y","z"))))
        check(math.isclose(n["distance"],distance,abs_tol=1e-8), "native node distance")
        check(type(n["loaded"]) is bool and n["crop"] is (pos in POSITIONS), "node residency/type")
        if not n["loaded"]:
            check(n["block"] is None and n["age"] is None and n["mature"] is None, "unloaded native read")
        elif pos in POSITIONS:
            check(n["block"] in ("minecraft:wheat","minecraft:air"), "unexpected native crop")
            check((n["block"],n["age"],n["mature"]) in
                  (("minecraft:wheat",7,True),("minecraft:air",None,False)), "crop state/age disagreement")
    own = book(s)
    check(set(own) <= expected, "foreign book node")
    check(len({k["fact"]["id"] for k in own.values()}) == len(own), "fact ID reused across positions")
    for row in a["book"]:
        p = row["position"]
        k = row["known"]
        f = k["fact"]
        canonical_id(f["id"])
        check(p == packed((row["x"],row["y"],row["z"])) == f["position"], "book position binding")
        check(f["observer"] == actor_id and k["sender"] == actor_id and k.get("packet") is None
              and k["hops"] == 0 and type(f["tick"]) is int and 0 <= f["tick"] <= s["tick"], "native fact provenance")
        check(row["valid"] is (s["tick"]-f["tick"] <= 600), "book freshness")
        if p in POSITIONS:
            check(f["items"] == {} and f["water"] is False and type(f["mature"]) is bool, "crop fact content")
    known = {r["position"]:r for r in a["known"]}
    check(len(known) == len(a["known"]) == 11 and set(known) == expected, "known node coverage")
    for p,row in known.items():
        check(p == packed((row["x"],row["y"],row["z"])), "known coordinates")
        value = own.get(p)
        if value and s["tick"]-value["fact"]["tick"] > 600:
            value = None
        check(row["valid"] is (value is not None) and row["value"] == value, "known validity disagreement")
    check(s["recordOffset"] >= 0 and s["recordTotal"] == s["recordOffset"]+len(s["records"]), "record range")
    for r in s["records"]:
        check(r["world"] == world and r["tick"] <= s["tick"] and r.get("citizen",actor_id) == actor_id,
              "record identity/time")
    for o in a["outcomes"]:
        canonical_id(o["job"])
        check(o["citizen"] == actor_id and o["kind"] == "WAIT" and o["physicalReceipt"] == ""
              and 0 <= o["start"] <= o["finish"] <= s["tick"] and o["cost"] >= 0,
              "unauthorized learner outcome")
    check(len({o["job"] for o in a["outcomes"]}) == len(a["outcomes"]), "duplicate learner outcome")
    return nodes,own


def verify_pair(before, after, world, actor_id):
    nodes,prior = validate_snapshot(before,world,actor_id)
    after_nodes,following = validate_snapshot(after,world,actor_id)
    check(before["enabled"] and after["enabled"] and before["session"] == after["session"]
          and before["tick"] == after["tick"] and before["actorTick"] == after["actorTick"]
          and before["actorTick"] % 20 == 0, "LivingTick pair ordering")
    check(nodes == after_nodes and all(before["actor"][k] == after["actor"][k] for k in ("x","y","z")),
          "source changed during native callback")
    check(after["actor"]["metabolismTick"] == after["tick"], "ordinary worker tick missing")
    check(after["recordOffset"] == before["recordTotal"], "native pair record gap")
    added = after["records"]
    observations = {r["fact"]["position"]:r for r in added if r["type"] == "LOCAL_OBSERVATION"}
    check(len(observations) == sum(r["type"] == "LOCAL_OBSERVATION" for r in added), "duplicate native observation")
    refreshed = 0
    for p in POSITIONS:
        n = nodes[p]
        old,new = prior.get(p),following.get(p)
        sensing = n["loaded"] and n["distance"] <= 16
        refresh = sensing and (old is None or old["fact"]["mature"] != n["mature"]
                              or before["tick"]-old["fact"]["tick"] >= 100)
        if not refresh:
            check(new == old and p not in observations, "crop changed without eligible native sense")
            continue
        check(new is not None and p in observations, "eligible crop sense missing")
        fact = new["fact"]
        check(fact == observations[p]["fact"] and fact["mature"] is n["mature"]
              and fact["tick"] == before["tick"] and (old is None or fact["id"] != old["fact"]["id"]),
              "crop refresh not witnessed")
        refreshed += 1
    rebuilt = dict(prior)
    for p,row in observations.items():
        f = row["fact"]
        check(p in nodes and nodes[p]["loaded"] and nodes[p]["distance"] <= 16
              and f["observer"] == actor_id and f["tick"] == after["tick"]
              and row["tick"] == after["tick"] and row["session"] == after["session"],
              "native observation outside sensing boundary")
        rebuilt[p] = {"fact":f,"sender":actor_id,"hops":0}
        if "packet" in following.get(p,{}):
            rebuilt[p]["packet"] = None
    check(rebuilt == following, "unlogged book mutation")
    settled = [r["outcome"] for r in added if r["type"] == "WORK_SETTLED"]
    check(after["actor"]["outcomes"] == before["actor"]["outcomes"]+settled, "learner state/settlement disagreement")
    return refreshed


def verify_records(records, world, actor_id):
    allowed = {"DISTRICT_CONFIGURED","VILLAGER_ENROLLED","POLICY_CONFIGURED","FOOD_TARGET_SET",
               "VILLAGE_STARTED","LOCAL_OBSERVATION","WORK_DECISION","WORK_STARTED",
               "WORK_SETTLED","VILLAGE_STOPPED","DISTRICT_TICKING_CONFIGURED"}
    decisions = settlements = 0
    started = {}
    decision = None
    native_fact_ids = set()
    running_session = None
    previous_tick = -1
    for i,r in enumerate(records,1):
        check(r["sequence"] == i and r["world"] == world and r["type"] in allowed
              and r["tick"] >= previous_tick and r.get("citizen",actor_id) == actor_id,
              "native journal sequence/type/identity")
        previous_tick = r["tick"]
        canonical_id(r["session"])
        if r["type"] == "VILLAGE_STARTED":
            check(running_session is None, "worker session restarted")
            running_session = r["session"]
        if running_session is not None:
            check(r["session"] == running_session and r["policy"] == "AUTHORED_RECIPE_UTILITY_V1",
                  "native worker session/policy drift")
        if r["type"] == "LOCAL_OBSERVATION":
            f = r["fact"]
            canonical_id(f["id"])
            check(f["id"] not in native_fact_ids and f["observer"] == actor_id and f["tick"] == r["tick"],
                  "native fact identity reused or relabelled")
            native_fact_ids.add(f["id"])
        if r["type"] == "WORK_DECISION":
            check(r["selected"] == "WAIT" and len(r["offers"]) == len(r["scores"]) == 1
                  and r["offers"][0]["kind"] == "WAIT" and r["offers"][0]["citizen"] == actor_id
                  and r["scores"][0]["id"] == "WAIT" and r["scores"][0]["total"] == 0,
                  "productive or foreign decision")
            offer = r["offers"][0]
            check(offer["id"] == "WAIT" and offer["distance"] == offer["deficit"] == offer["age"] == 0
                  and 0 <= offer["hunger"] <= 1 and offer["evidence"] == ""
                  and offer["site"] == offer["auxiliary"] == 0, "WAIT offer features")
            check(r["scores"][0] == dict(id="WAIT",authoredValue=0,predictedTicks=40,predictedCost=0,
                                         success=1,total=0,privateSamples=settlements), "authored WAIT score")
            decision = (r["tick"],offer)
            decisions += 1
        if r["type"] == "WORK_STARTED":
            check(r["offer"]["kind"] == "WAIT" and r["offer"]["citizen"] == actor_id
                  and r["job"] not in started and decision == (r["tick"],r["offer"]),
                  "duplicate, unwitnessed or productive work start")
            started[r["job"]] = r
            decision = None
        if r["type"] == "WORK_SETTLED":
            o = r["outcome"]
            check(r["job"] == o["job"] and o["job"] in started and o["start"] == started[o["job"]]["tick"]
                  and o["finish"] == r["tick"] and o["kind"] == "WAIT"
                  and o["physicalReceipt"] == "" and r["reason"] in
                  ("WAIT_COMPLETED","OPERATOR_CANCELLED_NONMATERIAL_OPTION"), "unwitnessed WAIT settlement")
            check(o["completed"] is (r["reason"] == "WAIT_COMPLETED"), "WAIT disposition mismatch")
            offered = started[o["job"]]["offer"]
            check(o["citizen"] == actor_id and o["features"] == [1,0,0,offered["hunger"]]
                  and math.isfinite(r["travel"]) and r["travel"] >= 0 and r["packets"] == 0
                  and math.isclose(o["cost"],.01*r["travel"]+.02*r["packets"],abs_tol=1e-9)
                  and r["private_samples"] == settlements+1, "WAIT outcome features/cost/sample binding")
            del started[o["job"]]
            settlements += 1
    check(decisions >= 1 and settlements >= 1 and not started and decision is None, "ordinary WAIT lifecycle incomplete")
    return decisions,settlements


def journal_book(records, actor_id, actual):
    result = {}
    for row in records:
        if row["type"] == "VILLAGE_STARTED":
            result = {}
        elif row["type"] == "LOCAL_OBSERVATION":
            fact = row["fact"]
            value = dict(fact=fact,sender=actor_id,hops=0)
            if "packet" in actual.get(fact["position"],{}):
                value["packet"] = None
            result[fact["position"]] = value
    return result


def verify_frame_coverage(records, witnessed):
    required = {r["sequence"] for r in records if r["type"] in
                ("LOCAL_OBSERVATION","WORK_DECISION","WORK_STARTED") or
                (r["type"] == "WORK_SETTLED" and r["reason"] == "WAIT_COMPLETED")}
    check(required <= witnessed, "ordinary sensor/work event outside witnessed LivingTick")


def verify_expired_unloaded_pairs(frames, far, expired):
    """Require two whole native pairs within the expired, distant unloaded phase."""
    check(len(frames) % 2 == 0, "incomplete expired unloaded pair")
    prior = book(far)
    check(set(POSITIONS) <= set(prior), "missing far crop facts")
    count = 0
    for first,last in zip(frames[::2],frames[1::2]):
        check(first["phase"] == "before" and last["phase"] == "after",
              "expired unloaded pair phases")
        a,b = first["snapshot"],last["snapshot"]
        check(a["tick"] == b["tick"] and a["actorTick"] == b["actorTick"],
              "expired unloaded pair time")
        eligible = True
        for snapshot in (a,b):
            crop_nodes = {n["position"]:n for n in snapshot["nodes"] if n["crop"]}
            own = book(snapshot)
            eligible &= (far["tick"] <= snapshot["tick"] <= expired["tick"]
                         and tuple(snapshot["actor"][k] for k in ("x","y","z")) == FAR
                         and set(crop_nodes) == set(POSITIONS)
                         and all(n["loaded"] is False for n in crop_nodes.values())
                         and all(own.get(p) == prior[p]
                                 and snapshot["tick"]-prior[p]["fact"]["tick"] > 600
                                 for p in POSITIONS))
        count += eligible
    check(count >= 2, "missing two expired distant unloaded LivingTick pairs")
    return count


def verify_evidence(frames, stages, world, actor_id, slot):
    check(slot in SLOTS and 8 <= len(frames) <= 192 and len(frames)%2 == 0, "native frame count")
    canonical_id(world)
    canonical_id(actor_id)
    required = {"initial","sensed-before","changed","final","stopped"}
    required |= ({"far","unloaded-expired","returned"} if slot == SLOTS[2] else {"observed"})
    check(set(stages) == required, "worker stage coverage")
    for s in stages.values():
        validate_snapshot(s,world,actor_id)
        check(s["recordOffset"] == 0, "stage must retain full native journal")
    final_records = stages["stopped"]["records"]
    for s in stages.values():
        check(s["records"] == final_records[:s["recordTotal"]], "stage native journal prefix changed")
        check(book(s) == journal_book(s["records"],actor_id,book(s)), "stage book is not grounded in native journal")
    decisions,settlements = verify_records(final_records,world,actor_id)
    order = (["initial","sensed-before","far","changed","unloaded-expired","returned","final","stopped"]
             if slot == SLOTS[2] else ["initial","sensed-before","changed","observed","final","stopped"])
    check(all(stages[a]["tick"] <= stages[b]["tick"] and stages[a]["recordTotal"] <= stages[b]["recordTotal"]
              for a,b in zip(order,order[1:])), "worker stage chronology")
    previous = None
    refreshed = 0
    record_cursor = 0
    witnessed = set()
    for i in range(0,len(frames),2):
        first,last = frames[i:i+2]
        check(first["sequence"] == i and last["sequence"] == i+1
              and first["phase"] == "before" and last["phase"] == "after"
              and first["nativeEvent"] == last["nativeEvent"] == "LivingTickEvent"
              and first["eventPriority"] == "HIGHEST" and last["eventPriority"] == "LOWEST",
              "native frame sequence/phase")
        a,b = first["snapshot"],last["snapshot"]
        if previous:
            check(a["actorTick"]-previous["actorTick"] == 20 and a["tick"]-previous["tick"] >= 20
                  and a["session"] == previous["session"] and book(a) == book(previous), "missing native callback or silent book change")
        else:
            check(book(a) == book(stages["initial"]) == {}, "first native callback already has sensor facts")
        for s in (a,b):
            check(s["recordOffset"] == record_cursor
                  and s["records"] == final_records[record_cursor:s["recordTotal"]], "native frame record chain")
            record_cursor = s["recordTotal"]
        refreshed += verify_pair(a,b,world,actor_id)
        witnessed.update(r["sequence"] for r in b["records"])
        previous = b
    verify_frame_coverage(final_records,witnessed)
    check(not stages["initial"]["enabled"] and not book(stages["initial"])
          and stages["sensed-before"]["enabled"] and not stages["stopped"]["enabled"], "ordinary start/stop states")
    initial_book = book(stages["sensed-before"])
    check(set(POSITIONS) <= set(initial_book) and all(initial_book[p]["fact"]["mature"] for p in POSITIONS),
          "initial direct mature facts missing")
    missing = set() if slot == SLOTS[1] else TARGETS
    terminal = stages["final"]
    final_book = book(terminal)
    for p in POSITIONS:
        check(final_book[p]["fact"]["mature"] is (p not in missing), "final crop facts disagree with arm")
        node = next(n for n in terminal["nodes"] if n["position"] == p)
        check(node["loaded"] and node["distance"] <= 16 and node["mature"] is (p not in missing), "final native source mismatch")
    if slot == SLOTS[2]:
        far = stages["far"]
        expired = stages["unloaded-expired"]
        check((far["actor"]["x"],far["actor"]["y"],far["actor"]["z"]) == FAR
              and (expired["actor"]["x"],expired["actor"]["y"],expired["actor"]["z"]) == FAR, "stale phase pose")
        for p in POSITIONS:
            check(book(expired)[p] == book(far)[p] and book(far)[p]["fact"]["mature"]
                  and expired["tick"]-book(expired)[p]["fact"]["tick"] > 600, "stale crop was refreshed or not expired")
            node = next(n for n in expired["nodes"] if n["position"] == p)
            check(not node["loaded"] and node["distance"] > 16, "source not actually distant and unloaded")
            check(final_book[p]["fact"]["tick"] > expired["tick"], "return did not reacquire crop")
        unloaded_pairs = sum(all(not n["loaded"] for n in f["snapshot"]["nodes"] if n["crop"])
                             for f in frames if f["phase"] == "after")
        check(unloaded_pairs >= 2, "missing actual unloaded LivingTick evidence")
        expired_unloaded_pairs = verify_expired_unloaded_pairs(frames,far,expired)
    else:
        unloaded_pairs = 0
        expired_unloaded_pairs = 0
    check(stages["stopped"]["actor"]["outcomes"] == [r["outcome"] for r in final_records if r["type"] == "WORK_SETTLED"],
          "final learner history differs from native settlements")
    return dict(world=world,actor=actor_id,slot=slot,frame_pairs=len(frames)//2,
                crop_refreshes=refreshed,observed_missing=len(missing),unloaded_pairs=unloaded_pairs,
                expired_unloaded_pairs=expired_unloaded_pairs,
                wait_decisions=decisions,wait_settlements=settlements,ordinary_living_tick=True,
                scheduler_armed=False,harvest_performed=False)


def verify_relocation(commands, plan, slot, world, actor_id, ticket_far=None, far=None):
    """Bind the prospective relocation to ordered native commands and receipts."""
    check(slot in SLOTS, "unknown worker relocation slot")
    stale = slot == SLOTS[2]
    expected = dict(strategy="vanilla-double-teleport-v1" if stale else "none",
                    far_teleports=2 if stale else 0,near_initial_teleports=1,
                    near_return_teleports=1 if stale else 0)
    relocation = plan.get("relocation")
    check(plan.get("protocol") == PROTOCOL and relocation == expected
          and all(type(relocation[k]) is int for k in
                  ("far_teleports","near_initial_teleports","near_return_teleports")),
          "worker relocation plan/version")
    check(all(row["sequence"] == i for i,row in enumerate(commands,1)), "relocation command sequence")
    actor = "@e[type=minecraft:villager,tag=cf_worker,limit=1]"
    near_command = f"tp {actor} 2056.5 64 0.5"
    far_command = f"tp {actor} 2304.5 64 0.5"
    teleports = [(i,row) for i,row in enumerate(commands)
                 if re.search(r"(?:^|\s)(?:minecraft:)?(?:tp|teleport)(?:\s|$)",row["command"])]
    expected_commands = [near_command,far_command,far_command,near_command] if stale else [near_command]
    check([row["command"] for _,row in teleports] == expected_commands,
          "unexpected worker relocation commands")
    starts = [i for i,row in enumerate(commands) if row["command"] == "hearthbound-village start"]
    check(len(starts) == 1 and teleports[0][0] < starts[0], "initial relocation must precede village start")
    for _,row in teleports:
        x = "2304.500000" if row["command"] == far_command else "2056.500000"
        receipt = r"Teleported .+ to " + re.escape(x + ", 64.000000, 0.500000")
        check(re.fullmatch(receipt,row["response"].strip()) is not None,
              "native teleport success/coordinate receipt")
    if not stale:
        check(ticket_far is None and far is None, "loaded arm has far relocation evidence")
        return
    first,second = teleports[1][0],teleports[2][0]
    check(second == first+1 and second+2 < len(commands), "far teleports must be consecutive")
    ticket_row,snapshot_row = commands[second+1:second+3]
    check(ticket_row["command"] == "hb-crop-worker reticket"
          and snapshot_row["command"] == "hb-crop-worker snapshot", "far relocation/reticket order")
    for row,artifact in ((ticket_row,ticket_far),(snapshot_row,far)):
        raw = row["response"].strip()
        check(raw.startswith("CFW ") and isinstance(artifact,dict), "missing far relocation artifact")
        check(json.loads(raw[4:],object_pairs_hook=strict_object) == artifact,
              "far relocation artifact differs from its raw receipt")
        check(artifact.get("schema") == SCHEMA and artifact.get("status") == "OK"
              and artifact.get("state") == "CAPTURING" and artifact.get("reason") == ""
              and artifact.get("world") == world and artifact.get("uuid") == actor_id,
              "far relocation world/actor/state binding")
    check(ticket_far.get("operation") == "reticket" and ticket_far.get("ticketX") == 144
          and ticket_far.get("ticketZ") == 0 and ticket_far.get("observationOnly") is True,
          "far relocation ticket binding")
    check(far.get("operation") == "snapshot" and far["snapshot"]["world"] == world
          and far["snapshot"]["actor"]["uuid"] == actor_id
          and tuple(far["snapshot"]["actor"][key] for key in ("x","y","z")) == FAR,
          "far relocation snapshot binding")
    mutation = "fill 2048 64 0 2048 64 1 minecraft:air replace"
    changes = [i for i,row in enumerate(commands) if row["command"] == mutation]
    removals = [i for i,row in enumerate(commands) if row["command"].startswith("forceload remove ")]
    check(len(changes) == 1 and second+2 < changes[0] and removals
          and all(second+2 < i for i in removals), "far snapshot must precede crop change/ticket removal")
    initial_removals = ("forceload remove 2043 -9 2086 4","forceload remove 2304 0")
    for command in initial_removals:
        indices = [i for i,row in enumerate(commands) if row["command"] == command]
        check(len(indices) == 1 and changes[0] < teleports[-1][0] and indices[0] < teleports[-1][0],
              "return relocation must follow crop change and initial ticket removals")


def verify_teardown(commands, plan, world, actor_id, stopped, capture_stop, frame_count):
    """Require disabled-village identity capture before the final ticket release."""
    check(plan.get("protocol") == PROTOCOL
          and plan.get("teardown") == dict(strategy="snapshot-before-ticket-release-v1"),
          "worker teardown plan/version")
    check(all(row["sequence"] == i for i,row in enumerate(commands,1)), "teardown command sequence")
    village_stops = [i for i,row in enumerate(commands) if row["command"] == "hearthbound-village stop"]
    probe_stops = [i for i,row in enumerate(commands) if row["command"] == "hb-crop-worker stop"]
    check(len(village_stops) == 1 and probe_stops == [village_stops[0]+2],
          "village stop/snapshot/probe stop sequence")
    offset = village_stops[0]
    village_row,snapshot_row,release_row = commands[offset:offset+3]
    check(village_row["response"].strip().startswith("VILLAGE_OK ")
          and snapshot_row["command"] == "hb-crop-worker snapshot", "stopped snapshot must precede ticket release")
    for row,artifact,operation,state in ((snapshot_row,stopped,"snapshot","CAPTURING"),
                                         (release_row,capture_stop,"stop","STOPPED")):
        raw = row["response"].strip()
        check(raw.startswith("CFW ") and isinstance(artifact,dict), "missing teardown response/artifact")
        check(json.loads(raw[4:],object_pairs_hook=strict_object) == artifact,
              "teardown artifact differs from its raw receipt")
        check(artifact.get("schema") == SCHEMA and artifact.get("status") == "OK"
              and artifact.get("operation") == operation and artifact.get("state") == state
              and artifact.get("reason") == "" and artifact.get("world") == world
              and artifact.get("uuid") == actor_id and artifact.get("observationOnly") is True,
              "teardown identity/state binding")
        check(type(artifact.get("frameCount")) is int and artifact["frameCount"] == frame_count,
              "frame count changed during teardown")
    check(type(stopped.get("ticketX")) is int and stopped["ticketX"] == 128
          and type(stopped.get("ticketZ")) is int and stopped["ticketZ"] == 0,
          "stopped snapshot lost the near worker ticket")
    snapshot = stopped.get("snapshot",{})
    actor = snapshot.get("actor",{})
    check(snapshot.get("world") == world and snapshot.get("enabled") is False
          and snapshot.get("draining") is False and actor.get("uuid") == actor_id
          and actor.get("alive") is True and tuple(actor.get(k) for k in ("x","y","z")) == NEAR,
          "stopped snapshot lacks disabled village/live near actor")
    check("ticketX" in capture_stop and "ticketZ" in capture_stop
          and capture_stop["ticketX"] is None and capture_stop["ticketZ"] is None,
          "worker capture did not release its ticket")


def replay(directory, source, slot):
    out = Path(directory)
    result = read(out/"result.json")
    plan = read(out/"plan.json")
    check(slot in SLOTS and result["slot"] == slot and result["source"] == source
          and result["status"] == "passed" and result["scheduler_armed"] is False
          and result["harvest_performed"] is False, "worker result/source binding")
    check(plan["source"] == source and plan["slot"] == slot and plan["seed"] == 23001
          and plan["protocol"] == PROTOCOL and plan["slots"] == list(SLOTS)
          and plan["scheduler_armed"] is False and plan["policy"] == "authored"
          and plan["food_target"] == 0 and plan["keep_ticking"] is False
          and result["plan_sha256"] == hashlib.sha256((out/"plan.json").read_bytes()).hexdigest(),
          "worker prospective plan binding")
    stages = {p.stem:unwrap(read(p)) for p in sorted((out/"stages").glob("*.json"))}
    wrappers = [read(p) for p in sorted((out/"frames").glob("*.json"))]
    frames = []
    for i,w in enumerate(wrappers):
        check(w["schema"] == SCHEMA and w["status"] == "OK" and w["offset"] == i
              and w["next"] == i+1 and w["total"] == len(wrappers) and len(w["frames"]) == 1,
              "frame pagination replaced/missing")
        frames.append(w["frames"][0])
    check(result["frame_count"] == len(frames), "result frame count mismatch")
    actor_id = stages["initial"]["actor"]["uuid"]
    bound = read(out/"bind.json")
    check(bound["schema"] == SCHEMA and bound["status"] == "OK" and bound["operation"] == "bind"
          and bound["world"] == result["world"] and bound["uuid"] == actor_id
          and bound["nativeEvent"] == "LivingTickEvent" and bound["observationOnly"] is True,
          "native worker enrollment binding")
    verified = verify_evidence(frames,stages,result["world"],actor_id,slot)
    resources = read(out/"resources.json")
    check(resources["build"]["source"] == source and resources["measurement"]["protocol"] == PROTOCOL,
          "worker build source/protocol binding")
    root = Path(__file__).resolve().parent
    count = 0
    for name,digest in resources["measurement"].items():
        if name.endswith(".py"):
            check(Path(name).name == name and hashlib.sha256((root/name).read_bytes()).hexdigest() == digest,
                  "worker measurement source mismatch: "+name)
            count += 1
    check(count >= 2, "missing worker measurement hashes")
    commands = [json.loads(line,object_pairs_hook=strict_object) for line in (out/"commands.jsonl").read_text().splitlines()]
    check(all(c["sequence"] == i for i,c in enumerate(commands,1)), "raw command sequence")
    verify_relocation(commands,plan,slot,result["world"],actor_id,
                      read(out/"ticket-far.json") if slot == SLOTS[2] else None,
                      read(out/"stages/far.json") if slot == SLOTS[2] else None)
    check(not any("hb-crop-actor" in c["command"] or "hb-tick" in c["command"]
                  or "hb-cf07" in c["command"] for c in commands), "unexpected scheduler/method-fixture command")
    operations = [c["command"] for c in commands]
    check(operations.count("hearthbound-village start") == operations.count("hearthbound-village stop") == 1
          and operations.count("hearthbound-village target 0") == operations.count("hearthbound-village policy authored") == 1,
          "ordinary worker lifecycle commands")
    change = "fill 2048 64 0 2048 64 1 minecraft:air replace"
    check(operations.count(change) == (0 if slot == SLOTS[1] else 1), "native crop operation differs from arm")
    responses = {c["response"].strip()[4:] for c in commands if c["response"].strip().startswith("CFW ")}
    paths = list((out/"stages").glob("*.json"))+list((out/"frames").glob("*.json"))
    paths += [out/"bind.json",out/"capture-stop.json"]+list(out.glob("ticket-*.json"))
    for path in paths:
        data = read(path)
        check(any(json.loads(raw,object_pairs_hook=strict_object) == data for raw in responses), "snapshot absent from raw native response")
    verify_teardown(commands,plan,result["world"],actor_id,read(out/"stages/stopped.json"),
                    read(out/"capture-stop.json"),len(frames))
    from run_colony_reliability_trial import NbtReader
    from replay_crop_crash_boundary import ChunkReader, block
    class WorkerReader(NbtReader):
        def value(self, kind, depth=0):
            if kind not in (7,11):
                return super().value(kind,depth)
            count = self.number("i")
            check(depth <= 64 and 0 <= count <= 4_000_000, "invalid worker NBT array")
            if kind == 7:
                return self.take(count)
            return struct.unpack(f">{count}i",self.take(4*count))
    def saved_uuid(parts):
        check(len(parts) == 4, "saved worker UUID shape")
        return str(uuid.UUID(bytes=struct.pack(">4I",*(x & 0xffffffff for x in parts))))
    stopped = out/"stopped"
    absent = read(stopped/"no-crop-scheduler.json")
    check(absent["input_exists"] is False and len(absent["artifacts"]) == 5
          and all(value is False for value in absent["artifacts"].values()), "crop fixture state was created")
    identity = NbtReader(gzip.decompress((stopped/"hearthbound_world_identity_v1.dat").read_bytes())).root()
    level = NbtReader(gzip.decompress((stopped/"level.dat").read_bytes())).root()
    check(identity["data"]["worldUuid"] == result["world"] and level["Data"]["WorldGenSettings"]["seed"] == 23001,
          "saved worker world identity/seed")
    village = WorkerReader(gzip.decompress((stopped/"hearthbound_village_economy_v0_23.dat").read_bytes())).root()["data"]
    check(village["schema"] == 1 and saved_uuid(village["world"]) == result["world"]
          and not village["failure"] and not village["adaptive"] and village["foodTarget"] == 0
          and not village["keepTicking"] and village["leases"] == {} and village["totals"] == {},
          "saved village configuration/custody")
    check(json.loads(village["records"],object_pairs_hook=strict_object) == stages["stopped"]["records"]
          and json.loads(village["districts"],object_pairs_hook=strict_object) == [DISTRICT], "saved native journal/geometry mismatch")
    owners = village["citizens"]
    check(len(owners) == 1 and saved_uuid(owners[0]["citizen"]) == actor_id
          and json.loads(owners[0]["outcomes"],object_pairs_hook=strict_object) == stages["stopped"]["actor"]["outcomes"],
          "saved native learner differs from observed settlements")
    payload = (stopped/"chunk_128_0.anvil").read_bytes()
    check(payload and payload[0] in (1,2,3), "saved crop chunk encoding")
    chunk = ChunkReader({1:gzip.decompress,2:zlib.decompress,3:lambda x:x}[payload[0]](payload[1:])).root()
    check((chunk["xPos"],chunk["zPos"]) == (128,0), "saved worker crop chunk position")
    sections = {s["Y"]:s["block_states"] for s in chunk["sections"] if "block_states" in s}
    missing = set() if slot == SLOTS[1] else TARGETS
    for x,y,z in PLOTS:
        expected = "minecraft:air" if packed((x,y,z)) in missing else "minecraft:wheat[age=7]"
        check(block(sections[y//16],x,y,z) == expected, "saved native worker crop mismatch")
        check(block(sections[(y-1)//16],x,y-1,z) == "minecraft:farmland[moisture=7]", "saved worker farmland mismatch")
    return dict(**verified,measurement_hashes_verified=count)
