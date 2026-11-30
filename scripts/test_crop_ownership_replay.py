"""Independent decoder/cross-source checks; these synthetic bytes prove no native case."""
from copy import deepcopy
import gzip
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from crop_ownership_evidence import (SavedNbt, block, durable_mutations, model_agrees,
                                     native_owner_context, nbt_uuid, parse_scheduler, readonly_suffix, saved_checkpoint, sha)
from crop_ownership_protocol import EVENT_CROPS
from test_crop_ownership_evidence import CONTEXT, EPOCH, PROOF, WORLD, journal, parse_journal, worker, event

RUN = "00000000-0000-0000-0000-000000000005"
FRESH = "00000000-0000-0000-0000-000000000006"


def schedule(mode="treatment", *rows):
    bits = "0000000000000000" if mode == "sham" else "3fe0000000000000"
    text = "hearthbound:event-schedule:v2\n" + ("" if mode == "no_event" else
        f"ownership-crop\tcrop_failure\t1200\t40\t{bits}\n")
    previous = "0" * 64
    output = []
    for index, row in enumerate([["BIND", WORLD, RUN, sha(text.encode())], *rows]):
        payload = "\t".join([str(index), previous, *row])
        previous = sha(payload.encode())
        output.append(payload + "\t" + previous + "\n")
    return "".join(output).encode()


def model_fixture(released=False, refusal=False, restored=False):
    rows = [worker()]
    if refusal:
        rows.append(event())
    rows += [["ACTIVATE", "1", PROOF], ["BEGIN", "1"]]
    if released:
        rows += [["PREPARE_RELEASE", "1", "WORK_SETTLED", PROOF, PROOF, PROOF, "true"],
                 ["RELEASE", "1", PROOF]]
    parsed = parse_journal(journal(*rows))
    points = lambda cells: [dict(x=x, y=y, z=z) for x, y, z in cells]
    binding = dict(world=WORLD, dimension="minecraft:overworld", contextDigest=CONTEXT,
                   fullGuard=points(parsed["binding"]["guard"]))
    result = dict(schema=1, binding=binding, epoch=FRESH if restored else EPOCH,
                  nextSerial=parsed["next_serial"], claims=[], refusals=[])
    for claim in parsed["claims"]:
        token = dict(binding=deepcopy(binding), epoch=EPOCH, owner=claim["owner"],
                     serial=claim["serial"], resourcesDigest=claim["resources_digest"])
        settlement = claim["settlement"]
        result["claims"].append(dict(token=token, resources=points(claim["resources"]),
            state="QUARANTINED" if restored and not released else claim["state"],
            acquisitionEvidence=claim["acquisition"], durableReleaseEvidence=claim["release"],
            settlement=None if settlement is None else dict(token=deepcopy(token),
                kind=settlement["kind"], physicalEvidence=settlement["physical"],
                custodyEvidence=settlement["custody"], durableSettlementEvidence=settlement["durable"],
                custodyClear=True)))
    for denied in parsed["refusals"]:
        result["refusals"].append(dict(binding=deepcopy(binding), epoch=EPOCH,
            owner=denied["owner"], dueTick=denied["tick"], serial=denied["serial"]))
    return result, parsed


