import copy
import unittest
from crop_treatment_evidence import harvest_items


class HarvestCensusTest(unittest.TestCase):
    def setUp(self):
        self.entity = dict(uuid="aa000000-0000-4000-8000-000000000001", type="minecraft:item",
                           item="minecraft:wheat_seeds", count=5, x=0.5, y=64.25, z=0.5)
        self.guard = dict(rejection="GUARD_ENTITY", entities=[self.entity])
        self.copy = self.entity["uuid"]+",minecraft:wheat_seeds,5,0.5,64.25,0.5"

    def test_stack_count(self):
        self.assertEqual(harvest_items(self.guard,[self.copy]),{"minecraft:wheat":0,"minecraft:wheat_seeds":5})

    def test_bad_observations(self):
        for changes in (dict(x=7),dict(type="minecraft:pig"),dict(count=True),dict(item="minecraft:stone")):
            guard = copy.deepcopy(self.guard)
            guard["entities"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                harvest_items(guard,[self.copy])
        with self.assertRaises(ValueError):
            harvest_items(dict(self.guard,entities=[self.entity,self.entity]),[self.copy,self.copy])
