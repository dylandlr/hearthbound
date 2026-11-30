"""Offline corruption checks for the CF-14 replay. These inputs are constructed."""
import json
from pathlib import Path
import tempfile
import unittest

import replay_crop_crash_boundary as replay
from event_scenarios import Scenario
from test_event_scheduler_crop_context import WORLD, fixture
import test_event_scheduler_crop_treatment as treatment


class CrashReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.sample = treatment.CropTreatmentEvidence()
        self.sample.setUp()
        self.sample.slot = "physical-23001-crash-before-after"
        self.sc = self.sample.scenario = Scenario(fixture(), 23001, "treatment", self.sample.slot)
        self.context = self.sample.context

    def test_missing_start_and_substituted_journal(self):
        journal = self.directory / "journal"
        with self.sc.create_scheduler(journal, WORLD) as owner:
            initial = journal.read_bytes()
            requested = owner.poll(1200)
            pending = journal.read_bytes()
            owner.acknowledge(requested.transition.transition_id, "FAILED", "witness")
        replay.check_journals(initial, pending, self.sc, WORLD)
        for after in (initial, journal.read_bytes(), pending[:-1], initial + pending):
            with self.subTest(after=len(after)), self.assertRaises(ValueError):
                replay.check_journals(initial, after, self.sc, WORLD)

    def test_reordered_or_extra_raw_rows(self):
        block = replay.SEGMENT
        header = f"HB-PHYSICAL-1\n{WORLD}\n{self.sc.journal_run_id}\n{self.context}\n".encode()
        staged = bytearray(header.ljust(15*block, b"\0"))
        prev = "genesis"
        rows = []
        for index, tick in enumerate((1199,1199,1200)):
            row = self.sample.row([])
            row.update(tick=tick, sequence=index, previous=prev, phase="after" if index == 1 else "before")
            if index != 1:
                row["order"] = "highest"
            if tick == 1199:
                del row["transition"]
            data = replay.canonical(row)
            rows.append(data)
            offset = (index+1)*block
            staged[offset:offset+len(data)] = data
            prev = replay.sha(data)
        def check(image, copies):
            return replay.verify_prefix(image, copies, self.sc, WORLD, self.context)
        self.assertEqual(check(staged, rows), prev)
        for wrong in (rows[:2], [rows[1], rows[0], rows[2]], rows + [rows[2]]):
            with self.assertRaises(ValueError):
                check(staged, wrong)
        staged[4*block] = 7
        with self.assertRaisesRegex(ValueError, "AFTER"):
            check(staged, rows)

    def test_cold_reply_order_wrong_jvm_or_resumed_observation(self):
        baseline = replay.canonical(self.sample.row([])["guard"])
        for file in ("ready-before-arm.json","cold-guard.json"):
            (self.directory / file).write_bytes(baseline)
        marker = b"diagnostic"
        (self.directory / replay.MARKER).write_bytes(marker)
        owner = f"CF07 OWNER {self.context} ACTIVE 8 pid=602"
        kill = dict(signal="SIGKILL", server_pid=303, gradle_exit_code=1, boundary_sha256=replay.sha(marker))
        def store(name, record):
            (self.directory / name).write_text(json.dumps(record))
        store("cold-admission.json", dict(owner=owner, rearm=replay.REARM))
        store("cold-scene.json", dict(ages=[7]*8, chest="three stone"))
        store("kill.json", kill)
        calls = [
            ("hb-cf07 inspect","CF07 READY pid=303"),
            ("save-off","Automatic saving is now disabled"), ("save-off","Saving is already turned off"),
            ("hb-cf07 physical-guard","CF07 GUARD "+baseline.decode()+" pid=303"), ("hb-tick arm","CFT RUNNING 999"),
            ("hb-cf07 reservation-status",owner), ("hb-tick arm","CFT "+replay.REARM),
            ("hb-cf07 physical-guard","CF07 GUARD "+baseline.decode()+" pid=602"),
            ("data get block 5 64 3 Items", "three stone")]
        self.assertEqual(replay.check_trace(self.directory, calls, self.context), (303,602))
        for replacement in ([calls[0],calls[2],calls[1],*calls[3:]], [*calls[:5],calls[6],calls[5],*calls[7:]],
                            [*calls[:5],("hb-tick ack fake","CFT ACK 3"),*calls[5:]],
                            [(calls[0][0],"CF07 READY pid=602"),*calls[1:]]):
            with self.assertRaises(ValueError):
                replay.check_trace(self.directory, replacement, self.context)
        for changes in (dict(gradle_exit_code=0), dict(server_pid=602), dict(boundary_sha256="0"*64)):
            store("kill.json", kill | changes)
            with self.assertRaisesRegex(ValueError, "kill"):
                replay.check_trace(self.directory, calls, self.context)

    def test_saved_chunk_wrong_position_and_single_neighbor_change(self):
        sections = {}
        for x, y, z in replay.CELLS:
            if x < 0 or z < 0:
                continue
            palette, words = sections.setdefault(y // 16, ([], [0] * 256))
            state = replay.baseline((x, y, z))
            base, _, props = state.partition("[")
            item = {"Name": base}
            if props:
                item["Properties"] = dict(pair.split("=") for pair in props[:-1].split(","))
            if item not in palette:
                palette.append(item)
            i = (y % 16)*256 + (z % 16)*16 + x % 16
            words[i//16] |= palette.index(item) << (4*(i % 16))
        chunk = {"xPos": 0, "zPos": 0, "sections": [
            {"Y": y, "block_states": {"palette": palette, "data": words}}
            for y, (palette, words) in sections.items()]}
        replay.check_saved_chunk(chunk, 0, 0)
        with self.assertRaisesRegex(ValueError, "wrong guard chunk"):
            replay.check_saved_chunk(chunk, -1, 0)
        palette, words = sections[4]
        block = palette.index({"Name": "minecraft:air"})
        words[0] = (words[0] & ~15) | block
        with self.assertRaisesRegex(ValueError, "saved guard differs at 0,64,0"):
            replay.check_saved_chunk(chunk, 0, 0)

    def test_equal_count_foreign_guard_and_reversed_write_order(self):
        plots = [(0,64,1),(1,64,0),(3,64,0),(3,64,1)]
        sample = self.sample.row(plots)
        diagnostic = {k: sample[k] for k in ("version","slot","world","dimension","run","context","tick","transition","guard")}
        diagnostic.update(boundary="after-full-before-witness", attempts=[f"{x},{y},{z}=true" for x,y,z in plots])
        def read(record):
            return replay.diagnostic(replay.canonical(record), self.sc, WORLD, self.context, plots)
        self.assertEqual(read(diagnostic),4)
        for changes in (dict(attempts=diagnostic["attempts"][::-1]), dict(tick=1200.0), dict(context="0"*64),
                        dict(guard=self.sample.row([(0,64,0),*plots[1:]])["guard"])):
            with self.assertRaises(ValueError):
                read(diagnostic | changes)


if __name__ == "__main__":
    unittest.main()
