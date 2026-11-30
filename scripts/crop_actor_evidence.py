"""Replay the isolated native actor-method fixture; this is not a LivingTick trial."""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import uuid
import zlib

from crop_treatment_evidence import AIR, CELLS, baseline, crop_states, strict_object, verify
from event_scenarios import Scenario

SCHEMA = "hearthbound.crop-actor-probe.v1"
ROLES = ("near", "stale", "peer")
PLOTS = ((0, 64, 0), (0, 64, 1), (1, 64, 0), (1, 64, 1))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=strict_object)


def actors(snapshot):
    result = {a["role"]: a for a in snapshot["actors"]}
    check(set(result) == set(ROLES) and len(snapshot["actors"]) == 3, "actor roles")
    return result


def packed(pos):
    x,y,z = pos
    value = ((x & 0x3ffffff)<<38) | ((z & 0x3ffffff)<<12) | (y & 0xfff)
    return value if value < 2**63 else value-2**64


def crop_book(actor):
    points = [(r["x"],r["y"],r["z"]) for r in actor["book"]]
    check(len(set(points)) == len(points), "duplicate actor book position")
    return {(row["x"], row["y"], row["z"]): row for row in actor["book"]
            if (row["x"], row["y"], row["z"]) in PLOTS}


def policy_surface(actor):
    """The fixture's fixed actor/facts permit clock age to advance, not scores.

    Native HARVEST_REPLANT scores do not use offer.age; unresolved OBSERVE
    offers have no supporting facts and age zero. Preserve every other offer
    field, actual feature and score, including evidence and private samples.
    """
    return [dict(offer={k:v for k,v in row["offer"].items() if k != "age"},
                 features=row["features"], score=row["score"]) for row in actor["offers"]]


def validate(snapshot, world):
    check(snapshot["schema"] == SCHEMA and snapshot["status"] == "OK"
          and snapshot["methodBoundaryOnly"] is True and snapshot["world"] == world
          and snapshot["dimension"] == "minecraft:overworld"
          and type(snapshot["tick"]) is int, "actor snapshot binding")
    check(snapshot["leases"] == {}, "observer acquired work leases")
    group = actors(snapshot)
    check(len({a["uuid"] for a in group.values()}) == 3, "actor identity reuse")
    for a in group.values():
        check(a["alive"] and a["noAi"] and a["noGravity"] and not a["enrolled"]
              and a["cargo"] == {} and a["outcomes"] == [], "observer work or learner mutation")
        check(str(uuid.UUID(a["uuid"])) == a["uuid"], "noncanonical actor identity")
        crop_book(a)
        by_position = {}
        for row in a["book"]:
            check(row["position"] == packed((row["x"],row["y"],row["z"]))
                  and row["known"]["fact"]["position"] == row["position"], "fact position binding")
            age = snapshot["tick"]-row["known"]["fact"]["tick"]
            check(row["valid"] is (0 <= age <= 600), "book freshness")
            by_position[row["position"]] = row
        observed = a["known"]
        expected_nodes = snapshot["districts"][0]
        nodes = [expected_nodes[k] for k in ("depot","flour","water","dough","furnace","pantry","well")]
        nodes.extend(expected_nodes["crops"])
        check(len(observed) == len(nodes) and {r["position"] for r in observed} == set(nodes), "known node coverage")
        for row in observed:
            expected = by_position.get(row["position"])
            value = expected["known"] if expected and expected["valid"] else None
            check(row["valid"] is (value is not None) and row.get("value") == value, "known() disagrees with native book")
        ids = [o["offer"]["id"] for o in a["offers"]]
        check(len(ids) == len(set(ids)) and "WAIT" in ids, "offer identity")
        for item in a["offers"]:
            o = item["offer"]
            check(o["citizen"] == a["uuid"] and item["score"]["id"] == o["id"]
                  and item["score"]["privateSamples"] == 0, "policy offer ownership")
            check(item["features"] == [1,min(1,o["distance"]/64),o["deficit"],o["hunger"]], "policy feature projection")
        depot = by_position.get(expected_nodes["depot"])
        eligible = (depot and depot["valid"] and depot["known"]["fact"]["items"].get("minecraft:wheat",0)<4
                    and depot["known"]["fact"]["items"].get("minecraft:wheat_seeds",0)>0)
        expected_harvest = {r["position"] for r in crop_book(a).values()
                            if eligible and r["valid"] and r["known"]["fact"]["mature"]}
        harvest = [o["offer"] for o in a["offers"] if o["offer"]["kind"] == "HARVEST_REPLANT"]
        check({o["auxiliary"] for o in harvest} == expected_harvest, "harvest offers not grounded in current facts")
    for i, row in enumerate(snapshot["records"],1):
        check(row["sequence"] == i and row["world"] == world and row["session"] == snapshot["session"]
              and row["tick"] <= snapshot["tick"] and row["citizen"] in {a["uuid"] for a in group.values()},
              "actor record provenance")
    return group


