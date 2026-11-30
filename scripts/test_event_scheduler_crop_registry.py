from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from crop_fixture_registry import declare, inspect, record
from event_scenarios import Scenario
from test_event_scheduler_crop_context import FOREIGN, INPUTS, WORLD, fixture, oracle
from hashlib import sha256


class RegistryContract(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "external.sqlite"
        self.manifests = []
        self.keys = []
        for mode in ("treatment", "sham", "no_event"):
            s = Scenario(fixture(), 23001, mode, "trial-" + mode)
            manifest = self.root / mode
            manifest.write_bytes(s.manifest)
            self.manifests.append(manifest)
            ctx = sha256(oracle(s, WORLD, INPUTS)[0]).hexdigest()
            self.keys.append((s.trial_id, INPUTS[0], s.journal_run_id, WORLD, ctx))
        declare(self.db, INPUTS[0], self.manifests)
        self.key = self.keys[-1]

    def cli(self, *args):
        return [sys.executable, str(Path(__file__).with_name("crop_fixture_registry.py")), *map(str, args)]

    def test_declarations_include_unstarted_controls_and_survive_reopen(self):
        for key in self.keys:
            row = inspect(self.db, key[0])
            self.assertEqual((row["run"], row["world"], row["attempted"]), (key[2], None, 0))
        with self.assertRaises(FileExistsError):
            declare(self.db, INPUTS[0], self.manifests)
        with self.assertRaises(ValueError):
            declare(self.root / "duplicate", INPUTS[0], self.manifests * 2)
        self.assertFalse((self.root / "duplicate").exists())

    def test_foreign_fields_and_second_world_rejected_including_empty_control(self):
        record(self.db, "enroll", *self.key)
        with self.assertRaises(sqlite3.IntegrityError):
            record(self.db, "enroll", *self.keys[0])
        with self.assertRaises(ValueError):
            record(self.db, "enroll", *self.key[:3], FOREIGN, self.key[-1])
        for i, alt in enumerate(("unknown", "a"*64, self.keys[0][2], FOREIGN, self.keys[0][-1])):
            key = list(self.key)
            key[i] = alt
            with self.subTest(i=i), self.assertRaises(ValueError):
                record(self.db, "begin-attempt", *key)
        self.assertEqual(inspect(self.db, self.key[0])["attempted"], 0)

    def test_concurrent_processes_cannot_consume_the_same_attempt(self):
        record(self.db, "enroll", *self.key)
        command = self.cli("begin-attempt", self.db, *self.key)
        procs = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
        outputs = [p.communicate(timeout=15) for p in procs]
        self.assertEqual(sorted(p.returncode for p in procs), [0, 1, 1, 1])
        self.assertEqual(sum(b"already consumed" in err for _, err in outputs), 3)

    def test_owner_exit_after_commit_rejects_original_binding(self):
        record(self.db, "enroll", *self.key)
        script = "import os,sys; from crop_fixture_registry import record; record(*sys.argv[1:]); os._exit(23)"
        result = subprocess.run([sys.executable, "-c", script, str(self.db), "begin-attempt", *self.key],
                                cwd=Path(__file__).parent)
        self.assertEqual(result.returncode, 23)
        # Re-present the exact original identity after restart, including the pristine context.
        with self.assertRaises(ValueError):
            record(self.db, "begin-attempt", *self.key)
        self.assertEqual(inspect(self.db, self.key[0])["attempted"], 1)

    def test_missing_partial_and_foreign_schema_are_preserved(self):
        path = self.root / "missing"
        with self.assertRaises(sqlite3.Error):
            inspect(path, self.key[0])
        with self.assertRaises(sqlite3.Error):
            record(path, "enroll", *self.key)
        self.assertFalse(path.exists())
        for data in (b"", b"partial"):
            path.write_bytes(data)
            with self.assertRaises((ValueError, sqlite3.Error)):
                record(path, "enroll", *self.key)
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaises(FileExistsError):
                declare(path, INPUTS[0], self.manifests)
