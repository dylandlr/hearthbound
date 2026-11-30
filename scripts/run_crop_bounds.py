"""CF-08. Exercise native admission with independently enrolled, adversarial geometry."""
import argparse
from dataclasses import replace
from pathlib import Path
import time

import crop_fixture_registry as registry
from event_scenarios import Config, Position
from run_cf07_native import CONFIG, WORLD, native, save, server, stopped
from run_crop_tick_witness import check, probe, run, vanilla

# Offsets from the ordinary eight-plot fixture. The packed case aliases spawn if
# an implementation narrows the raw X coordinate to BlockPos's 26-bit field.
OFFSETS = {
    "sham-unloaded": (3_200_008, 0, 3_200_008),
    "sham-guard-edge": (320_042, 0, 320_008),
    "sham-build-height": (0, 252, 0),   # max scope Y 319; only the guard reaches 320
    "sham-world-limit": (30_000_008, 0, 0),
    "sham-packed": (1 << 26, 0, 0),
}


def configs():
    base = Config.from_bytes(CONFIG.read_bytes())
    scope, = base.scopes
    result = {}
    for slot, (dx, dy, dz) in OFFSETS.items():
        def moved(p):
            return Position(p.x + dx, p.y + dy, p.z + dz)
        translated = replace(scope, minimum=moved(scope.minimum), maximum=moved(scope.maximum),
                             targets=tuple(map(moved, scope.targets)))
        result[slot] = Config([translated], base.rules)
    return result


def edge_setup(r, scenario):
    if scenario.trial_id != "sham-guard-edge":
        return
    # An anchor ticket leaves the plots on the full-chunk ring. Only the
    # one-block east guard crosses into the next, unloaded chunk.
    r.run("forceload add 320000 320008")
    r.run("forceload add 320042 320008")
    deadline = time.monotonic() + 30
    while "test passed" not in r.run("execute if loaded 320042 64 320008").lower():
        check(time.monotonic() < deadline, "edge plot setup did not load")
        time.sleep(.25)
    r.run("fill 320042 63 320008 320045 63 320009 minecraft:farmland[moisture=7]")
    r.run("fill 320042 64 320008 320045 64 320009 minecraft:wheat[age=7]")
    r.run("forceload remove 320042 320008")


def edge_plots(r, scenario):
    for p in scenario.choices[0].targets:
        for y, block in ((p.y, "wheat[age=7]"), (p.y-1, "farmland[moisture=7]")):
            r.require(f"execute if block {p.x} {y} {p.z} minecraft:{block}", "test passed")


def remote_files(out, stage):
    # The remote virgin footprint and guard lie in chunk (200000,200000).
    # Inspect only after the JVM stops so async chunk writes have drained.
    found = []
    for folder in ("region", "entities", "poi"):
        for basename in ("r.6250.6250.mca", "c.200000.200000.mcc"):
            path = WORLD / folder / basename
            if path.exists():
                found.append(str(path.relative_to(WORLD)))
    save(out / f"virgin-{stage}.json", dict(chunk=[200000, 200000], files=found))
    check(not found, f"virgin footprint has persisted data at {stage}: {found}")


def trial(out, password, scenario, key):
    slot = scenario.trial_id
    pristine = (out / "ready/cf07-journal").read_bytes()
    cut = {
        "sham-unloaded": (3200008, 3200008, "UNLOADED 200000 200000"),
        "sham-guard-edge": (320048, 320008, "UNLOADED 20003 20000"),
    }.get(slot)
    if slot == "sham-unloaded":
        remote_files(out, "before")
    expected = cut[2] if cut else "BOUNDS"
    with server(out, "bounds", "inspect", password) as (boot, r):
        native(r, "inspect", "READY")
        vanilla(r)
        if slot == "sham-guard-edge":
            # Wait for the restored anchor ticket before inspecting border plots.
            deadline = time.monotonic() + 30
            while "test passed" not in r.run("execute if loaded 320000 64 320008").lower():
                check(time.monotonic() < deadline, "restored anchor did not load")
                time.sleep(.25)
            edge_plots(r, scenario)
        if cut:
            r.require(f"execute unless loaded {cut[0]} 64 {cut[1]}", "test passed")
        forced = r.run("forceload query").strip()
        reject = r.run("execute in minecraft:the_nether run hb-cf07 preflight")
        check("CF07 REJECTED" in reject and "wrong native context" in reject, "foreign dimension accepted")
        registry.record(out/"owner.sqlite", "begin-attempt", *key)
        native(r, "preflight", expected)
        check(probe(r, "arm").startswith("RUNNING "), "arm refused")
        deadline = time.monotonic() + 100
        while True:
            state, captured, acked, tick = probe(r, "status").split()
            if state != "RUNNING":
                break
            check(time.monotonic() < deadline, "missing scheduled rejection")
            time.sleep(.5)
        check((state, captured, acked, tick) == ("PREFLIGHT_HELD","2","0","1200"), "unexpected tick result")
        check(probe(r, "rejection") == expected, "scheduled rejection differs from preflight")
        check(r.run("forceload query").strip() == forced, "forced tickets changed")
        if cut:
            r.require(f"execute unless loaded {cut[0]} 64 {cut[1]}", "test passed")
        if slot == "sham-guard-edge":
            edge_plots(r, scenario)
        vanilla(r)
        boot.end(r)
    if slot == "sham-unloaded":
        remote_files(out, "after")
    canonical = (out / "ready/cf07-context").read_bytes()
    stopped(out, "final", 4, scenario, key, canonical, attempted=1)
    check((out / "final/cf07-journal").read_bytes() == pristine, "held START changed journal")
    return dict(status="passed", disposition=state, observed_tick=int(tick), rejection=expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot", choices=OFFSETS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    run(args.slot, args.output.resolve(), list(OFFSETS), trial, configs=configs(), protocol="crop-bounds-v1",
        measurement=Path(__file__), setup=edge_setup)
