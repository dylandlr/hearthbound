"""Regression checks for artifact updates and Minecraft empty entity regions."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform.startswith("linux"),"native runner uses Linux process ownership")
class ArtifactTests(unittest.TestCase):
    def test_status_updates_are_atomic_but_plan_is_immutable(self):
        from run_crop_ownership import save
        with TemporaryDirectory() as temporary:
            root=Path(temporary)
            save(root/"result.json",dict(status="not_started"))
            save(root/"result.json",dict(status="started"))
            self.assertEqual(json.loads((root/"result.json").read_bytes()),dict(status="started"))
            self.assertFalse((root/"result.json.next").exists())
            save(root/"plan.json",dict(frozen=True))
            with self.assertRaises(ValueError):save(root/"plan.json",dict(frozen=False))
            self.assertEqual(json.loads((root/"plan.json").read_bytes()),dict(frozen=True))

    def test_unfinished_update_cannot_be_overwritten(self):
        from run_crop_ownership import save
        with TemporaryDirectory() as temporary:
            root=Path(temporary);save(root/"result.json",dict(status="started"))
            (root/"result.json.next").write_bytes(b"uncertain interrupted update")
            with self.assertRaises(FileExistsError):save(root/"result.json",dict(status="passed"))
            self.assertEqual(json.loads((root/"result.json").read_bytes()),dict(status="started"))

    def test_only_exact_empty_entity_region_is_absent(self):
        import run_crop_ownership as runner
        with TemporaryDirectory() as temporary,patch.object(runner,"WORLD",Path(temporary)):
            root=Path(temporary)
            for kind in ("region","entities"):
                (root/kind).mkdir();(root/kind/"r.4.-1.mca").write_bytes(b"")
            self.assertIsNone(runner.region_payload("entities",128,-1))
            with self.assertRaises(ValueError):runner.region_payload("region",128,-1)
            (root/"entities/r.4.-1.mca").write_bytes(b"\x00")
            with self.assertRaises(ValueError):runner.region_payload("entities",128,-1)

    def test_empty_canonical_entity_index_is_absent(self):
        import run_crop_ownership as runner
        with TemporaryDirectory() as temporary,patch.object(runner,"WORLD",Path(temporary)):
            root=Path(temporary);(root/"entities").mkdir()
            (root/"entities/r.4.-1.mca").write_bytes(b"\x00"*8192)
            self.assertIsNone(runner.region_payload("entities",128,-1))

    def test_process_witness_requires_unique_java_cwd_and_starttime(self):
        import run_crop_ownership as runner
        with TemporaryDirectory() as temporary:
            root=Path(temporary);proc=root/"proc";proc.mkdir();run=root/"run";run.mkdir()
            def process(pid,cwd):
                directory=proc/str(pid);directory.mkdir();(directory/"comm").write_text("java\n")
                (directory/"cwd").symlink_to(cwd,target_is_directory=True)
                fields=["S"]+["0"]*18+["777"]+["0"]*20
                (directory/"stat").write_text(str(pid)+" (java) "+" ".join(fields))
            process(123,run);process(124,root)
            real_path=Path
            with patch.object(runner,"WORLD",run/"cf07-world"),patch.object(runner,"Path",side_effect=lambda p:proc if p=="/proc" else real_path(p)):
                self.assertEqual(runner.native_process_identity(),dict(pid=123,start_ticks=777,cwd=str(run),comm="java"))
                process(125,run)
                with self.assertRaises(ValueError):runner.native_process_identity()

    def test_cold_ticket_plan_uses_only_original_fixture_envelopes(self):
        from crop_ownership_protocol import SLOTS,cold_load_commands,cold_ticket_commands,geometry
        for slot in SLOTS:
            x,_,z=geometry(slot)["district"]
            self.assertEqual(cold_ticket_commands(slot),[f"forceload add {x-1} {z-1} {x+44} {z+13}","forceload add 2047 -1 2050 2"])
            g=geometry(slot)
            required={(int(p[0])//16,int(p[2])//16) for p in g["event_guard"]+g["worker_crops"]+list(g["nodes"].values())+[g["actor"]]}
            observed={(int(c.split()[3])//16,int(c.split()[5])//16) for c in cold_load_commands(slot)}
            self.assertEqual(observed,required)
            self.assertEqual(len(observed),len(cold_load_commands(slot)))


if __name__=="__main__":unittest.main()
