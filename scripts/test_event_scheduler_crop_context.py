"""Independent crop context bytes and first-dispatch admission against real scheduler journals."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import os
import subprocess
import unittest

from event_scenarios import Config, Position, Scenario, Scope

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/crop_context"
INPUTS = tuple(hashlib.sha256(("fixture-test:" + tag).encode()).hexdigest()
               for tag in ("cohort", "fixture", "environment", "loot", "measurement"))
WORLD = "11111111-2222-4333-8444-555555555555"
FOREIGN = "22222222-3333-4444-8555-666666666666"


def fixture():
    return Config.from_bytes((FIXTURES / "eight-plots.config").read_bytes())


def oracle(scenario, world, inputs):
    c, = scenario.choices
    fields = ["hearthbound:crop-subset:v1", c.pair_id, c.scope.digest, c.target_digest]
    def rank(p):
        data = "\n".join([*fields, p.wire(), ""]).encode("ascii")
        return hashlib.sha256(data).digest(), p
    count = len(c.targets) * c.intended_ppm // 1000000
    chosen = sorted(sorted(c.targets, key=rank)[:count])
    rows = ["hearthbound:crop-fixture-context:v1", "ADAPTER\tcrop-destruction-v1",
            "RANK\tcrop-subset-v1-floor-ppm", "CLOCK\tlevel-end-game-time-v1", "GUARD\t1",
            f"WORLD\t{world}", f"DIMENSION\t{c.scope.dimension}", f"MANIFEST\t{scenario.manifest_digest}",
            f"RUN\t{scenario.journal_run_id}"]
    rows.extend(f"{tag}\t{value}" for tag, value in zip(
        ("COHORT", "FIXTURE", "ENVIRONMENT", "LOOT", "MEASUREMENT"), inputs, strict=True))
    rows.extend([f"INTENDED\t{count}", *["BLOCK\t" + p.wire() for p in chosen]])
    return ("\n".join(rows) + "\n").encode("ascii"), chosen


@unittest.skipUnless(os.environ.get("HEARTHBOUND_EVENT_JAVA_CLASSPATH"), "use the scheduler contract runner")
class CropFixtureContracts(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "manifest"
        self.sidecar = self.root / "sidecar"
        self.journal = self.root / "journal"

    def invoke(self, command, *args, success=True):
        result = subprocess.run(["java", "-cp", os.environ["HEARTHBOUND_EVENT_JAVA_CLASSPATH"],
                                 "dev.hearthbound.experiment.CropFixtureCli", command, str(self.manifest),
                                 *map(str, args)], capture_output=True, timeout=10)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr.decode())
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertRegex(result.stderr.decode(), "IllegalArgumentException|IOException|"
                             "NoSuchFileException|IllegalStateException")
        return result.stdout

    def test_six_slot_fixed_parity(self):
        pairs, worlds, hashes = {}, set(), set()
        for line in (FIXTURES / "expected.tsv").read_text().splitlines():
            seed, mode, world, digest, plots = line.split("\t")
            with self.subTest(seed=seed, mode=mode):
                s = Scenario(fixture(), int(seed), mode, f"slot-{seed}-{mode}")
                self.manifest.write_bytes(s.manifest)
                expected, chosen = oracle(s, world, INPUTS)
                self.assertEqual(plots, ";".join(f"{p.x},{p.y},{p.z}" for p in chosen))
                self.assertEqual(digest, hashlib.sha256(expected).hexdigest())
                self.assertEqual(self.invoke("encode", world, *INPUTS), expected)
                self.assertNotIn((seed, mode), pairs)
                pairs[seed, mode] = chosen
                worlds.add(world)
                hashes.add(digest)
                self.assertEqual(len(s.schedule.events), 0 if mode == "no_event" else 1)
        self.assertEqual(set(pairs), {(seed, mode) for seed in ("23001", "23002")
                                      for mode in ("treatment", "sham", "no_event")})
        self.assertEqual((len(worlds), len(hashes)), (6, 6))
        for seed in ("23001", "23002"):
            self.assertEqual(len(pairs[seed, "treatment"]), 4)
            self.assertEqual(pairs[seed, "treatment"], pairs[seed, "sham"])
            self.assertEqual(pairs[seed, "treatment"], pairs[seed, "no_event"])

    def test_floor_and_native_admission_boundaries(self):
        base = fixture()
        for n, ppm in ((1, 0), (1, 1000000), (8, 0), (8, 1000000), (8, 124999), (8, 125000), (8, 125001),
                       (8, 499999), (8, 500000), (8, 999999), (32, 1000000)):
            with self.subTest(n=n, ppm=ppm):
                scope = Scope("plot", "minecraft:overworld", Position(0, 63, 0), Position(7, 65, 3),
                              [Position(i // 4, 64, i % 4) for i in range(n)])
                rule = replace(base.rules[0], targets_per_event=n, severity_min_ppm=ppm, severity_max_ppm=ppm)
                s = Scenario(Config([scope], [rule]), 0, "treatment", "bounds")
                self.manifest.write_bytes(s.manifest)
                self.assertEqual(self.invoke("encode", WORLD, *INPUTS), oracle(s, WORLD, INPUTS)[0])

    def test_invalid_scope_admission(self):
        cfg = fixture()
        scope, = cfg.scopes
        rule, = cfg.rules
        for sc, ru in (
                (scope, replace(rule, kind="mill_failure")), (scope, replace(rule, count=2)),
                (replace(scope, maximum=Position(14, 67, 3)), rule),
                (replace(scope, maximum=Position(7, 71, 3)), rule),
                (replace(scope, minimum=Position(-2, 64, -2)), rule),
                (Scope("plot",scope.dimension, Position(0,63,0),Position(8,65,3),
                       [Position(i//4,64,i%4) for i in range(33)]), replace(rule,targets_per_event=33)),
                (Scope("plot",scope.dimension,Position(2147483646,63,0),Position(2147483647,65,1),
                       [Position(2147483646,64,0)]),replace(rule,targets_per_event=1))):
            self.manifest.write_bytes(Scenario(Config([sc],[ru]), 1, "no_event", "invalid").manifest)
            self.invoke("encode", WORLD, *INPUTS, success=False)

    def setup_slot(self, mode):
        s = Scenario(fixture(), 23001, mode, "audit")
        self.manifest.write_bytes(s.manifest)
        sidecar, _ = oracle(s, WORLD, INPUTS)
        self.sidecar.write_bytes(sidecar)
        digest = hashlib.sha256(sidecar).hexdigest()
        with s.create_scheduler(self.journal, WORLD):
            pass
        return s, [WORLD, *INPUTS, digest, WORLD, "minecraft:overworld", "ready", WORLD,
                   s.journal_run_id, digest, self.sidecar, self.journal]

    def test_empty_control_foreign_partial_and_drift(self):
        s, args = self.setup_slot("no_event")
        original = self.journal.read_bytes()
        self.invoke("verify", *args)
        for idx, value in [(0,FOREIGN), *[(i,"a"*64) for i in range(1,7)],
                           (7,FOREIGN), (8,"minecraft:the_nether"), (9,"absent"), (9,"incomplete"),
                           (10,FOREIGN),(11,"b"*64),(12,"c"*64)]:
            with self.subTest(field=idx):
                changed = args.copy()
                changed[idx] = value
                self.invoke("verify", *changed, success=False)
        for invalid in ("", "A" * 64, "0" * 63, "0" * 63 + "\n"):
            self.invoke("encode", WORLD, invalid, *INPUTS[1:], success=False)
        # Even mutually agreeing replacement inputs, marker and sidecar cannot replace enrollment.
        altered = list(INPUTS)
        altered[-1] = "d"*64
        alternative, _ = oracle(s, WORLD, altered)
        changed = args.copy()
        changed[5], changed[12] = altered[-1], hashlib.sha256(alternative).hexdigest()
        self.sidecar.write_bytes(alternative)
        self.invoke("verify", *changed, success=False)
        self.sidecar.write_bytes(oracle(s, WORLD, INPUTS)[0] + b"\r\n")
        self.invoke("verify", *args, success=False)
        self.sidecar.unlink()
        self.invoke("verify", *args, success=False)
        self.assertEqual(original, self.journal.read_bytes())

    def test_foreign_missing_corrupt_and_advanced_journals(self):
        s, args = self.setup_slot("treatment")
        self.invoke("verify", *args)
        with s.open_scheduler(self.journal, WORLD) as scheduler:
            scheduler.poll(1199)
        before = self.journal.read_bytes()
        self.invoke("verify", *args, success=False)
        self.assertEqual(before, self.journal.read_bytes())
        with s.open_scheduler(self.journal, WORLD) as scheduler:
            scheduler.poll(1200)
        for content in (self.journal.read_bytes(), b"truncated journal"):
            self.journal.write_bytes(content)
            self.invoke("verify", *args, success=False)
            self.assertEqual(content, self.journal.read_bytes())
        self.journal.unlink()
        self.invoke("verify", *args, success=False)
        self.assertFalse(self.journal.exists())
        for other, world in ((s, FOREIGN), (Scenario(fixture(), 23001, "sham", "audit"), WORLD)):
            with other.create_scheduler(self.journal, world):
                pass
            before = self.journal.read_bytes()
            self.invoke("verify", *args, success=False)
            self.assertEqual(before, self.journal.read_bytes())
            self.journal.unlink()