def verify_actor_snapshots(snapshots, scenario, world):
    names = ("initial", "sensed-before", "moved-stale", "after-effect-before-sense",
             "sensed-after", "exchanged", "expired")
    check(set(snapshots) == set(names), "missing actor phase")
    groups = {name: validate(snapshots[name], world) for name in names}
    ticks = [snapshots[name]["tick"] for name in names]
    check(ticks == sorted(ticks) and ticks[2] < 1199 and ticks[3] >= 1200
          and ticks[4] >= ticks[3] and ticks[5] >= ticks[4]
          and ticks[6] > ticks[4] + 600, "actor sensing chronology")
    for name in names:
        check({r: a["uuid"] for r, a in groups[name].items()} ==
              {r: a["uuid"] for r, a in groups["initial"].items()}, "actor identity changed")
        check(snapshots[name]["session"] == snapshots["initial"]["session"]
              and snapshots[name]["districts"] == snapshots["initial"]["districts"], "actor session/geometry drift")
        for role, a in groups[name].items():
            x = {"near":8.5,"stale":9.5 if name in ("initial","sensed-before") else 40.5,"peer":19.5}[role]
            check((a["x"],a["y"],a["z"]) == (x,64,.5), "observer pose differs from fixture")
    check(all(not a["book"] for a in groups["initial"].values()), "initial actor knows crop")
    before = groups["sensed-before"]
    for role in ("near", "stale"):
        book = crop_book(before[role])
        check(set(book) == set(PLOTS), "incomplete initial direct crop observation")
        for row in book.values():
            known = row["known"]
            check(row["valid"] and known["fact"]["mature"] and known.get("packet") is None
                  and known["fact"]["observer"] == before[role]["uuid"]
                  and known["fact"]["tick"] == ticks[1] and known["hops"] == 0,
                  "initial crop fact was not direct")
    check(not before["peer"]["book"], "peer learned before exchange")
    # No nonce normalization: the actual adapter must leave exact private books,
    # records, messages and learned outcomes untouched until explicit sensing.
    for role in ROLES:
        for field in ("book", "outcomes", "memory", "cargo"):
            check(groups["moved-stale"][role][field] == groups["after-effect-before-sense"][role][field],
                  "adapter altered actor surface before sensing: " + field)
        check(policy_surface(groups["moved-stale"][role]) ==
              policy_surface(groups["after-effect-before-sense"][role]),
              "adapter altered policy offers, features or scores before sensing")
    for field in ("records", "totals", "leases"):
        check(snapshots["moved-stale"][field] == snapshots["after-effect-before-sense"][field],
              "adapter leaked through " + field)
    after = groups["sensed-after"]
    states = crop_states(scenario, scenario.trial_id, 3)
    book = crop_book(after["near"])
    check(set(book) == set(PLOTS), "post-effect crop coverage")
    for pos, row in book.items():
        known = row["known"]
        check(row["valid"] and known["fact"]["mature"] == (states[pos] != AIR)
              and known["fact"]["tick"] == ticks[4] and known.get("packet") is None
              and known["fact"]["observer"] == after["near"]["uuid"] and known["hops"] == 0
              and known["sender"] == after["near"]["uuid"], "post-effect native fact")
    check(after["stale"]["book"] == groups["moved-stale"]["stale"]["book"],
          "out-of-range sense refreshed old facts")
    check(not after["peer"]["book"], "out-of-range peer learned before exchange")
    exchanged = groups["exchanged"]
    peer = crop_book(exchanged["peer"])
    check(set(peer) == set(PLOTS), "peer did not receive complete crop facts")
    for pos, row in peer.items():
        known = row["known"]
        check(known["fact"] == book[pos]["known"]["fact"] and known["packet"]
              and known["sender"] == after["near"]["uuid"] and known["hops"] == 1,
              "communication changed provenance or crop fact")
    check(exchanged["stale"]["book"] == after["stale"]["book"], "remote actor received packet")
    sends = [r for r in snapshots["exchanged"]["records"] if r["type"] == "FACTS_SENT"]
    receives = [r for r in snapshots["exchanged"]["records"] if r["type"] == "FACTS_RECEIVED"]
    check(len(sends) == len(receives) == 1 and sends[0]["packet"] == receives[0]["packet"]
          and sends[0]["recipient"] == exchanged["peer"]["uuid"]
          and sends[0]["citizen"] == receives[0]["sender"] == exchanged["near"]["uuid"]
          and receives[0]["citizen"] == exchanged["peer"]["uuid"] and sends[0]["distance"] == 11,
          "packet event provenance")
    sent = sends[0]["facts"]
    check(all(r["known"]["packet"] == sends[0]["packet"] for r in peer.values())
          and set(receives[0]["accepted"]) == {k["fact"]["id"] for k in sent}
          and receives[0]["rejected"] == [] and len(receives[0]["accepted"]) == len(sent)
          and {k["fact"]["id"] for k in sent} == {r["known"]["fact"]["id"] for r in exchanged["peer"]["book"]},
          "packet contents or acceptance differs")
    for role in ROLES:
        expired = crop_book(groups["expired"][role])
        check(set(expired) == set(PLOTS) and all(not r["valid"] for r in expired.values()),
              "expired crop retained as current knowledge")
        for pos, row in expired.items():
            check(row["known"] == crop_book(exchanged[role])[pos]["known"], "expiry rewrote historical fact")
    return dict(mode=scenario.mode, world=world, native_crop_facts=len(PLOTS),
                observed_missing=sum(states[p] == AIR for p in PLOTS),
                source_observation_tick=ticks[4], expiry_tick=ticks[6], method_boundary_only=True)


