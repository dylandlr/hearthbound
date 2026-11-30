"""Synthetic corruptions of the actor witness schema, never native trial evidence.

UUIDs and observations below are authored test inputs. The registered scenario and
its crop subset are real contract inputs, but passing these checks cannot establish
that a citizen observed a native block or received a native message.
"""
from copy import deepcopy
import base64
import hashlib
import json
import math
import unittest
import uuid

from crop_actor_evidence import (PLOTS, SCHEMA, verify_actor_snapshots,
                                 verify_private_plans, verify_private_plan_phase)
from crop_treatment_evidence import AIR, crop_states
from event_scenarios import Scenario
from test_event_scheduler_crop_context import fixture, WORLD, FOREIGN
from test_crop_actor_boundaries import private_plan_variants


SESSION = "10000000-0000-4000-8000-000000000001"
IDS = {role: f"20000000-0000-4000-8000-{index:012d}"
       for index, role in enumerate(("near", "stale", "peer"), 1)}
PACKET = "30000000-0000-4000-8000-000000000001"
DEPOT = (5, 64, -4)
WELL = (21, 63, 1)
NODES = (DEPOT, (20,64,-4), (21,64,-1), (27,64,-4), (31,64,-4), (37,64,-4), WELL, *PLOTS)


def packed(pos):
    x, y, z = pos
    value = ((x & 0x3ffffff) << 38) | ((z & 0x3ffffff) << 12) | (y & 0xfff)
    return value - (1 << 64) if value >= 1 << 63 else value


def point(pos):
    return dict(position=packed(pos), x=pos[0], y=pos[1], z=pos[2])


def native_fact(role, pos, tick, mature):
    identity = str(uuid.uuid5(uuid.UUID(SESSION), f"synthetic/{role}/{pos}/{tick}"))
    return dict(id=identity, observer=IDS[role], tick=tick, position=packed(pos),
                items={"minecraft:wheat_seeds":2} if pos == DEPOT else {},
                mature=mature, water=False)


def direct_book(role, tick, states):
    rows = []
    for pos in (DEPOT, WELL, *PLOTS):
        fact = native_fact(role, pos, tick, states.get(pos) != AIR if pos in PLOTS else False)
        rows.append(dict(**point(pos), known=dict(fact=fact, sender=IDS[role], hops=0), valid=True))
    return sorted(rows, key=lambda row: row["position"])


def event(records, kind, role, tick, **payload):
    position = (8.5, 64, .5) if role == "near" else (9.5, 64, .5) if role == "stale" else (19.5, 64, .5)
    row = dict(sequence=len(records)+1, world=WORLD, session=SESSION, tick=tick, type=kind,
               policy="PRIVATE_RECIPE_COST_RLS_V1", citizen=IDS[role],
               x=position[0], y=position[1], z=position[2], phase="IDLE", kind="")
    row.update(payload)
    records.append(row)


def menus(actor, tick):
    """Build the same public menu shape, using the authored policy's initial scores."""
    current = {row["position"]:row["known"] for row in actor["book"] if row["valid"]}
    offers = []

    def distance(a, b):
        return math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))

    def add(kind, pos, route=(), facts=()):
        here = (actor["x"], actor["y"], actor["z"])
        if kind == "OBSERVE":
            dist = max(0, distance(here, (pos[0]+.5,pos[1]+.5,pos[2]+.5))-14)
        else:
            dist = 0
            for step in route:
                center = tuple(n+.5 for n in step)
                dist += distance(here, center)
                here = center
        auxiliary = packed(pos) if pos else 0
        identity = "WAIT" if kind == "WAIT" else f"{kind}:0:{auxiliary}"
        evidence = ",".join(sorted({known["fact"]["id"] for known in facts}))
        age = min(1,max((tick-known["fact"]["tick"])/600 for known in facts)) if facts else 0
        deficit = 0 if kind == "WAIT" else 1
        offer = dict(id=identity,citizen=actor["uuid"],kind=kind,distance=dist,deficit=deficit,
                     age=age,hunger=.3,evidence=evidence,site=0,auxiliary=auxiliary)
        features = [1,min(1,dist/64),deficit,.3]
        prior = {"HARVEST_REPLANT":100,"OBSERVE":20,"WAIT":40}[kind]
        value = 1.8 if kind == "HARVEST_REPLANT" else .65+.3*age if kind == "OBSERVE" else 0
        predicted = prior+384*features[1]
        cost = .64*features[1]
        total = 0 if kind == "WAIT" else value-.001*predicted-.25*cost
        if kind == "OBSERVE":
            total=max(.03,total)
        score=dict(id=identity,authoredValue=value,predictedTicks=predicted,predictedCost=cost,
                   success=1,total=total,privateSamples=0)
        offers.append(dict(offer=offer,features=features,score=score))

    depot = current.get(packed(DEPOT))
    if depot:
        for pos in PLOTS:
            known=current.get(packed(pos))
            if known and known["fact"]["mature"]:
                add("HARVEST_REPLANT",pos,(DEPOT,pos,DEPOT),(depot,known))
    for pos in NODES:
        if packed(pos) not in current:
            add("OBSERVE",pos)
    add("WAIT",None)
    return sorted(offers,key=lambda row:row["offer"]["id"])


