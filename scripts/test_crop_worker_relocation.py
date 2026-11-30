"""Synthetic relocation contract tests; these are not native trial evidence."""
from copy import deepcopy
import json
import unittest

import crop_worker_evidence as evidence

WORLD = "11111111-1111-4111-8111-111111111111"
ACTOR = "22222222-2222-4222-8222-222222222222"
SELECTOR = "@e[type=minecraft:villager,tag=cf_worker,limit=1]"
NEAR = f"tp {SELECTOR} 2056.5 64 0.5"
FAR = f"tp {SELECTOR} 2304.5 64 0.5"
CHANGE = "fill 2048 64 0 2048 64 1 minecraft:air replace"


def cfw(value):
    return "CFW "+json.dumps(value)+"\n"


def fixture(slot=evidence.SLOTS[2]):
    stale = slot == evidence.SLOTS[2]
    plan = dict(protocol="crop-worker-livingtick-v3",relocation=dict(
        strategy="vanilla-double-teleport-v1" if stale else "none",
        far_teleports=2 if stale else 0,near_initial_teleports=1,near_return_teleports=1 if stale else 0))
    ticket = dict(schema=evidence.SCHEMA,status="OK",state="CAPTURING",reason="",
                  operation="reticket",world=WORLD,uuid=ACTOR,ticketX=144,ticketZ=0,observationOnly=True)
    far = dict(schema=evidence.SCHEMA,status="OK",state="CAPTURING",reason="",
               operation="snapshot",world=WORLD,uuid=ACTOR,
               snapshot=dict(world=WORLD,actor=dict(uuid=ACTOR,x=2304.5,y=64,z=.5)))
    near_receipt = "Teleported Aster to 2056.500000, 64.000000, 0.500000\n"
    far_receipt = "Teleported Aster · wait to 2304.500000, 64.000000, 0.500000\n"
    rows = [(NEAR,near_receipt),("hearthbound-village start","VILLAGE_OK")]
    if stale:
        rows += [("forceload add 2304 0","Marked chunk [144, 0]"),
                 (FAR,far_receipt),(FAR,far_receipt),
                 ("hb-crop-worker reticket",cfw(ticket)),("hb-crop-worker snapshot",cfw(far)),
                 (CHANGE,"Successfully filled 2 blocks"),
                 ("forceload remove 2043 -9 2086 4","Unmarked"),
                 ("forceload remove 2304 0","Unmarked"),(NEAR,near_receipt),
                 ("forceload remove 2048 0","Unmarked")]
    commands = [dict(sequence=i,command=command,response=response) for i,(command,response) in enumerate(rows,1)]
    return commands,plan,slot,WORLD,ACTOR,ticket if stale else None,far if stale else None


