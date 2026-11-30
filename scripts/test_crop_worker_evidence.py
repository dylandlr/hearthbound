"""Negative replay oracles using synthetic snapshots, never native trial claims."""
from copy import deepcopy
import math
import unittest

import crop_worker_evidence as evidence

WORLD = "11111111-1111-4111-8111-111111111111"
ACTOR = "22222222-2222-4222-8222-222222222222"
SESSION = "33333333-3333-4333-8333-333333333333"


def fixture():
    p = evidence.packed
    origin = (2043,64,-9)
    offsets = dict(depot=(10,0,5),mill=(18,0,5),flour=(25,0,5),water=(26,0,8),
                   table=(29,0,5),dough=(32,0,5),furnace=(36,0,5),pantry=(42,0,5),well=(26,-1,10))
    xyz = {k:tuple(origin[i]+offset[i] for i in range(3)) for k,offset in offsets.items()}
    district = deepcopy(evidence.DISTRICT)
    coords = [xyz[k] for k in ("depot","flour","water","dough","furnace","pantry","well")]+list(evidence.PLOTS)
    nodes = []
    for x,y,z in coords:
        crop = (x,y,z) in evidence.PLOTS
        distance = math.dist((x+.5,y+.5,z+.5),evidence.NEAR)
        nodes.append(dict(position=p((x,y,z)),x=x,y=y,z=z,chunkX=x//16,chunkZ=z//16,distance=distance,
                          loaded=True,crop=crop,block="minecraft:wheat" if crop else "minecraft:chest",
                          age=7 if crop else None,mature=True if crop else None))
    known = [dict(position=n["position"],x=n["x"],y=n["y"],z=n["z"],valid=False,value=None) for n in nodes]
    actor = dict(uuid=ACTOR,x=evidence.NEAR[0],y=64,z=.5,alive=True,enrolled=True,noAi=True,noGravity=True,
                 cargo={},active=False,kind="",phase="IDLE",satiety=70,book=[],known=known,outcomes=[],
                 metabolismTick=80,memory="{}")
    before = dict(world=WORLD,dimension="minecraft:overworld",tick=100,actorTick=20,session=SESSION,
                  enabled=True,draining=False,adaptive=False,foodTarget=0,keepTicking=False,failure="",
                  leases={},totals={},citizens=[ACTOR],districts=[district],actor=actor,nodes=nodes,
                  recordOffset=0,recordTotal=0,records=[])
    after = deepcopy(before)
    after["actor"]["metabolismTick"] = 100
    for i,point in enumerate(evidence.PLOTS):
        position=p(point)
        fact=dict(id=f"44444444-4444-4444-8444-{i:012d}",observer=ACTOR,tick=100,position=position,
                  items={},mature=True,water=False)
        value=dict(fact=fact,sender=ACTOR,hops=0)
        after["actor"]["book"].append(dict(position=position,x=point[0],y=point[1],z=point[2],known=value,valid=True))
        for row in after["actor"]["known"]:
            if row["position"]==position:
                row.update(value=value,valid=True)
        after["records"].append(dict(sequence=i+1,world=WORLD,session=SESSION,tick=100,citizen=ACTOR,
                                     type="LOCAL_OBSERVATION",fact=fact))
    after["recordTotal"]=4
    return before,after


