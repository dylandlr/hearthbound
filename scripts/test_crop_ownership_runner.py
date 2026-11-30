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


if __name__=="__main__":unittest.main()