class WorkerRelocationTests(unittest.TestCase):
    def reject(self, mutate, slot=evidence.SLOTS[2]):
        args = list(fixture(slot))
        mutate(args)
        # Mutations of ordering/content must fail independently of sequence gaps.
        for i,row in enumerate(args[0],1):
            row["sequence"] = i
        with self.assertRaises(ValueError):
            evidence.verify_relocation(*args)

    def test_native_command_contract_for_all_three_slots(self):
        for slot in evidence.SLOTS:
            with self.subTest(slot=slot):
                evidence.verify_relocation(*fixture(slot))

    def test_both_far_teleports_are_required_and_no_third_is_allowed(self):
        self.reject(lambda a:a[0].pop(3))
        self.reject(lambda a:a[0].insert(4,deepcopy(a[0][3])))

    def test_far_teleports_are_consecutive_before_reticket(self):
        self.reject(lambda a:a[0].insert(4,dict(command="hb-crop-worker status",response="CFW {}")))
        self.reject(lambda a:a[0].insert(4,a[0].pop(5)))

    def test_each_teleport_requires_native_success_at_exact_coordinates(self):
        for index in (0,3,4,10):
            with self.subTest(index=index):
                self.reject(lambda a:a[0][index].update(response="No entity was found\n"))
                self.reject(lambda a:a[0][index].update(response="Teleported Aster to 0.000000, 64.000000, 0.500000\n"))

    def test_wrong_actor_destination_or_additional_nested_teleport_is_rejected(self):
        self.reject(lambda a:a[0][4].update(command=FAR.replace("cf_worker","other_worker")))
        self.reject(lambda a:a[0][4].update(command=FAR.replace("2304.5","2305.5")))
        self.reject(lambda a:a[0].append(dict(command="execute as @s run teleport @s 0 64 0",response="Teleported")))
        self.reject(lambda a:a[0].append(deepcopy(a[0][0])))

    def test_additional_namespaced_teleports_are_rejected(self):
        for command in ("minecraft:tp @s 0 64 0","minecraft:teleport @s 0 64 0",
                        "execute as @s run minecraft:tp @s 0 64 0",
                        "execute as @s run minecraft:teleport @s 0 64 0"):
            with self.subTest(command=command):
                self.reject(lambda a:a[0].append(dict(command=command,response="Teleported")))

    def test_initial_near_relocation_precedes_start_in_every_arm(self):
        for slot in evidence.SLOTS:
            with self.subTest(slot=slot):
                self.reject(lambda a:a[0].insert(1,a[0].pop(0)),slot)

    def test_near_return_follows_change_and_both_initial_ticket_removals(self):
        self.reject(lambda a:a[0].insert(7,a[0].pop(10)))
        self.reject(lambda a:a[0].insert(9,a[0].pop(10)))
        self.reject(lambda a:a[0].pop(8))
        self.reject(lambda a:a[0].pop(9))

    def test_raw_far_artifacts_cannot_be_replaced(self):
        self.reject(lambda a:a[5].update(ticketX=128))
        self.reject(lambda a:a[6]["snapshot"]["actor"].update(x=2056.5))

    def test_far_ticket_binds_native_world_actor_chunk_and_state(self):
        for key,value in (("world",ACTOR),("uuid",WORLD),("ticketX",128),("ticketZ",1),
                          ("operation","status"),("status","REFUSED"),("state","HELD"),
                          ("reason","failed"),("observationOnly",False)):
            with self.subTest(key=key):
                def mutate(args):
                    args[5][key] = value
                    args[0][5]["response"] = cfw(args[5])
                self.reject(mutate)

    def test_far_snapshot_binds_native_world_actor_and_pose(self):
        for key,value in (("world",ACTOR),("uuid",WORLD),("operation","status")):
            with self.subTest(key=key):
                def mutate(args):
                    args[6][key] = value
                    args[0][6]["response"] = cfw(args[6])
                self.reject(mutate)
        def wrong_pose(args):
            args[6]["snapshot"]["actor"]["x"] = 2056.5
            args[0][6]["response"] = cfw(args[6])
        self.reject(wrong_pose)

    def test_far_snapshot_precedes_crop_change_and_ticket_removal(self):
        self.reject(lambda a:a[0].insert(2,a[0].pop(7)))
        self.reject(lambda a:a[0].insert(2,a[0].pop(8)))

    def test_protocol_and_relocation_plan_are_exact(self):
        self.reject(lambda a:a[1].update(protocol="crop-worker-livingtick-v1"))
        self.reject(lambda a:a[1].pop("relocation"))
        for key,value in (("strategy","single-teleport"),("far_teleports",1),
                          ("near_initial_teleports",True),("near_return_teleports",0),
                          ("undeclared_reset",True)):
            with self.subTest(key=key):
                self.reject(lambda a:a[1]["relocation"].update({key:value}))

    def test_loaded_arms_cannot_claim_or_perform_far_relocation(self):
        for slot in evidence.SLOTS[:2]:
            with self.subTest(slot=slot):
                self.reject(lambda a:a[0].append(dict(command=FAR,response="Teleported")),slot)
                self.reject(lambda a:a.__setitem__(5,fixture()[5]),slot)
                self.reject(lambda a:a[1]["relocation"].update(far_teleports=2),slot)


if __name__ == "__main__":
    unittest.main()
