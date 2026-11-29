"""Corrupt one physical observation at a time while keeping its other witnesses intact."""
import base64
import hashlib
import json
import unittest

from crop_treatment_evidence import AIR, CELLS, PLOTS, STOCK, WHEAT, baseline, crop_states, fixture_sha, verify
from event_scenarios import Scenario
from test_event_scheduler_crop_context import WORLD, fixture


class CropTreatmentEvidence(unittest.TestCase):
    def setUp(self):
        self.slot = "physical-23001-treatment"
        self.scenario = Scenario(fixture(), 23001, "treatment", self.slot)
        self.context = "e" * 64
        self.prev = "c" * 64

    def row(self):
        # Coordinates frozen by the original six-slot admission fixture.
        destroyed = {(0, 64, 1), (1, 64, 0), (3, 64, 0), (3, 64, 1)}
        cells = [AIR if p in destroyed else baseline(p) for p in CELLS]
        palette = list(dict.fromkeys(cells))
        guard = dict(version=1, template=fixture_sha(), palette=palette,
                     blocks=base64.b64encode(bytes(palette.index(block) for block in cells)).decode(),
                     blockEntities=[dict(x=5, y=64, z=3, type="minecraft:chest", stock=STOCK.copy(), extra=False)],
                     entities=[], light=[11]*8, rejection="")
        plots = [f"{x},{z}," + ("minecraft:air,-1" if (x,64,z) in destroyed else "minecraft:wheat,7")
                 + ",minecraft:farmland,7" for x,_,z in PLOTS]
        start = self.scenario.schedule.timeline[0]
        run = self.scenario.journal_run_id
        return dict(version=1, slot=self.slot, world=WORLD, dimension="minecraft:overworld", run=run,
                    context=self.context, tick=1200, phase="after", sequence=3, previous=self.prev,
                    order="highest,communication,perception-watch,lowest", plots=plots, items=[], chest=STOCK.copy(),
                    transition=f"{WORLD}:{run}:{start.transition_id}", guard=guard)

    def check(self, raw):
        return verify(raw, 3, self.prev, self.slot, self.scenario, WORLD, self.context)

    def test_frozen_template_and_selected_crops(self):
        self.assertEqual(fixture_sha(), "771eb394e1c442d6c7c62e20c286d56d1ba899d8ebe080e714a6add92ab1a0c0")
        row = json.dumps(self.row()).encode()
        self.assertEqual(self.check(row), hashlib.sha256(row).hexdigest())
        for seed in (23001, 23002):
            for mode, suffix in (("treatment", "treatment"), ("sham", "sham"), ("no_event", "noevent")):
                slot = f"physical-{seed}-{suffix}"
                s = Scenario(fixture(), seed, mode, slot)
                self.assertEqual(list(crop_states(s, slot, 2).values()).count(WHEAT), 8)
                self.assertEqual(list(crop_states(s, slot, 13).values()).count(WHEAT), 4 if mode == "treatment" else 8)
        for suffix, missing in (("cut-0",0), ("cut-1",1), ("cut-3",3), ("drift",1), ("crash-1",1)):
            slot = f"physical-23001-{suffix}"
            scenario = Scenario(fixture(), 23001, "treatment", slot)
            states = crop_states(scenario, slot, 3)
            self.assertEqual(list(states.values()).count(AIR), missing)
            self.assertEqual(states[1,64,0] == "minecraft:wheat[age=6]", suffix == "drift")
            with self.assertRaises(ValueError):
                crop_states(scenario, slot, 4)
        with self.assertRaises(ValueError):
            crop_states(Scenario(fixture(), 23001, "sham", self.slot), self.slot, 3)

    def test_corruption_under_unchanged_observations(self):
        for path, value in [
            (("world",), "foreign"), (("context",), "3"*64), (("tick",), 1201), (("previous",), "genesis"),
            (("sequence",), 3.0), (("phase",), "before"), (("transition",), "unbound"),
            (("guard","palette",0), AIR), (("guard","blocks"), ""), (("guard","light",0), True),
            (("guard","entities"), [{"type":"minecraft:item"}]), (("guard","blockEntities",0,"extra"), 0),
            (("guard","blockEntities",0,"x"), 5.0), (("guard","blockEntities",0,"y"), 64.0),
            (("guard","blockEntities",0,"z"), 3.0), (("guard","blockEntities",0,"stock"), []), (("guard","rejection"), "GUARD_ENTITY"),
            (("plots",0), "0,0,minecraft:wheat,7,minecraft:dirt,-1"), (("chest",), []), (("items",), ["wheat"])]:
            with self.subTest(path=path):
                row = self.row()
                parent = row
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = value
                with self.assertRaises(ValueError):
                    self.check(json.dumps(row).encode())
        # Move a deleted block to its unselected neighbor while preserving the total.
        row = self.row()
        blocks = bytearray(base64.b64decode(row["guard"]["blocks"]))
        i, j = CELLS.index((0,64,0)), CELLS.index((0,64,1))
        blocks[i], blocks[j] = blocks[j], blocks[i]
        row["guard"]["blocks"] = base64.b64encode(blocks).decode()
        with self.assertRaises(ValueError):
            self.check(json.dumps(row).encode())
        with self.assertRaises(ValueError):
            self.check(json.dumps(self.row()).replace('"tick": 1200', '"tick": 1200, "tick": 1200').encode())
