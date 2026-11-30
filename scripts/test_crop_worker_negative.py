"""Adversarial synthetic worker evidence; none of these fixtures is a native run."""
from copy import deepcopy
import unittest

import crop_worker_evidence as evidence
from test_crop_worker_evidence import ACTOR, SESSION, WORLD, fixture


def wait_records():
    """Two ordinary WAIT options, including real accounting for commanded travel.

    A teleport between ordinary track() calls contributes to travel. Authored WAIT
    has zero predicted cost, but settlement can legitimately record nonzero cost.
    """
    rows = []
    old_session = "77777777-7777-4777-8777-777777777777"

    def row(event_type, tick, *, citizen=False, old=False, **values):
        result = dict(sequence=len(rows)+1, type=event_type, tick=tick, world=WORLD,
                      session=old_session if old else SESSION,
                      policy="AUTHORED_RECIPE_UTILITY_V1")
        if citizen:
            result.update(citizen=ACTOR, x=evidence.NEAR[0], y=64, z=.5, kind="", phase="IDLE")
        result.update(values)
        rows.append(result)
        return result

    district = fixture()[0]["districts"][0]
    row("DISTRICT_CONFIGURED", 80, old=True, district=deepcopy(district), policy="PRIVATE_RECIPE_COST_RLS_V1")
    row("FOOD_TARGET_SET", 80, old=True, target=0, policy="PRIVATE_RECIPE_COST_RLS_V1")
    row("POLICY_CONFIGURED", 80, old=True)
    row("VILLAGER_ENROLLED", 80, old=True, citizen=True)
    row("VILLAGE_STARTED", 90)
    for index, (start, finish, hunger, travel, completed) in enumerate(
            ((100, 140, .301, 248., True), (160, 180, .307, 0., False))):
        job = f"55555555-5555-4555-8555-{index:012d}"
        offer = dict(id="WAIT", citizen=ACTOR, kind="WAIT", distance=0., deficit=0., age=0.,
                     hunger=hunger, evidence="", site=0, auxiliary=0)
        score = dict(id="WAIT", authoredValue=0., predictedTicks=40., predictedCost=0.,
                     success=1., total=0., privateSamples=index)
        decision = row("WORK_DECISION", start, citizen=True, offers=[deepcopy(offer)],
                       scores=[score], selected="WAIT")
        if index:
            decision.update(kind="WAIT", job="55555555-5555-4555-8555-000000000000")
        row("WORK_STARTED", start, citizen=True, kind="WAIT", phase="START", job=job, offer=deepcopy(offer))
        outcome = dict(job=job, citizen=ACTOR, kind="WAIT", features=[1., 0., 0., hunger],
                       start=start, finish=finish, cost=.01*travel, completed=completed, physicalReceipt="")
        row("WORK_SETTLED", finish, citizen=True, kind="WAIT", phase="START", job=job, outcome=outcome,
            reason="WAIT_COMPLETED" if completed else "OPERATOR_CANCELLED_NONMATERIAL_OPTION",
            travel=travel, packets=0, private_samples=index+1)
    row("VILLAGE_STOPPED", 180)
    return rows


def records_of(rows, kind):
    return [row for row in rows if row["type"] == kind]


class WorkerAdversarialTests(unittest.TestCase):
    def rejected_records(self, mutate):
        rows = wait_records()
        mutate(rows)
        with self.assertRaises(ValueError):
            evidence.verify_records(rows, WORLD, ACTOR)

    def test_wait_with_commanded_travel_has_nonzero_realized_cost(self):
        rows = wait_records()
        self.assertEqual(evidence.verify_records(rows, WORLD, ACTOR), (2, 2))
        self.assertEqual(records_of(rows, "WORK_DECISION")[0]["scores"][0]["predictedCost"], 0)
        self.assertEqual(records_of(rows, "WORK_SETTLED")[0]["outcome"]["cost"], 2.48)

    def test_outcome_feature_vector_is_bound_to_the_started_offer(self):
        self.rejected_records(lambda rows: records_of(rows,"WORK_SETTLED")[0]["outcome"]["features"].__setitem__(3,.8))

    def test_wait_cost_must_match_native_travel_and_packet_accounting(self):
        self.rejected_records(lambda rows: records_of(rows,"WORK_SETTLED")[0]["outcome"].update(cost=0))

    def test_settlement_actor_and_job_are_bound_to_work_start(self):
        self.rejected_records(lambda rows: records_of(rows,"WORK_SETTLED")[0]["outcome"].update(citizen=WORLD))
        self.rejected_records(lambda rows: records_of(rows,"WORK_SETTLED")[0].update(job=WORLD))

    def test_all_authored_score_fields_and_sample_count_are_checked(self):
        for key, value in (("authoredValue",1.),("predictedTicks",400.),("predictedCost",.5),
                           ("success",.4),("privateSamples",99)):
            with self.subTest(key=key):
                self.rejected_records(lambda rows: records_of(rows,"WORK_DECISION")[0]["scores"][0].update({key:value}))

    def test_settlement_private_sample_count_is_exact(self):
        self.rejected_records(lambda rows: records_of(rows,"WORK_SETTLED")[0].update(private_samples=99))

    def test_start_requires_the_exact_recorded_decision_offer(self):
        self.rejected_records(lambda rows: records_of(rows,"WORK_STARTED")[0]["offer"].update(hunger=.9))
        self.rejected_records(lambda rows: records_of(rows,"WORK_STARTED")[0].update(tick=101))

    def test_all_public_district_coordinates_are_pinned(self):
        for key in ("depot","mill","flour","water","table","dough","furnace","pantry","well"):
            with self.subTest(key=key):
                before,after = fixture()
                for snapshot in (before,after):
                    snapshot["districts"][0][key] = evidence.packed((2090,64,5))
                with self.assertRaises(ValueError):
                    evidence.verify_pair(before,after,WORLD,ACTOR)

    def test_one_fact_id_cannot_name_different_crop_positions(self):
        before,after = fixture()
        first_id = after["actor"]["book"][0]["known"]["fact"]["id"]
        for row in after["actor"]["book"]:
            row["known"]["fact"]["id"] = first_id
        with self.assertRaises(ValueError):
            evidence.verify_pair(before,after,WORLD,ACTOR)


if __name__ == "__main__":
    unittest.main()
