"""Replay altered copies of a verified native READY snapshot against the Java admission check."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("checkout", type=Path)
ap.add_argument("ready_zip", type=Path)
ap.add_argument("verified_replay", type=Path)
ap.add_argument("output", type=Path)
args = ap.parse_args()
root = args.checkout.resolve()
sys.path.insert(0, str(root / "scripts"))
from run_colony_reliability_trial import NbtReader
audit = json.loads(args.verified_replay.read_text())
ready, = [r for r in audit["slots"] if r["slot"] == "after-ready" and r["status"] == "verified"]
digest = lambda b: hashlib.sha256(b).hexdigest()
if digest(args.ready_zip.read_bytes()) != ready["artifact_sha256"]:
    raise ValueError("READY archive differs from the verified replay")
if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != audit["source"]:
    raise ValueError("implementation checkout differs")
with tempfile.TemporaryDirectory() as tmpdir, zipfile.ZipFile(args.ready_zip) as z:
    tmp = Path(tmpdir)
    classes = tmp / "classes"
    files = [p for src in ("main", "test") for p in sorted((root / "src" / src / "java/dev/hearthbound/experiment").glob("*.java"))]
    subprocess.run(["javac", "--release", "17", "-d", str(classes), *map(str, files)], check=True)
    read = lambda p: z.read("cf07-evidence/" + p)
    binding = read("binding").decode("ascii").splitlines()
    manifest = tmp / "manifest"
    manifest.write_bytes(read("manifests/after-ready"))
    snapshot = lambda p: read("after-inspection/" + p)
    marker = NbtReader(gzip.decompress(snapshot("hearthbound_cf07_v1.dat"))).root()["data"]
    uuid = NbtReader(gzip.decompress(snapshot("hearthbound_world_identity_v1.dat"))).root()["data"]["worldUuid"]
    side_bytes, journal_bytes = snapshot("cf07-context"), snapshot("cf07-journal")
    side, journal = tmp / "context", tmp / "journal"
    results = []
    cases = ("original", "missing-sidecar", "changed-sidecar", "missing-journal", "truncated-journal",
             "incomplete-marker", "foreign-marker-world", "changed-enrollment", "foreign-level")
    for case in cases:
        side.unlink(missing_ok=True)
        journal.unlink(missing_ok=True)
        if case != "missing-sidecar":
            side.write_bytes(side_bytes + (b"X" if case == "changed-sidecar" else b""))
        if case != "missing-journal":
            journal.write_bytes(journal_bytes[:-3] if case == "truncated-journal" else journal_bytes)
        call = [*binding[:6], "0"*64 if case == "changed-enrollment" else binding[6], uuid,
                "minecraft:the_nether" if case == "foreign-level" else "minecraft:overworld",
                "incomplete" if case == "incomplete-marker" else "ready",
                "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb" if case == "foreign-marker-world" else marker["world"],
                marker["run"], marker["digest"], str(side), str(journal)]
        def observed():
            return [digest(path.read_bytes()) if path.exists() else None for path in (side, journal)]
        before = observed()
        proc = subprocess.run(["java", "-cp", str(classes), "dev.hearthbound.experiment.CropFixtureCli",
                              "verify", str(manifest), *call], capture_output=True, text=True)
        valid = ((proc.returncode == 0) == (case == "original") and observed() == before)
        results.append(dict(case=case, exit=proc.returncode, bytes_preserved=observed() == before, passed=valid,
                            diagnostic=proc.stderr.splitlines()[0] if proc.stderr else None))
    args.output.write_text(json.dumps(dict(source=audit["source"], original_zip_sha256=ready["artifact_sha256"],
                                           additional_worlds=0, cases=results), indent=2) + "\n")
    if not all(row["passed"] for row in results):
        raise SystemExit("negative replay mismatch")
    print("1 original and 8 changed evidence copies verified")