def snapshots_for(mode="treatment"):
    suffix = "noevent" if mode == "no_event" else mode
    scenario = Scenario(fixture(),23001,mode,"physical-23001-"+suffix)
    before_states = crop_states(scenario,scenario.trial_id,2)
    after_states = crop_states(scenario,scenario.trial_id,3)
    snapshots, records = {}, []
    group = {role:dict(role=role,uuid=IDS[role],x=x,y=64,z=.5,alive=True,noAi=True,noGravity=True,
                       enrolled=False,book=[],known=[],offers=[],outcomes=[],memory="{phase:\"IDLE\",enrolled:0b,satiety:70.0d}",cargo={})
             for role,x in (("near",8.5),("stale",9.5),("peer",19.5))}
    district = dict(index=0,origin=packed((-5,64,-9)),depot=packed(DEPOT),mill=packed((13,64,-4)),
                    flour=packed(NODES[1]),water=packed(NODES[2]),table=packed((24,64,-4)),
                    dough=packed(NODES[3]),furnace=packed(NODES[4]),pantry=packed(NODES[5]),
                    well=packed(WELL),crops=[packed(pos) for pos in PLOTS])

    def capture(name,operation,tick,commands):
        actors=deepcopy(list(group.values()))
        for actor in actors:
            current={row["position"]:row for row in actor["book"]}
            for row in actor["book"]:
                row["valid"]=0 <= tick-row["known"]["fact"]["tick"] <=600
            actor["known"]=[dict(**point(pos),valid=packed(pos) in current and current[packed(pos)]["valid"],
                                 value=current[packed(pos)]["known"] if packed(pos) in current and current[packed(pos)]["valid"] else None)
                            for pos in NODES]
            actor["offers"]=menus(actor,tick)
        snapshots[name]=dict(schema=SCHEMA,operation=operation,status="OK",methodBoundaryOnly=True,
                             world=WORLD,dimension="minecraft:overworld",tick=tick,session=SESSION,
                             commands=commands,districts=[district],actors=actors,records=deepcopy(records),
                             totals={"packets":1} if name in ("exchanged","expired") else {},leases={})

    capture("initial","init",900,1)
    for role in ("near","stale"):
        group[role]["book"]=direct_book(role,1080,before_states)
        for row in group[role]["book"]:
            event(records,"LOCAL_OBSERVATION",role,1080,fact=row["known"]["fact"])
    capture("sensed-before","sense",1080,2)
    group["stale"]["x"]=40.5
    capture("moved-stale","move-stale",1081,4)
    capture("after-effect-before-sense","snapshot",1201,5)
    group["near"]["book"]=direct_book("near",1202,after_states)
    for row in group["near"]["book"]:
        event(records,"LOCAL_OBSERVATION","near",1202,fact=row["known"]["fact"])
    capture("sensed-after","sense",1202,6)
    bundle=[row["known"] for row in group["near"]["book"]]
    event(records,"FACTS_SENT","near",1203,packet=PACKET,recipient=IDS["peer"],distance=11,facts=deepcopy(bundle))
    event(records,"FACTS_RECEIVED","peer",1203,packet=PACKET,sender=IDS["near"],
          accepted=[known["fact"]["id"] for known in bundle],rejected=[])
    group["peer"]["book"]=deepcopy(group["near"]["book"])
    for row in group["peer"]["book"]:
        row["known"].update(packet=PACKET,sender=IDS["near"],hops=1)
    group["near"]["memory"]="{phase:\"IDLE\",enrolled:0b,satiety:70.0d,nextExchange:1303L}"
    capture("exchanged","exchange",1203,7)
    capture("expired","snapshot",1803,8)
    return scenario,snapshots


def actor(snapshots,phase,role):
    return next(row for row in snapshots[phase]["actors"] if row["role"]==role)


def crop(snapshots,phase,role):
    return next(row for row in actor(snapshots,phase,role)["book"] if (row["x"],row["y"],row["z"]) in PLOTS)


