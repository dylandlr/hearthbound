"""Synthetic teardown receipt tests; these are not native-world evidence."""
from copy import deepcopy
import json
import unittest

import crop_worker_evidence as evidence

WORLD = "11111111-1111-4111-8111-111111111111"
ACTOR = "22222222-2222-4222-8222-222222222222"


def cfw(value):
    return "CFW "+json.dumps(value)+"\n"


def fixture(frame_count=8):
    plan = dict(protocol="crop-worker-livingtick-v3",
                teardown=dict(strategy="snapshot-before-ticket-release-v1"))
    stopped = dict(schema=evidence.SCHEMA,status="OK",operation="snapshot",state="CAPTURING",reason="",
                   world=WORLD,uuid=ACTOR,ticketX=128,ticketZ=0,frameCount=frame_count,observationOnly=True,
                   snapshot=dict(world=WORLD,enabled=False,draining=False,
                                 actor=dict(uuid=ACTOR,alive=True,x=2056.5,y=64,z=.5)))
    released = dict(schema=evidence.SCHEMA,status="OK",operation="stop",state="STOPPED",reason="",
                    world=WORLD,uuid=ACTOR,ticketX=None,ticketZ=None,frameCount=frame_count,observationOnly=True)
    rows = [("hearthbound-village stop","VILLAGE_OK Stopped; unfinished ownership retained\n"),
            ("hb-crop-worker snapshot",cfw(stopped)),("hb-crop-worker stop",cfw(released)),
            ("hb-crop-worker status",cfw(dict(released,operation="status")))]
    commands = [dict(sequence=i,command=command,response=response) for i,(command,response) in enumerate(rows,1)]
    return [commands,plan,WORLD,ACTOR,stopped,released,frame_count]


def sync_artifacts(args):
    args[0][1]["response"] = cfw(args[4])
    args[0][2]["response"] = cfw(args[5])


class WorkerTeardownTests(unittest.TestCase):
    def reject(self,mutate,sync=False):
        args = fixture()
        mutate(args)
        if sync:
            sync_artifacts(args)
        for i,row in enumerate(args[0],1):
            row["sequence"] = i
        with self.assertRaises(ValueError):
            evidence.verify_teardown(*args)

    def test_stopped_snapshot_under_ticket_precedes_successful_release(self):
        for count in (8,70,192):
            with self.subTest(frame_count=count):
                evidence.verify_teardown(*fixture(count))

    def test_release_before_snapshot_or_unstopped_village_is_rejected(self):
        self.reject(lambda a:a[0].insert(1,a[0].pop(2)))
        self.reject(lambda a:a[0].pop(0))
        self.reject(lambda a:a[0][0].update(response="VILLAGE_REFUSED still running\n"))
        self.reject(lambda a:a[0].insert(2,dict(command="hb-crop-worker status",response="CFW {}")))

    def test_snapshot_and_release_bind_their_own_raw_receipts(self):
        self.reject(lambda a:a[4].update(ticketX=144))
        self.reject(lambda a:a[5].update(world=ACTOR))
        self.reject(lambda a:a[0][1].update(response="CFW {}\n"))
        self.reject(lambda a:a[0][2].update(response="CFW {}\n"))

    def test_both_receipts_require_the_same_world_actor_and_success(self):
        for index in (4,5):
            for key,value in (("world",ACTOR),("uuid",WORLD),("status","REFUSED"),
                              ("reason","identity unavailable"),("observationOnly",False),
                              ("operation","status")):
                with self.subTest(artifact=index,key=key):
                    self.reject(lambda a:a[index].update({key:value}),sync=True)

    def test_disabled_village_and_live_near_actor_must_be_present_in_snapshot(self):
        self.reject(lambda a:a[4]["snapshot"].pop("enabled"),sync=True)
        for key,value in (("enabled",True),("enabled",0),("draining",True),("world",ACTOR)):
            with self.subTest(key=key,value=value):
                self.reject(lambda a:a[4]["snapshot"].update({key:value}),sync=True)
        for key,value in (("uuid",WORLD),("alive",False),("x",2304.5)):
            with self.subTest(actor_field=key):
                self.reject(lambda a:a[4]["snapshot"]["actor"].update({key:value}),sync=True)

    def test_snapshot_requires_capturing_state_and_exact_near_ticket(self):
        for key,value in (("state","STOPPED"),("ticketX",None),("ticketX",144),
                          ("ticketZ",1),("ticketZ",False)):
            with self.subTest(key=key):
                self.reject(lambda a:a[4].update({key:value}),sync=True)

    def test_release_must_stop_capture_and_clear_both_ticket_coordinates(self):
        for key,value in (("state","CAPTURING"),("ticketX",128),("ticketZ",0)):
            with self.subTest(key=key):
                self.reject(lambda a:a[5].update({key:value}),sync=True)
        self.reject(lambda a:a[5].pop("ticketX"),sync=True)
        self.reject(lambda a:a[5].pop("ticketZ"),sync=True)

    def test_frame_count_cannot_change_or_differ_from_retained_pages(self):
        for index in (4,5):
            self.reject(lambda a:a[index].update(frameCount=10),sync=True)
            self.reject(lambda a:a[index].pop("frameCount"),sync=True)
        self.reject(lambda a:(a[4].update(frameCount=10),a[5].update(frameCount=10)),sync=True)

    def test_duplicate_stop_commands_are_not_a_normal_successful_teardown(self):
        self.reject(lambda a:a[0].append(deepcopy(a[0][0])))
        self.reject(lambda a:a[0].append(deepcopy(a[0][2])))

    def test_teardown_strategy_and_protocol_are_prospectively_bound(self):
        self.reject(lambda a:a[1].update(protocol="crop-worker-livingtick-v2"))
        self.reject(lambda a:a[1].pop("teardown"))
        self.reject(lambda a:a[1]["teardown"].update(strategy="release-before-snapshot"))
        self.reject(lambda a:a[1]["teardown"].update(ignore_identity=True))


if __name__ == "__main__":
    unittest.main()