class SchedulerReplayTests(unittest.TestCase):
    def read(self, raw, mode="treatment"):
        return parse_scheduler(raw, WORLD, RUN, 1200, mode)

    def test_noevent_has_bound_header_but_no_intent_or_receipt(self):
        result = self.read(schedule("no_event"), "no_event")
        self.assertEqual(result["receipts"], [])
        self.assertIsNone(result["pending"])
        with self.assertRaises(ValueError):
            self.read(schedule("no_event", ["PREPARE", "0", "1200"]), "no_event")

    def test_live_pending_start_is_retained(self):
        result = self.read(schedule("treatment", ["PREPARE", "0", "1200"]))
        self.assertEqual(result["pending"], 0)
        self.assertEqual(result["receipts"], [])

    def test_start_and_end_have_distinct_physical_receipts(self):
        rows = [["PREPARE", "0", "1200"], ["ACK", "0", "APPLIED", "1200", PROOF],
                ["PREPARE", "1", "1240"], ["ACK", "1", "APPLIED", "1240", CONTEXT]]
        result = self.read(schedule("treatment", *rows))
        self.assertEqual([r["index"] for r in result["receipts"]], [0, 1])
        self.assertEqual([r["evidence"] for r in result["receipts"]], [PROOF, CONTEXT])
        self.assertIsNone(result["pending"])

    def test_failed_start_then_genuine_end_requires_explicit_fault_case(self):
        rows = [["PREPARE", "0", "1200"], ["ACK", "0", "FAILED", "-", PROOF],
                ["PREPARE", "1", "1240"], ["ACK", "1", "APPLIED", "1240", CONTEXT]]
        payload = schedule("treatment", *rows)
        with self.assertRaises(ValueError): self.read(payload)
        result = parse_scheduler(payload, WORLD, RUN, 1200, "treatment", failed_start=True)
        self.assertEqual([r["index"] for r in result["receipts"]], [0, 1])
        self.assertIsNone(result["pending"])
        rows[1] = ["ACK", "0", "FAILED", "1200", PROOF]
        with self.assertRaises(ValueError):
            parse_scheduler(schedule("treatment", *rows), WORLD, RUN, 1200, "treatment", failed_start=True)

    def test_rehashed_out_of_order_and_wrong_time_are_rejected(self):
        bad = [["ACK", "0", "APPLIED", "1200", PROOF], ["PREPARE", "1", "1240"],
               ["PREPARE", "0", "1199"], ["PREPARE", "0", "1201"]]
        for row in bad:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.read(schedule("treatment", row))
        for row in [["ACK", "1", "APPLIED", "1200", PROOF],
                    ["ACK", "0", "APPLIED", "1240", PROOF],
                    ["ACK", "0", "APPLIED", "1200", "not-a-hash"]]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.read(schedule("treatment", ["PREPARE", "0", "1200"], row))

    def test_same_bytes_cannot_change_mode_world_or_run(self):
        payload = schedule("treatment")
        with self.assertRaises(ValueError): self.read(payload, "sham")
        with self.assertRaises(ValueError): parse_scheduler(payload, EPOCH, RUN, 1200, "treatment")
        with self.assertRaises(ValueError): parse_scheduler(payload, WORLD, FRESH, 1200, "treatment")

    def test_partial_crlf_and_checksum_corruption_are_rejected(self):
        payload = schedule("sham", ["PREPARE", "0", "1200"])
        for invalid in [payload[:-1], payload.replace(b"\n", b"\r\n"), payload.replace(b"PREPARE", b"PREPARX")]:
            with self.subTest(invalid=invalid[-20:]), self.assertRaises(ValueError):
                self.read(invalid, "sham")


def named(kind, name, payload):
    raw = name.encode()
    return bytes([kind]) + struct.pack(">H", len(raw)) + raw + payload


