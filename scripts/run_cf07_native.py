"""C00-03 / CF-07. One fresh disposable Forge world per predeclared interruption slot."""
import argparse
from contextlib import contextmanager
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import time

import crop_fixture_registry as registry
from event_scenarios import Config, Scenario
from run_colony_reliability_trial import READY, NbtReader, connection, world_evidence
from test_event_scheduler_crop_context import oracle

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "tests/fixtures/crop_context/eight-plots.config"
STAGES = ("incomplete", "sidecar", "journal", "ready")
SLOTS = {f"{edge}-{stage}": index + (edge == "after")
         for index, stage in enumerate(STAGES) for edge in ("before", "after")}
CLAIM_CUT = "reservation-claim-cut"
SLOTS[CLAIM_CUT] = 0
SEED = 23001
WORLD = ROOT / "run/cf07-world"
DATA = WORLD / "data"
INPUT = WORLD.parent / "cf07-input"
FILES = {"marker": DATA / "hearthbound_cf07_v1.dat", "sidecar": WORLD / "cf07-context",
         "journal": WORLD / "cf07-journal", "reservations": WORLD / "cf07-reservations"}


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


def native(rcon, verb, expected):
    reply = rcon.run("hb-cf07 " + verb)
    match = re.fullmatch(r"CF07 " + expected + r" pid=(\d+)", reply.strip())
    if not match:
        raise ValueError(f"unexpected CF07 reply: {reply!r}")
    return match


class Boot:
    def __init__(self, repo, log, mode, password):
        self.log = log
        self.password = password
        self.stream = log.open("x")
        self.process = subprocess.Popen(["gradle", "--no-daemon", "runServer"], cwd=repo,
                                        env=dict(os.environ, HEARTHBOUND_CF07_MODE=mode),
                                        stdout=self.stream, stderr=subprocess.STDOUT, start_new_session=True)
        self.ended = False

    def ready(self):
        deadline = time.monotonic() + 720
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("server exited before readiness")
            if READY.search(self.log.read_text(errors="replace")):
                return
            time.sleep(2)
        raise TimeoutError("Forge readiness timeout")

    def end(self, rcon, pid=None):
        if pid is None:
            try:
                rcon.run("stop")
            except (ConnectionError, OSError):
                pass
        else:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() != "java" or Path(f"/proc/{pid}/cwd").resolve() != WORLD.parent:
                    raise ValueError("server PID disagrees with executable or fixture working directory")
            fd = os.pidfd_open(pid)
            try:
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            finally:
                os.close(fd)
        code = self.process.wait(timeout=120)
        if (pid is None and code != 0) or (pid is not None and code == 0):
            raise ValueError(f"unexpected server termination {code}")
        self.ended = True


@contextmanager
def server(output, phase, mode, password):
    boot = Boot(ROOT, output / (phase + ".log"), mode, password)
    try:
        boot.ready()
        with connection(password) as rcon:
            yield boot, rcon
        if not boot.ended:
            raise RuntimeError("server termination evidence missing")
    finally:
        if boot.process.poll() is None:
            os.killpg(boot.process.pid, signal.SIGKILL)
            boot.process.wait(timeout=30)
        boot.stream.close()


def plots(rcon):
    for x in range(4):
        for z in range(2):
            for y, block in ((63, "farmland"), (64, "wheat[age=7]")):
                rcon.require(f"execute if block {x} {y} {z} minecraft:{block}", "test passed")


def stopped(output, name, stage, scenario, key, canonical, attempted=0):
    folder = output / name
    folder.mkdir()
    # Archive the observed prefix before evaluating expectations, including mismatches.
    for p in [WORLD / "level.dat", DATA / "hearthbound_world_identity_v1.dat", *FILES.values()]:
        if p.exists():
            shutil.copyfile(p, folder / p.name)
    metadata = world_evidence(WORLD, WORLD.name, scenario.seed)
    if metadata["world_uuid"] != key[3]:
        raise ValueError("foreign saved world")
    actual = {label for label, path in FILES.items() if path.exists()}
    expected = set(("marker", "sidecar", "journal")[:min(stage, 3)])
    has_claim = stage > 0 or key[0] == CLAIM_CUT
    if has_claim:
        expected.add("reservations")
    if actual != expected:
        raise ValueError(f"publication prefix differs: {actual} vs {expected}")
    if has_claim:
        payload = "\t".join(("FIXTURE", "v1", key[3], key[2], key[4], scenario.manifest_digest, scenario.mode)).encode("ascii")
        expected_claim = payload + b"\t" + sha(payload).encode("ascii") + b"\n"
        if FILES["reservations"].read_bytes() != expected_claim:
            raise ValueError("fixture claim differs from independently enrolled owner")
    if stage:
        marker = NbtReader(gzip.decompress(FILES["marker"].read_bytes())).root()["data"]
        want = dict(world=key[3], run=key[2], digest=key[4], state="READY" if stage == 4 else "INCOMPLETE")
        if marker != want:
            raise ValueError(f"persisted marker mismatch: {marker!r}")
    if stage >= 2 and FILES["sidecar"].read_bytes() != canonical:
        raise ValueError("persisted canonical sidecar mismatch")
    if stage >= 3:
        with scenario.open_scheduler(FILES["journal"], key[3]) as journal:
            if (journal.cursor, journal.next_index, journal.pending) != (-1, 0, None):
                raise ValueError("advanced journal")
    row = registry.inspect(output / "owner.sqlite", key[0])
    if tuple(row[k] for k in ("trial", "cohort", "run", "world", "context", "attempted")) != (*key, attempted):
        raise ValueError("owner enrollment changed")
    save(folder / "metadata.json", metadata)
    return {label: sha(FILES[label].read_bytes()) for label in sorted(actual)}


