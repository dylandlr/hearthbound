"""Corrupt one physical observation at a time while keeping its other witnesses intact."""
import base64
import hashlib
import json
import unittest

from crop_treatment_evidence import (AIR, CELLS, PLOTS, STOCK, WHEAT, baseline, crop_states, fixture_sha,
                                     verify, verify_crash_boundary)
from event_scenarios import Scenario
from test_event_scheduler_crop_context import WORLD, fixture


class CropTreatmentEvidence(unittest.TestCase):
    def setUp(self):
        self.slot = "physical-23001-treatment"
        self.scenario = Scenario(fixture(), 23001, "treatment", self.slot)
        self.context = "e" * 64
        self.prev = "c" * 64

    def row(self, destroyed=None):
        # Coordinates frozen by the original six-slot admission fixture.
        if destroyed is None:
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

    def test_interrupted_start_diagnostic_and_guard(self):
        plots = [(0, 64, 1), (1, 64, 0), (3, 64, 0), (3, 64, 1)]
        for suffix, boundary, removed in (("before-write", "before-first-write", []),
                                          ("before-after", "after-full-before-witness", plots)):
            self.slot = f"physical-23001-crash-{suffix}"
            self.scenario = Scenario(fixture(), 23001, "treatment", self.slot)
            sample = self.row(removed)
            row = {k: sample[k] for k in ("version", "slot", "world", "dimension", "run", "context", "tick", "transition", "guard")}
            row.update(boundary=boundary, attempts=[f"{x},{y},{z}=true" for x, y, z in removed])

            def validate(**changes):
                return verify_crash_boundary(json.dumps(dict(row, **changes)).encode(), self.slot,
                                             self.scenario, WORLD, self.context)

            self.assertEqual(sum(b == AIR for b in validate().values()), len(removed))
            invalid_attempts = list(reversed(row["attempts"])) if removed else ["0,64,1=true"]
            for change in (dict(attempts=invalid_attempts), dict(transition="foreign"), dict(tick=1200.0),
                           dict(version=True), dict(guard=self.row([] if removed else plots)["guard"])):
                with self.subTest(slot=self.slot, change=next(iter(change))), self.assertRaises(ValueError):
                    validate(**change)
            with self.assertRaises(ValueError):
                verify(json.dumps(sample).encode(), 3, self.prev, self.slot, self.scenario, WORLD, self.context)

    def test_receiver_ends_exactly_before_after_witness(self):
        from run_crop_treatment import STAGE_BYTES, buffer_header, interrupted_frames

        self.slot = "physical-23001-crash-before-after"
        self.scenario = Scenario(fixture(), 23001, "treatment", self.slot)
        key = (self.slot, "a" * 64, self.scenario.journal_run_id, WORLD, self.context)
        image = bytearray(buffer_header(key).ljust(15 * STAGE_BYTES, b"\0"))
        frames = []
        prev = "genesis"
        for index, tick in enumerate((1199, 1199, 1200)):
            row = self.row([])
            row.update(sequence=index, tick=tick, phase="after" if index == 1 else "before", previous=prev)
            if index != 1:
                row["order"] = "highest"
            if tick == 1199:
                del row["transition"]
            raw = json.dumps(row, separators=(",", ":")).encode()
            offset = (index + 1) * STAGE_BYTES
            image[offset:offset + len(raw)] = raw
            frames.append(raw)
            prev = hashlib.sha256(raw).hexdigest()
        self.assertEqual(interrupted_frames(bytes(image), key, self.scenario), frames)
        for offset in (0, 2 * STAGE_BYTES, 4 * STAGE_BYTES):
            changed = image.copy()
            changed[offset] = ord("x")
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                interrupted_frames(bytes(changed), key, self.scenario)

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