def verify_private_plans(data, plans, world):
    check(data["schema"] == SCHEMA and data["status"] == "OK" and data["equal"] is True
          and data["world"] == world and data["scope"] == "PRIVATE_UNDISPATCHED_SCENARIOS"
          and data["methodBoundaryOnly"] is True and type(data["tick"]) is int, "private differential scope")
    baseline = base64.b64decode(data["baselineUtf8Base64"],validate=True)
    restored = base64.b64decode(data["restoredUtf8Base64"],validate=True)
    digest = hashlib.sha256(baseline).hexdigest()
    check(baseline == restored and json.loads(baseline,object_pairs_hook=strict_object) == data["baseline"]
          and data["baseline"] == data["restored"] and data["surfaceSha256"] == digest,
          "private differential raw surface disagreement")
    validate(data["baseline"],world)
    check(data["baseline"]["tick"] == data["tick"], "private differential native clock")
    plans = list(plans)
    check(len(plans) == len(data["plans"]) == 8, "private differential plan count")
    for i,(sc,row) in enumerate(zip(plans,data["plans"])):
        check(type(row["index"]) is int and type(row["seed"]) is int
              and row["index"] == i and row["manifest"] == sc.manifest_digest and row["trial"] == sc.trial_id
              and row["mode"] == sc.mode and row["seed"] == sc.seed and row["run"] == sc.journal_run_id
              and row["equal"] is True and row["surfaceSha256"] == digest, "private differential plan identity/hash")
        for canary in (sc.trial_id,sc.manifest_digest,sc.journal_run_id,sc.config.rules[0].rule_id):
            check(canary.encode() not in baseline, "private canary appears in actor surface")
    return digest


def verify_private_plan_phase(data, snapshots, world):
    """Bind the same-tick differential to the recorded, already sensed actors.

    An internally consistent comparison from another session or the empty
    initial state cannot stand in for challenging these native observations.
    """
    before = snapshots["sensed-before"]
    moved = snapshots["moved-stale"]
    baseline = data["baseline"]
    restored = data["restored"]
    check(data["operation"] == "compare-plans" and data["world"] == world
          and before["tick"] <= data["tick"] == baseline["tick"] == restored["tick"] <= moved["tick"] < 1199,
          "private differential is outside its observed actor phase")
    groups = {name:validate(value,world) for name,value in
              (("before",before),("moved",moved),("baseline",baseline),("restored",restored))}
    for surface in (baseline,restored,moved):
        for field in ("session","districts","records","totals","leases"):
            check(surface[field] == before[field], "private differential actor phase differs: " + field)
    for role in ROLES:
        prior = groups["before"][role]
        for name in ("baseline","restored","moved"):
            actor = groups[name][role]
            for field in ("uuid","book","known","outcomes","memory","cargo",
                          "alive","noAi","noGravity","enrolled"):
                check(actor[field] == prior[field], "private differential actor state differs: " + field)
            expected_pose = (40.5,64,.5) if name == "moved" and role == "stale" else (
                prior["x"],prior["y"],prior["z"])
            check((actor["x"],actor["y"],actor["z"]) == expected_pose,
                  "private differential actor pose differs")
            if name != "moved":
                check(policy_surface(actor) == policy_surface(prior),
                      "private differential policy differs from the sensed actor")