def prepare_world(scenario):
    if WORLD.exists() or INPUT.exists():
        raise ValueError("refusing to reuse a world or fixture input")
    WORLD.parent.mkdir(exist_ok=True)
    password = secrets.token_hex(24)
    props = (f"server-ip=127.0.0.1\nonline-mode=false\nlevel-name={WORLD.name}\nlevel-seed={scenario.seed}\n"
             "level-type=minecraft:flat\nenable-rcon=true\nrcon.port=25575\n")
    with (WORLD.parent / "server.properties").open("x") as f:
        f.write(props + "rcon.password=" + password + "\n")
    eula = WORLD.parent / "eula.txt"
    if not eula.exists():
        eula.write_text("eula=true\n")
    INPUT.mkdir()
    (INPUT / "manifest").write_bytes(scenario.manifest)
    return props, password


def prepare_plots(rcon):
    rcon.require("gamerule randomTickSpeed 0", "0")
    rcon.run("forceload add 0 0")
    deadline = time.monotonic() + 30
    while "test passed" not in rcon.run("execute if loaded 0 64 0").lower():
        if time.monotonic() > deadline:
            raise TimeoutError("fixture chunk did not load")
        time.sleep(0.5)
    rcon.run("fill 0 63 0 3 63 1 minecraft:farmland[moisture=7]")
    rcon.run("fill 0 64 0 3 64 1 minecraft:wheat[age=7]")
    plots(rcon)


def run(slot, out):
    stage = SLOTS[slot]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if commit != os.environ["HEARTHBOUND_EXPECTED_COMMIT"]:
        raise ValueError("checkout differs from declared revision")
    config = Config.from_bytes(CONFIG.read_bytes())
    scenarios = {name: Scenario(config, SEED, "no_event", name) for name in SLOTS}
    scenario = scenarios[slot]
    cohort = dict(schema="cf07-reservation-v2", orphan_claim_slot=CLAIM_CUT, source=commit, seed=SEED, mode="no_event", slots=SLOTS,
                  manifests={k: v.manifest_digest for k, v in scenarios.items()})
    save(out / "cohort.json", cohort)
    manifests = out / "manifests"
    manifests.mkdir()
    for name, s in scenarios.items():
        (manifests / name).write_bytes(s.manifest)
    cohort_hash = sha((out / "cohort.json").read_bytes())
    registry.declare(out / "owner.sqlite", cohort_hash, list(manifests.iterdir()))
    result = dict(slot=slot, stage=stage, source=commit, status="started", run_id=os.environ.get("GITHUB_RUN_ID"),
                  attempt=os.environ.get("GITHUB_RUN_ATTEMPT"), world=None, admission=None)
    save(out / "result.json", result)
    try:
        props, password = prepare_world(scenario)
        protocol = Path(__file__).read_bytes()
        resources = (cohort_hash, sha(CONFIG.read_bytes()), sha((commit + "\n" + props).encode()),
                     sha(b"CF07 publication only; no loot operation v1\n"), sha(protocol))
        with server(out, "setup", "setup", password) as (boot, rcon):
            identity = native(rcon, "identity", r"identity ([0-9a-f-]{36})")
            world, pid = identity[1], int(identity[2])
            result["world"] = world
            canonical, _ = oracle(scenario, world, resources)
            key = (slot, cohort_hash, scenario.journal_run_id, world, sha(canonical))
            registry.record(out / "owner.sqlite", "enroll", *key)
            (INPUT / "binding").write_text("\n".join((world, *resources, key[-1], "")))
            shutil.copyfile(INPUT / "binding", out / "binding")
            prepare_plots(rcon)
            if slot == CLAIM_CUT:
                native(rcon, "claim-only", "claim-only")
            elif stage:
                native(rcon, "incomplete", "incomplete")
            rcon.require("save-all flush", "saved")
            boot.end(rcon, pid if stage <= 1 else None)
        hashes = stopped(out, "after-setup", min(stage, 1), scenario, key, canonical)
        if stage >= 2:
            with server(out, "publication", "publish", password) as (boot, rcon):
                for verb in STAGES[1:stage]:
                    pid = int(native(rcon, verb, verb)[1])
                if stage == 4:
                    rcon.require("save-all flush", "saved")
                boot.end(rcon, pid)
            hashes = stopped(out, "after-kill", stage, scenario, key, canonical)
        expected = "READY" if stage == 4 else "HELD"
        if stage == 0 and slot != CLAIM_CUT:
            expected = "ABSENT"
        if slot == CLAIM_CUT:
            with server(out, "orphan-retry", "setup", password) as (boot, rcon):
                reply = rcon.run("hb-cf07 incomplete")
                if "CF07 REJECTED" not in reply:
                    raise ValueError(f"orphan claim was adopted: {reply!r}")
                boot.end(rcon)
            if stopped(out, "after-retry", stage, scenario, key, canonical) != hashes:
                raise ValueError("setup retry rewrote orphan claim")
        with server(out, "cold-reopen", "inspect", password) as (boot, rcon):
            native(rcon, "inspect", expected)
            plots(rcon)
            result["admission"] = expected
            boot.end(rcon)
        reread = stopped(out, "after-inspection", stage, scenario, key, canonical)
        if hashes != reread:
            raise ValueError("cold inspection changed publication file bytes")
        result.update(status="passed", prefix_sha256=reread, plots_before=8, plots_after=8)
    except Exception as exc:
        result.update(status="failed", error=repr(exc))
        raise
    finally:
        save(out / "result.json", result)
        print("CF07_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot", choices=SLOTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    run(args.slot, args.output.resolve())
