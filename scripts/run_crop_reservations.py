"""Witness native fixture ownership, scoped transition release and a pending START restart."""
import argparse
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import time

import crop_fixture_registry as registry
from crop_tick_evidence import TICKS, verify
from run_cf07_native import FILES, native, server
from run_crop_tick_witness import check, persist, probe, run, vanilla

MODES = {
    "sham-reservation": "sham",
    "sham-reservation-cut": "sham",
    "sham-reservation-end-cut": "sham",
    "reservation-no-event": "no_event",
}


def snapshot(out, stage):
    folder = out / "proof" / stage
    folder.mkdir(parents=True)
    hashes = {}
    for key, source in FILES.items():
        raw = source.read_bytes()
        persist(folder / key, raw)
        hashes[key] = sha256(raw).hexdigest()
    return hashes


def challenge(out, r, stage, key, expected, mode):
    context = key[-1]
    status = f"OWNER {context} {expected} 8"
    native(r, "reservation-status", status)
    before = snapshot(out, stage+"-before")
    native(r, "reservation-foreign", "CONFLICT")
    if mode == "sham":
        if stage == "start":
            native(r, "reservation-foreign-acquire", "CONFLICT")
        native(r, "reservation-foreign-release", "CONFLICT")
    native(r, "reservation-status", status)
    check(snapshot(out, stage+"-after") == before, "rejection changed durable state at "+stage)
    return before


def check_held_or_complete(path, scenario, world, timeline, pending_start, receipts):
    with scenario.open_scheduler(path, world) as scheduler:
        if pending_start:
            expected = timeline[1200]
            held = scheduler.pending
            check(held and held.recovery_required and not held.executable and held.transition == expected,
                  "pending START missing or replayable")
        else:
            check(scheduler.pending is None, "unexpected pending transition")
        check(len(scheduler.receipts) == len(receipts), "receipt count changed")
        for receipt, (tick, digest) in zip(scheduler.receipts, receipts, strict=True):
            check((receipt.transition_id, receipt.evidence_id, receipt.effect_tick, receipt.outcome)
                  == (timeline[tick].transition_id, digest, tick, "APPLIED"), "receipt identity changed")
        if scenario.mode == "no_event":
            check(scheduler.cursor == -1 and scheduler.next_index == 0, "no-event advanced scheduler")


def trial(out, password, scenario, key):
    slot, _, run_id, world, context = key
    start_cut = slot == "sham-reservation-cut"
    end_cut = slot == "sham-reservation-end-cut"
    interrupted = start_cut or end_cut
    timeline = {t.tick: replace(t, transition_id=f"{world}:{run_id}:{t.transition_id}")
                for t in scenario.schedule.timeline}
    check(len(timeline) == (2 if scenario.mode == "sham" else 0), "wrong arm timeline")
    receiver = out / "receiver"
    receiver.mkdir()
    registry.record(out / "owner.sqlite", "begin-attempt", *key)
    previous = "genesis"
    receipts = []
    with server(out, "observe", "inspect", password) as (boot, r):
        pid = int(native(r, "inspect", "READY")[1])
        vanilla(r)
        fixture = challenge(out, r, "ready", key, "FIXTURE", scenario.mode)
        check(probe(r, "arm").startswith("RUNNING "), "arm refused")
        deadline = time.monotonic() + 110
        for index in range(14):
            while True:
                state, count, *_ = probe(r, "status").split()
                check(state in ("RUNNING", "AWAITING_ACK") and time.monotonic() < deadline,
                      "missing native capture at index " + str(index) + ": " + state)
                if int(count) > index:
                    break
                time.sleep(.05)
            raw = probe(r, f"record {index}").encode()
            tick = TICKS[index // 2]
            transition = timeline.get(tick)
            previous = verify(raw, index, previous, slot, world, run_id, context,
                              transition.transition_id if transition else None)
            persist(receiver / f"{index:02}.json", raw)
            if index == 3:
                expected = "ACTIVE" if transition else "FIXTURE"
                active = challenge(out, r, "start", key, expected, scenario.mode)
                check((active["reservations"] != fixture["reservations"]) == bool(transition),
                      "START reservation file disagrees with arm")
                if start_cut:
                    break
            if index == 7 and transition:
                native(r, "reservation-status", f"OWNER {context} ACTIVE 8")
                end_pending = snapshot(out, "end-pending")
            ack = probe(r, "ack "+previous)
            if end_cut and index == 7:
                check(ack == "END_ACK_HELD" and probe(r, "status").startswith("HELD "),
                      "missing interruption after durable END ACK")
                receipts.append((tick, previous))
                break
            check(ack == f"ACK {index+1}", "ACK rejected")
            if index == 7 and transition:
                check(probe(r, "foreign-release") == "REFUSED_ACTIVE "+end_pending["reservations"],
                      "foreign release was not refused with authentic END receipt")
            if transition and index in (3, 7):
                receipts.append((tick, previous))
        if not interrupted:
            check(probe(r, "status").startswith("COMPLETE 14 14 "), "trial incomplete")
        terminal = "ACTIVE" if interrupted else ("ENDED" if timeline else "FIXTURE")
        last = challenge(out, r, "terminal", key, terminal, scenario.mode)
        if scenario.mode == "no_event":
            check(last == fixture, "no-event changed durable fixture or scheduler")
        if not interrupted:
            vanilla(r)
        boot.end(r, pid if interrupted else None)
    check_held_or_complete(out / "proof/terminal-after/journal", scenario, world, timeline, start_cut, receipts)
    with server(out, "cold", "inspect", password) as (boot, r):
        cold = challenge(out, r, "cold", key, terminal, scenario.mode)
        check(cold == last, "cold reopen changed owner, sidecar, marker or journal")
        if interrupted:
            check(probe(r, "arm").startswith("REFUSED"), "interrupted trial admitted again")
        vanilla(r)
        boot.end(r)
    final = snapshot(out, "final")
    check(final == last, "reopen or refusal changed durable state")
    check_held_or_complete(out / "proof/final/journal", scenario, world, timeline, start_cut, receipts)
    return dict(status="passed", world=world, mode=scenario.mode, terminal=terminal, cut=interrupted,
                interrupted_after="END_ACK" if end_cut else "START_CAPTURE" if start_cut else None,
                receipts=len(receipts), receiver_count=len(list(receiver.glob("*.json"))), hashes=final)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot", choices=MODES)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    run(args.slot, args.output.resolve(), list(MODES), trial, protocol="crop-reservation-v1",
        measurement=Path(__file__), modes=MODES)