class WorkerEvidenceTests(unittest.TestCase):
    def rejected(self, mutate):
        before,after=fixture()
        mutate(before,after)
        with self.assertRaises(ValueError):
            evidence.verify_pair(before,after,WORLD,ACTOR)

    def test_valid_native_pair_shape(self):
        self.assertEqual(evidence.verify_pair(*fixture(),WORLD,ACTOR),4)

    def test_living_tick_time_cannot_be_relabelled(self):
        self.rejected(lambda a,b:b.update(tick=101))

    def test_entity_tick_must_reach_production_cadence(self):
        self.rejected(lambda a,b:(a.update(actorTick=21),b.update(actorTick=21)))

    def test_native_source_cannot_change_between_handlers(self):
        self.rejected(lambda a,b:b["nodes"][-1].update(block="minecraft:air",age=None,mature=False))

    def test_new_fact_requires_native_record(self):
        self.rejected(lambda a,b:(b["records"].pop(),b.update(recordTotal=3)))

    def test_fact_cannot_claim_foreign_observer(self):
        self.rejected(lambda a,b:b["actor"]["book"][0]["known"]["fact"].update(observer=WORLD))

    def test_fact_state_must_match_loaded_crop(self):
        self.rejected(lambda a,b:b["actor"]["book"][0]["known"]["fact"].update(mature=False))

    def test_unloaded_node_cannot_hide_a_block_read(self):
        self.rejected(lambda a,b:(a["nodes"][-1].update(loaded=False),b["nodes"][-1].update(loaded=False)))

    def test_distance_cannot_forge_sensing_eligibility(self):
        self.rejected(lambda a,b:(a["nodes"][-1].update(distance=100),b["nodes"][-1].update(distance=100)))

    def test_duplicate_book_position_rejected(self):
        self.rejected(lambda a,b:b["actor"]["book"].append(deepcopy(b["actor"]["book"][0])))

    def test_known_validity_cannot_disagree_with_book(self):
        self.rejected(lambda a,b:b["actor"]["known"][-1].update(valid=False,value=None))

    def test_production_metabolism_tick_is_observed(self):
        self.rejected(lambda a,b:b["actor"].update(metabolismTick=80))

    def test_productive_work_is_not_wait(self):
        self.rejected(lambda a,b:b["actor"].update(kind="HARVEST_REPLANT",phase="FARM_CROP"))

    def test_custody_cannot_be_cleared_in_a_fake_snapshot(self):
        self.rejected(lambda a,b:b["actor"].update(cargo={"minecraft:wheat_seeds":1}))

    def test_policy_outcome_requires_exact_settlement(self):
        outcome=dict(job="55555555-5555-4555-8555-555555555555",citizen=ACTOR,kind="WAIT",
                     start=50,finish=100,cost=0,physicalReceipt="",completed=True,features=[1,0,0,.3])
        self.rejected(lambda a,b:b["actor"]["outcomes"].append(outcome))

    def test_no_refresh_within_100_ticks_for_unchanged_fact(self):
        _,prior=fixture()
        before=deepcopy(prior)
        before.update(tick=120,actorTick=40,records=[],recordOffset=4,recordTotal=4)
        before["actor"]["metabolismTick"]=100
        after=deepcopy(before)
        after["actor"]["metabolismTick"]=120
        self.assertEqual(evidence.verify_pair(before,after,WORLD,ACTOR),0)

    def test_loaded_change_refreshes_before_100_tick_age(self):
        _,prior=fixture()
        before=deepcopy(prior)
        before.update(tick=120,actorTick=40,records=[],recordOffset=4,recordTotal=4)
        before["actor"]["metabolismTick"]=100
        pos=next(iter(evidence.POSITIONS))
        for n in before["nodes"]:
            if n["position"]==pos:
                n.update(block="minecraft:air",age=None,mature=False)
        after=deepcopy(before)
        after["actor"]["metabolismTick"]=120
        value=next(r["known"] for r in after["actor"]["book"] if r["position"]==pos)
        value["fact"].update(id="66666666-6666-4666-8666-666666666666",tick=120,mature=False)
        for r in after["actor"]["known"]:
            if r["position"]==pos:r["value"]=value
        after["records"]=[dict(sequence=5,type="LOCAL_OBSERVATION",world=WORLD,session=SESSION,
                                tick=120,citizen=ACTOR,fact=value["fact"])]
        after["recordTotal"]=5
        self.assertEqual(evidence.verify_pair(before,after,WORLD,ACTOR),1)

    def test_unwitnessed_sensor_and_work_events_are_rejected(self):
        for kind in ("LOCAL_OBSERVATION","WORK_DECISION","WORK_STARTED","WORK_SETTLED"):
            record=dict(sequence=1,type=kind,reason="WAIT_COMPLETED")
            evidence.verify_frame_coverage([record],{1})
            with self.assertRaises(ValueError):
                evidence.verify_frame_coverage([record],set())

    def test_explicit_operator_cancellation_is_not_a_tick_claim(self):
        evidence.verify_frame_coverage([dict(sequence=1,type="WORK_SETTLED",
                                             reason="OPERATOR_CANCELLED_NONMATERIAL_OPTION")],set())


if __name__ == "__main__":
    unittest.main()