def private_comparison():
    _, snapshots=snapshots_for()
    plans=list(private_plan_variants())
    baseline=deepcopy(snapshots["sensed-before"])
    baseline["operation"]="private-surface"
    raw=json.dumps(baseline,separators=(",",":"),ensure_ascii=False).encode()
    digest=hashlib.sha256(raw).hexdigest()
    rows=[]
    for index,plan in enumerate(plans):
        rows.append(dict(index=index,manifest=plan.manifest_digest,trial=plan.trial_id,mode=plan.mode,
                         seed=plan.seed,run=plan.journal_run_id,surfaceSha256=digest,equal=True))
    data=dict(schema=SCHEMA,operation="compare-plans",status="OK",methodBoundaryOnly=True,
              scope="PRIVATE_UNDISPATCHED_SCENARIOS",world=WORLD,tick=1080,baseline=baseline,
              restored=deepcopy(baseline),baselineUtf8Base64=base64.b64encode(raw).decode(),
              restoredUtf8Base64=base64.b64encode(raw).decode(),surfaceSha256=digest,plans=rows,equal=True)
    return plans,data


class CropActorEvidenceTests(unittest.TestCase):
    def test_synthetic_registered_arms(self):
        for mode,missing in (("treatment",2),("sham",0),("no_event",0)):
            with self.subTest(mode=mode):
                scenario,snapshots=snapshots_for(mode)
                result=verify_actor_snapshots(snapshots,scenario,WORLD)
                self.assertEqual(result["observed_missing"],missing)
                self.assertTrue(result["method_boundary_only"])

    def reject(self,change):
        scenario,snapshots=snapshots_for()
        change(snapshots)
        with self.assertRaises(ValueError):
            verify_actor_snapshots(snapshots,scenario,WORLD)

    def test_native_crop_fact_corruption(self):
        self.reject(lambda s:crop(s,"sensed-after","near")["known"]["fact"].update(mature=False))

    def test_premature_private_book_edit(self):
        self.reject(lambda s:crop(s,"after-effect-before-sense","near")["known"]["fact"].update(mature=False))

    def test_adapter_cannot_change_policy_without_changing_books(self):
        self.reject(lambda s:actor(s,"after-effect-before-sense","near")["offers"][0]["score"].update(total=999.0))
        self.reject(lambda s:actor(s,"after-effect-before-sense","near")["offers"][0]["offer"].update(evidence="foreign-evidence"))

        def altered_feature(s):
            row=actor(s,"after-effect-before-sense","near")["offers"][0]
            row["offer"]["hunger"] = .7
            row["features"][3] = .7
        self.reject(altered_feature)

    def test_foreign_provenance_and_missing_packet(self):
        for change in (dict(sender=IDS["stale"]),dict(hops=0),dict(packet=None),dict(packet="foreign-packet")):
            with self.subTest(change=change):
                def alter(s):
                    for phase in ("exchanged","expired"):
                        row=crop(s,phase,"peer")
                        row["known"].update(change)
                        for known in actor(s,phase,"peer")["known"]:
                            if known["position"]==row["position"] and known["valid"]:
                                known["value"]=deepcopy(row["known"])
                self.reject(alter)

    def test_stale_actor_cannot_refresh_or_receive(self):
        self.reject(lambda s:crop(s,"sensed-after","stale")["known"]["fact"].update(tick=1202))
        self.reject(lambda s:crop(s,"exchanged","stale")["known"].update(packet=PACKET))

    def test_foreign_world(self):
        self.reject(lambda s:s["sensed-after"].update(world=FOREIGN))

    def test_false_expiry(self):
        self.reject(lambda s:crop(s,"expired","near").update(valid=True))
        self.reject(lambda s:s["expired"].update(tick=1802))

    def test_duplicate_crop_row_is_rejected(self):
        self.reject(lambda s:actor(s,"sensed-after","near")["book"].append(deepcopy(crop(s,"sensed-after","near"))))

    def test_actor_geometry_is_bound(self):
        self.reject(lambda s:actor(s,"sensed-after","stale").update(x=8.5))
        self.reject(lambda s:actor(s,"sensed-after","near").update(x=40.5))

    def test_known_lookup_expiry_agrees_with_book(self):
        def alter(s):
            row=next(r for r in actor(s,"expired","near")["known"] if (r["x"],r["y"],r["z"]) in PLOTS)
            row.update(valid=True,value=crop(s,"expired","near")["known"])
        self.reject(alter)

    def test_direct_fact_cannot_be_relabelled_peer_report(self):
        self.reject(lambda s:crop(s,"sensed-after","near")["known"].update(sender=IDS["peer"],hops=1))

    def test_packet_receiver_acceptance_cannot_omit_crop_fact(self):
        def alter(s):
            for phase in ("exchanged","expired"):
                receive=next(r for r in s[phase]["records"] if r["type"]=="FACTS_RECEIVED")
                receive["accepted"]=[]
        self.reject(alter)

    def test_private_differential_accepts_exact_raw_surface(self):
        plans,data=private_comparison()
        self.assertEqual(verify_private_plans(data,plans,WORLD),data["surfaceSha256"])
        _,snapshots=snapshots_for()
        verify_private_plan_phase(data,snapshots,WORLD)

    def test_private_differential_must_challenge_the_sensed_actor_phase(self):
        def empty_initial(data,snapshots):
            data["baseline"] = deepcopy(snapshots["initial"])
            data["baseline"].update(operation="private-surface",tick=data["tick"])

        def other_session(data,snapshots):
            alternate="10000000-0000-4000-8000-000000000002"
            data["baseline"]["session"]=alternate
            for record in data["baseline"]["records"]:
                record["session"]=alternate

        def wrong_policy(data,snapshots):
            data["baseline"]["actors"][0]["offers"][0]["score"]["total"]=999.0

        def wrong_pose(data,snapshots):
            data["baseline"]["actors"][0]["x"]=10.5

        def wrong_time(data,snapshots):
            data["tick"]=1199
            data["baseline"]["tick"]=1199

        for mutation in (empty_initial,other_session,wrong_policy,wrong_pose,wrong_time):
            with self.subTest(mutation=mutation.__name__):
                plans,data=private_comparison()
                _,snapshots=snapshots_for()
                mutation(data,snapshots)
                raw=json.dumps(data["baseline"],separators=(",",":"),ensure_ascii=False).encode()
                digest=hashlib.sha256(raw).hexdigest()
                data.update(restored=deepcopy(data["baseline"]),surfaceSha256=digest,
                            baselineUtf8Base64=base64.b64encode(raw).decode(),
                            restoredUtf8Base64=base64.b64encode(raw).decode())
                for row in data["plans"]:
                    row["surfaceSha256"]=digest
                # Internally valid hashes and actor snapshots are insufficient.
                verify_private_plans(data,plans,WORLD)
                with self.assertRaises(ValueError):
                    verify_private_plan_phase(data,snapshots,WORLD)

    def test_private_differential_rejects_raw_or_plan_hash_changes(self):
        cases=(lambda d:d.update(baselineUtf8Base64=base64.b64encode(b"{}").decode()),
               lambda d:d.update(restoredUtf8Base64=base64.b64encode(base64.b64decode(d["baselineUtf8Base64"])+b"\n").decode()),
               lambda d:d["plans"][3].update(surfaceSha256="0"*64),
               lambda d:d["plans"][3].update(manifest="0"*64),
               lambda d:d["plans"][3].update(trial="foreign-plan"),
               lambda d:d.update(surfaceSha256="0"*64),
               lambda d:d.update(world=FOREIGN))
        for index,change in enumerate(cases):
            with self.subTest(case=index):
                plans,data=private_comparison()
                change(data)
                with self.assertRaises(ValueError):
                    verify_private_plans(data,plans,WORLD)

    def test_private_differential_preserves_integer_types(self):
        for key,value in (("index",3.0),("seed",47013.0)):
            with self.subTest(key=key):
                plans,data=private_comparison()
                data["plans"][3][key]=value
                with self.assertRaises(ValueError):
                    verify_private_plans(data,plans,WORLD)

    def test_outer_serializer_cannot_drop_explicit_nulls_from_hashed_snapshot(self):
        plans,data=private_comparison()
        removed=0
        for field in ("baseline","restored"):
            for actor in data[field]["actors"]:
                for row in actor["known"]:
                    if row.get("value","missing") is None:
                        del row["value"]
                        removed+=1
        self.assertGreater(removed,0,"null-field challenge was vacuous")
        with self.assertRaisesRegex(ValueError,"raw surface disagreement"):
            verify_private_plans(data,plans,WORLD)

    def test_private_canary_rejected_even_with_consistent_hashes(self):
        plans,data=private_comparison()
        data["baseline"]["actors"][0]["memory"] += plans[0].trial_id
        data["restored"]=deepcopy(data["baseline"])
        raw=json.dumps(data["baseline"],separators=(",",":"),ensure_ascii=False).encode()
        digest=hashlib.sha256(raw).hexdigest()
        data.update(baselineUtf8Base64=base64.b64encode(raw).decode(),
                    restoredUtf8Base64=base64.b64encode(raw).decode(),surfaceSha256=digest)
        for row in data["plans"]:
            row["surfaceSha256"]=digest
        with self.assertRaises(ValueError):
            verify_private_plans(data,plans,WORLD)


if __name__=="__main__":
    unittest.main()