class SavedNativeDecoderTests(unittest.TestCase):
    def test_nbt_preserves_signed_uuid_bytes_and_unsigned_palette_longs(self):
        ints = [0x12345678, -1, -2147483648, 0]
        fields = named(11, "UUID", struct.pack(">i4i", 4, *ints))
        fields += named(7, "records", struct.pack(">i", 9) + b'[{"x":1}]')
        fields += named(12, "packed", struct.pack(">iQ", 1, (1 << 64) - 1))
        payload = b"\x0a\x00\x00" + fields + b"\x00"
        value = SavedNbt(payload).root()
        self.assertEqual(value["UUID"], ints)
        self.assertEqual(nbt_uuid(value["UUID"]), "12345678-ffff-ffff-8000-000000000000")
        self.assertEqual(value["records"], b'[{"x":1}]')
        self.assertEqual(value["packed"], ((1 << 64) - 1,))

    def test_array_truncation_negative_count_duplicate_key_and_trailing_bytes_reject(self):
        root = b"\x0a\x00\x00"
        invalid = [root + named(11, "UUID", struct.pack(">i", 4) + b"\0" * 12) + b"\0",
                   root + named(7, "records", struct.pack(">i", -1)) + b"\0",
                   root + named(3, "x", struct.pack(">i", 1)) * 2 + b"\0", root + b"\0\0"]
        for payload in invalid:
            with self.subTest(payload=payload), self.assertRaises(ValueError): SavedNbt(payload).root()

    def test_palette_uses_non_straddling_five_bit_storage_at_negative_coordinates(self):
        palette = [dict(Name="minecraft:air") for _ in range(17)]
        palette[16] = dict(Name="minecraft:wheat", Properties=dict(age="7"))
        width, per_long = 5, 12
        packed = [0] * ((4096 + per_long - 1) // per_long)
        # Last cell of one packed long and first cell of the next; no bit straddling.
        packed[0] = 16 << (11 * width)
        packed[1] = 16
        section = dict(palette=palette, data=tuple(packed))
        self.assertEqual(block(section, -5, 64, -16), "minecraft:wheat[age=7]")
        self.assertEqual(block(section, -4, 64, -16), "minecraft:wheat[age=7]")
        self.assertEqual(block(section, -3, 64, -16), "minecraft:air")
        with self.assertRaises(ValueError): block(dict(palette=palette, data=packed[:-1]), -5, 64, -16)


class NativeModelCrossCheckTests(unittest.TestCase):
    def test_full_current_and_restored_models_match_independent_history(self):
        for released in (False, True):
            for restored in (False, True):
                model, parsed = model_fixture(released=released, refusal=True, restored=restored)
                model_agrees(model, parsed, restored=restored)

    def reject_change(self, change, **fixture):
        model, parsed = model_fixture(**fixture)
        change(model)
        with self.assertRaises(ValueError): model_agrees(model, parsed, restored=fixture.get("restored", False))

    def test_model_epoch_cannot_be_stale_or_foreign(self):
        self.reject_change(lambda m: m.update(epoch=FRESH))
        self.reject_change(lambda m: m.update(epoch=EPOCH), restored=True)

    def test_each_token_binds_original_world_context_and_epoch(self):
        for name, value in (("world", FRESH), ("dimension", "minecraft:the_nether"), ("contextDigest", PROOF)):
            with self.subTest(name=name):
                self.reject_change(lambda m: m["claims"][0]["token"]["binding"].update({name:value}))
        self.reject_change(lambda m: m["claims"][0]["token"].update(epoch=FRESH))

    def test_settlement_token_cannot_name_another_owner(self):
        self.reject_change(lambda m: m["claims"][0]["settlement"]["token"]["owner"].update(principal=FRESH), released=True)

    def test_refusal_binding_and_epoch_are_not_inferred_from_top_level(self):
        self.reject_change(lambda m: m["refusals"][0]["binding"].update(contextDigest=PROOF), refusal=True)
        self.reject_change(lambda m: m["refusals"][0].update(epoch=FRESH), refusal=True)

    def test_restored_live_claim_must_remain_quarantined(self):
        self.reject_change(lambda m: m["claims"][0].update(state="EXECUTING"), restored=True)

    def test_native_evidence_hashes_and_physical_scope_must_match(self):
        self.reject_change(lambda m: m["claims"][0].update(acquisitionEvidence=CONTEXT))
        self.reject_change(lambda m: m["claims"][0]["resources"].append(dict(x=9, y=64, z=9)))
        self.reject_change(lambda m: m["claims"][0]["token"].update(resourcesDigest=CONTEXT))


class PhysicalIntentCrossCheckTests(unittest.TestCase):
    def fixture(self):
        parsed = dict(claims=[dict(serial=1, owner=dict(domain="EVENT"))], witnesses=[])
        frames, proofs = [], {}
        for index, evidence in enumerate((PROOF, CONTEXT)):
            parsed["witnesses"].append(dict(serial=1, sequence=4 + index, sha256=evidence))
            rows = [dict(x=x, y=y, z=z, state="Block{minecraft:air}" if i < index
                         else "Block{minecraft:wheat}[age=7]") for i, (x, y, z) in enumerate(EVENT_CROPS)]
            proofs[evidence] = dict(stage="BEFORE_EVENT_WRITE", tick=1200, physical=rows)
            frames.append(dict(phase="EVENT_WRITE", snapshot=dict(tick=1200, bridge=dict(journal_records=5 + index))))
        return frames, dict(records=[]), parsed, proofs

    def test_each_observed_removal_has_distinct_prior_durable_witness(self):
        self.assertEqual(durable_mutations(*self.fixture()), 2)

    def test_missing_before_witness_is_not_inferred_from_correct_after_state(self):
        frames, terminal, parsed, proofs = self.fixture()
        parsed["witnesses"].pop()
        with self.assertRaises(ValueError): durable_mutations(frames, terminal, parsed, proofs)

    def test_late_witness_and_wrong_physical_prefix_are_rejected(self):
        frames, terminal, parsed, proofs = self.fixture()
        parsed["witnesses"][0]["sequence"] = frames[0]["snapshot"]["bridge"]["journal_records"]
        with self.assertRaises(ValueError): durable_mutations(frames, terminal, parsed, proofs)
        frames, terminal, parsed, proofs = self.fixture()
        proofs[CONTEXT]["physical"][0]["state"] = "Block{minecraft:wheat}[age=7]"
        with self.assertRaises(ValueError): durable_mutations(frames, terminal, parsed, proofs)


class SavedCheckpointCrossCheckTests(unittest.TestCase):
    def fixture(self):
        raw = journal(worker())
        parsed = parse_journal(raw)
        schedule_value = dict(digest=PROOF)
        snapshot = dict(scheduler=dict(run=RUN), bridge=dict(mode="TREATMENT", checkpoint=2))
        marker = dict(schema=1, world=WORLD, dimension="minecraft:overworld", context=CONTEXT,
                      epoch=EPOCH, schedulerRun=RUN, scheduleDigest=PROOF, mode="TREATMENT",
                      revision=2, tip=parsed["tail"])
        return raw, parsed, schedule_value, snapshot, marker

    def read(self, marker, raw, parsed, schedule_value, snapshot):
        fields = b""
        for key, value in marker.items():
            if isinstance(value, int):
                fields += named(4 if key == "revision" else 3, key, struct.pack(">q" if key == "revision" else ">i", value))
            else:
                encoded = value.encode()
                fields += named(8, key, struct.pack(">H", len(encoded)) + encoded)
        payload = b"\x0a\x00\x00" + named(10, "data", fields + b"\x00") + b"\x00"
        with TemporaryDirectory(prefix="ownership-checkpoint-test-") as temp:
            path = Path(temp)
            (path / "data").mkdir()
            (path / "crop-ownership-v1").mkdir()
            (path / "data/hearthbound_crop_ownership_v1.dat").write_bytes(gzip.compress(payload))
            (path / "crop-ownership-v1/crop-ownership-v1.log").write_bytes(raw)
            return saved_checkpoint(path, parsed, schedule_value, snapshot)

    def test_actual_compressed_checkpoint_must_bind_durable_prefix(self):
        raw, parsed, schedule_value, snapshot, marker = self.fixture()
        self.assertEqual(self.read(marker, raw, parsed, schedule_value, snapshot), marker)
        # A checkpoint before the last journal command is legitimate; cold reopen still fences.
        marker["tip"] = raw.splitlines()[0].decode().split("\t")[-1]
        self.assertEqual(self.read(marker, raw, parsed, schedule_value, snapshot), marker)

    def test_corrupt_marker_identity_epoch_revision_or_tip_is_not_accepted(self):
        for key, value in (("schema", 9), ("world", FRESH), ("dimension", "minecraft:the_nether"),
                           ("context", PROOF), ("epoch", FRESH), ("schedulerRun", FRESH),
                           ("scheduleDigest", CONTEXT), ("mode", "SHAM"), ("revision", 1), ("tip", "f" * 64)):
            with self.subTest(key=key):
                raw, parsed, schedule_value, snapshot, marker = self.fixture()
                marker[key] = value
                with self.assertRaises(ValueError): self.read(marker, raw, parsed, schedule_value, snapshot)


class ReadOnlyCrashPrefixTests(unittest.TestCase):
    def test_unsaved_readonly_suffix_contains_explicit_action_metadata(self):
        readonly_suffix([dict(type="VILLAGE_STARTED"), dict(type="LOCAL_OBSERVATION"),
                         dict(type="WORK_STARTED", offer=dict(kind="OBSERVE")),
                         dict(type="WORK_SETTLED", outcome=dict(kind="OBSERVE")),
                         dict(type="WORK_DECISION", selected="wait", offers=[
                             dict(id="harvest", kind="HARVEST_REPLANT"), dict(id="wait", kind="WAIT")])])

    def test_nested_or_selected_material_action_cannot_hide_in_readonly_suffix(self):
        for row in [dict(type="WORK_STARTED", offer=dict(kind="HARVEST_REPLANT")),
                    dict(type="WORK_SETTLED", outcome=dict(kind="HARVEST_REPLANT")),
                    dict(type="WORK_DECISION", selected="farm", offers=[dict(id="farm", kind="HARVEST_REPLANT")]),
                    dict(type="ITEM_PICKED_UP"), dict(type="UNKNOWN_MUTATION"),
                    dict(type="WORK_STARTED"), dict(type="WORK_SETTLED")]:
            with self.subTest(row=row), self.assertRaises(ValueError): readonly_suffix([row])


class NativeOwnerSourceBindingTests(unittest.TestCase):
    def fixture(self, worker_claim=False):
        # Fixed values independently read from actual local N01 world c348695f, source227b9b4d.
        world = "c348695f-d02e-49ef-9801-ef0186d1df2e"
        context = "44b6da043d82c4b657e48515bf35954e4701ec916eae39c9744399f7a9c6cc65"
        schedule_value = dict(digest="91c175989419a061a3b1cd1e4a559a9d1c4e709e6078f4c575e35d4b8b699932")
        snapshot = dict(scheduler=dict(run="e477a828-7e7b-337c-a65b-4de6e95c5be4"), records=[], actors=[], session=RUN)
        owner = dict(domain="EVENT", principal=world, run="e424fafe-08f5-33b5-a28c-64741c8cf425",
                     operation="748f9ecf-558e-305e-b2cf-6cac04c20007")
        claim = dict(owner=owner)
        if worker_claim:
            claim = dict(owner=dict(domain="WORKER", principal=FRESH, run=RUN, operation=EPOCH),
                         resources=[(2048,64,0), (2048,63,0), (2053,64,-4)])
            snapshot["actors"] = [dict(uuid=FRESH)]
            snapshot["records"] = [dict(type="WORK_STARTED", job=EPOCH, citizen=FRESH, session=RUN,
                                        offer=dict(kind="HARVEST_REPLANT", citizen=FRESH, auxiliary=(2048 << 38) | 64))]
        parsed = dict(binding=dict(world=world), claims=[claim], refusals=[])
        return parsed, schedule_value, snapshot, "ow-n01-treatment", context

    def test_actual_event_owner_vectors_bind_claims_and_refusals(self):
        args = self.fixture(); native_owner_context(*args)
        args[0]["refusals"] = args[0]["claims"]; args[0]["claims"] = []
        native_owner_context(*args)
        for key in ("principal", "run", "operation"):
            with self.subTest(key=key):
                args = self.fixture(); args[0]["claims"][0]["owner"][key] = FRESH
                with self.assertRaises(ValueError): native_owner_context(*args)

    def test_worker_must_join_current_actor_session_operation_and_full_footprint(self):
        native_owner_context(*self.fixture(worker_claim=True))
        for mutation in [lambda a: a[2].update(session=FRESH),
                         lambda a: a[2].update(actors=[]),
                         lambda a: a[2].update(records=[]),
                         lambda a: a[0]["claims"][0]["resources"].pop(),
                         lambda a: a[2]["records"].append(deepcopy(a[2]["records"][0]))]:
            args = self.fixture(worker_claim=True); mutation(args)
            with self.assertRaises(ValueError): native_owner_context(*args)


if __name__ == "__main__":
    unittest.main()