def replay(directory, source, expected_slot):
    out = Path(directory)
    plan = read(out / "cohort.json")
    result = read(out / "result.json")
    slot = result["slot"]
    check(slot == expected_slot and plan["protocol"] == "crop-actor-method-boundary-v1"
          and plan["slots"] == ["physical-23001-treatment","physical-23001-sham","physical-23001-noevent"],
          "unexpected actor trial registration")
    sc = Scenario.from_manifest((out / "manifests" / slot).read_bytes())
    world, cohort, fixture, build, loot, measure, context = (out / "binding").read_text().splitlines()
    check(hashlib.sha256((out/"cohort.json").read_bytes()).hexdigest() == cohort
          and plan["source"] == result["source"] and result["world"] == world
          and source == result["source"],
          "cohort identity")
    resources = read(out/"resources.json")
    canonical = lambda value:json.dumps(value,sort_keys=True,separators=(",",":")).encode()
    check(resources["build"]["source"] == result["source"] and resources["fixture"] == fixture
          and [hashlib.sha256(canonical(resources[k])).hexdigest() for k in ("build","loot","measurement")]
          == [build,loot,measure] and hashlib.sha256((out/"stopped/sidecar").read_bytes()).hexdigest() == context,
          "actor runtime resource binding")
    import crop_fixture_registry as registry
    enrolled = registry.inspect(out/"owner.sqlite",slot)
    check(tuple(enrolled[k] for k in ("trial","cohort","run","world","context","attempted")) ==
          (slot,cohort,sc.journal_run_id,world,context,1), "external actor trial enrollment")
    # Check stopped native Anvil blocks independently of the adapter and live JSON.
    from replay_crop_crash_boundary import ChunkReader, block
    from run_colony_reliability_trial import NbtReader
    stopped = out/"stopped"
    saved_world = NbtReader(gzip.decompress((stopped/"hearthbound_world_identity_v1.dat").read_bytes())).root()
    saved_level = NbtReader(gzip.decompress((stopped/"level.dat").read_bytes())).root()
    check(saved_world["data"]["worldUuid"] == world
          and saved_level["Data"]["WorldGenSettings"]["seed"] == sc.seed, "foreign saved actor world")
    states = crop_states(sc,slot,3)
    for cx in (-1,0):
        for cz in (-1,0):
            payload = (stopped/f"chunk_{cx}_{cz}.anvil").read_bytes()
            decode = {1:gzip.decompress,2:zlib.decompress,3:lambda x:x}
            check(payload and payload[0] in decode,"unsupported chunk encoding")
            chunk = ChunkReader(decode[payload[0]](payload[1:])).root()
            check((chunk["xPos"],chunk["zPos"]) == (cx,cz),"wrong saved guard chunk")
            sections = {s["Y"]:s["block_states"] for s in chunk["sections"] if "block_states" in s}
            for x,y,z in CELLS:
                if (x//16,z//16) == (cx,cz):
                    check(block(sections[y//16],x,y,z) == states.get((x,y,z),baseline((x,y,z))),
                          "saved actor trial guard mismatch")
    staged = (out / "stopped/physical-witness").read_bytes()
    header = f"HB-PHYSICAL-1\n{world}\n{sc.journal_run_id}\n{context}\n".encode()
    check(len(staged) == 15*4096 and staged[:4096] == header.ljust(4096,b"\0"), "staging identity")
    previous = "genesis"
    hashes = []
    for i in range(14):
        raw = (out / "receiver" / f"{i:02}.json").read_bytes()
        check(staged[(i+1)*4096:(i+2)*4096] == raw.ljust(4096,b"\0"), "staged actor trial witness")
        previous = verify(raw, i, previous, slot, sc, world, context)
        hashes.append(previous)
    with sc.open_scheduler(out / "stopped/journal", world) as owner:
        wanted = [] if sc.mode == "no_event" else [(1200,hashes[3]),(1240,hashes[7])]
        check(owner.pending is None and [(r.effect_tick,r.evidence_id) for r in owner.receipts
              if r.outcome == "APPLIED"] == wanted and len(owner.receipts) == len(wanted),
              "actor trial scheduler receipts")
    snapshots = {p.stem:read(p) for p in (out/"actors").glob("*.json")}
    from test_crop_actor_boundaries import private_plan_variants
    plans = list(private_plan_variants())
    for i,sc_plan in enumerate(plans):
        check((out/"private-plans"/f"{i}.manifest").read_bytes() == sc_plan.manifest, "private plan bytes replaced")
    differential = read(out/"private-plan-comparison.json")
    verify_private_plans(differential,plans,world)
    verify_private_plan_phase(differential,snapshots,world)
    return verify_actor_snapshots(snapshots, sc, world)
