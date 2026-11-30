"""Synthetic expired/unloaded dwell tests, not native experiment evidence."""
from copy import deepcopy
import unittest

import crop_worker_evidence as evidence
from test_crop_worker_evidence import fixture


def expired_fixture():
    _,far = fixture()
    far.update(tick=140,actorTick=60)
    far["actor"].update(x=evidence.FAR[0],y=evidence.FAR[1],z=evidence.FAR[2])
    frames = []
    for tick,actor_tick in ((720,640),(740,660)):
        for phase in ("before","after"):
            snapshot = deepcopy(far)
            snapshot.update(tick=tick,actorTick=actor_tick)
            for node in snapshot["nodes"]:
                if node["crop"]:
                    node.update(loaded=False,block=None,age=None,mature=None)
            frames.append(dict(phase=phase,snapshot=snapshot))
    expired = deepcopy(frames[-1]["snapshot"])
    return frames,far,expired


class WorkerExpiryTests(unittest.TestCase):
    def reject(self,mutate):
        args = list(expired_fixture())
        self.assertEqual(evidence.verify_expired_unloaded_pairs(*args),2)
        mutate(args)
        with self.assertRaises(ValueError):
            evidence.verify_expired_unloaded_pairs(*args)

    def test_exactly_two_pairs_after_all_four_facts_expire(self):
        self.assertEqual(evidence.verify_expired_unloaded_pairs(*expired_fixture()),2)

    def test_many_early_unloaded_pairs_do_not_replace_two_expired_pairs(self):
        def mutate(args):
            early = deepcopy(args[0][:2])
            for frame in early:
                frame["snapshot"].update(tick=600,actorTick=520)
            args[0] = early*5 + args[0][2:]
        self.reject(mutate)

    def test_exact_age_600_is_still_valid_and_does_not_count(self):
        def mutate(args):
            for frame in args[0][:2]:
                frame["snapshot"]["tick"] = 700
        self.reject(mutate)

    def test_one_later_crop_fact_delays_expiry_for_the_whole_pair(self):
        def mutate(args):
            for snapshot in [args[1]]+[frame["snapshot"] for frame in args[0]]:
                snapshot["actor"]["book"][0]["known"]["fact"]["tick"] = 120
        self.reject(mutate)

    def test_both_sides_of_each_pair_must_be_unloaded(self):
        for index in (0,1):
            with self.subTest(phase=index):
                self.reject(lambda a:a[0][index]["snapshot"]["nodes"][-1].update(loaded=True))

    def test_both_sides_must_preserve_the_far_fact_without_refresh(self):
        for index in (0,1):
            with self.subTest(phase=index):
                self.reject(lambda a:a[0][index]["snapshot"]["actor"]["book"][0]["known"]["fact"].update(mature=False))

    def test_near_or_missing_crop_source_cannot_count(self):
        self.reject(lambda a:a[0][0]["snapshot"]["actor"].update(x=evidence.NEAR[0]))
        self.reject(lambda a:a[0][1]["snapshot"]["nodes"].pop())

    def test_pair_after_the_expired_stage_does_not_prove_prior_dwell(self):
        self.reject(lambda a:a[2].update(tick=739))

    def test_partial_pair_or_different_times_is_rejected(self):
        self.reject(lambda a:a[0].pop())
        self.reject(lambda a:a[0][1]["snapshot"].update(tick=721))
        self.reject(lambda a:a[0][1]["snapshot"].update(actorTick=641))
        self.reject(lambda a:a[0][1].update(phase="before"))


if __name__ == "__main__":
    unittest.main()
