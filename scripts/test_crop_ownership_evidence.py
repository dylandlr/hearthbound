"""Adversarial offline journal tests. Fixture hashes are not native evidence."""
import unittest
from crop_ownership_evidence import parse_journal, sha, resource_digest, native_nodes
from crop_ownership_protocol import CASES, SLOTS, geometry

WORLD="00000000-0000-0000-0000-000000000001"
EPOCH="00000000-0000-0000-0000-000000000002"
CONTEXT="a"*64
PROOF="b"*64
GUARD="0,63,0;0,64,0;1,64,0"
HEAD=["HEADER","1",WORLD,"minecraft:overworld",CONTEXT,EPOCH,GUARD]


def owner(domain="WORKER",n=1):
    return [domain,f"00000000-0000-0000-0000-{100+n:012d}",
            "00000000-0000-0000-0000-000000000003",f"00000000-0000-0000-0000-{200+n:012d}"]


def journal(*rows):
    previous="0"*64;out=[]
    for i,row in enumerate([HEAD,*rows]):
        payload="\t".join([str(i),*map(str,row)])
        previous=sha((previous+"\n"+payload+"\n").encode())
        out.append(payload+"\t"+previous+"\n")
    return "".join(out).encode()


def worker(n=1,points="0,64,0"):
    return ["WORKER",*owner(n=n),points]


def event(n=2,mode="TREATMENT",due=1200,now=1200):
    return ["EVENT",*owner("EVENT",n),mode,str(due),str(now)]


class JournalTests(unittest.TestCase):
    def reject(self,*rows):
        with self.assertRaises(ValueError):
            parse_journal(journal(*rows))

    def test_real_state_lifecycle_semantics(self):
        result=parse_journal(journal(worker(),["ACTIVATE","1",PROOF],["BEGIN","1"],
                     ["WITNESS","1",PROOF],
                     ["PREPARE_RELEASE","1","WORK_SETTLED",PROOF,PROOF,PROOF,"true"],
                     ["RELEASE","1",PROOF]),WORLD,CONTEXT)
        self.assertEqual(result["claims"][0]["state"],"RELEASED")
        self.assertEqual(result["witnesses"],[dict(sequence=4,serial=1,sha256=PROOF)])
        self.assertEqual(result["records"],7)

    def test_prepared_excludes_event_and_retains_refusal(self):
        result=parse_journal(journal(worker(),event()))
        self.assertEqual(len(result["claims"]),1)
        self.assertEqual(result["claims"][0]["state"],"PREPARED")
        self.assertEqual(result["refusals"][0]["serial"],2)
        self.assertEqual(result["refusals"][0]["tick"],1200)

    def test_event_replay_after_refusal_rejected_even_valid_hash(self):
        self.reject(worker(),event(),["PREPARE_RELEASE","1","CANCELLED_UNSTARTED",PROOF,PROOF,PROOF,"true"],
                    ["RELEASE","1",PROOF],event())

    def test_worker_conflict_cannot_be_persisted_as_grant(self):
        self.reject(worker(),worker(2,"0,64,0;2,64,0"))

    def test_disjoint_worker_and_event_allowed(self):
        result=parse_journal(journal(worker(points="10,64,0"),event()))
        self.assertEqual(len(result["claims"]),2)
        self.assertEqual(result["claims"][1]["resources"],((0,63,0),(0,64,0),(1,64,0)))

    def test_release_pending_still_excludes(self):
        result=parse_journal(journal(worker(),["PREPARE_RELEASE","1","CANCELLED_UNSTARTED",PROOF,PROOF,PROOF,"true"],event()))
        self.assertEqual(len(result["refusals"]),1)

    def test_mode_and_onset_are_not_inferred(self):
        self.reject(event(mode="NO_EVENT"));self.reject(event(now=1199));self.reject(event(now=1201))

    def test_event_cannot_settle_as_worker(self):
        self.reject(event(),["ACTIVATE","1",PROOF],["BEGIN","1"],
                    ["PREPARE_RELEASE","1","WORK_SETTLED",PROOF,PROOF,PROOF,"true"])

    def test_uncleared_custody_and_unexecuted_effect_rejected(self):
        self.reject(worker(),["ACTIVATE","1",PROOF],["BEGIN","1"],
                    ["PREPARE_RELEASE","1","WORK_SETTLED",PROOF,PROOF,PROOF,"false"])
        self.reject(worker(),["PREPARE_RELEASE","1","WORK_SETTLED",PROOF,PROOF,PROOF,"true"])

    def test_cancel_after_execution_is_not_no_effect(self):
        self.reject(worker(),["ACTIVATE","1",PROOF],["BEGIN","1"],
                    ["PREPARE_RELEASE","1","CANCELLED_UNSTARTED",PROOF,PROOF,PROOF,"true"])

    def test_quarantine_cannot_release_or_write(self):
        self.reject(worker(),["QUARANTINE","1"],["WITNESS","1",PROOF])
        self.reject(worker(),["QUARANTINE","1"],
                    ["PREPARE_RELEASE","1","CANCELLED_UNSTARTED",PROOF,PROOF,PROOF,"true"])

    def test_witness_requires_executing_claim(self):
        self.reject(worker(),["WITNESS","1",PROOF])
        self.reject(["WITNESS","1",PROOF])

    def test_released_owner_cannot_release_successor(self):
        self.reject(worker(),["PREPARE_RELEASE","1","CANCELLED_UNSTARTED",PROOF,PROOF,PROOF,"true"],
                    ["RELEASE","1",PROOF],worker(2),["RELEASE","1",PROOF])

    def test_corrupt_partial_crlf_and_rehashed_gap(self):
        payload=journal(worker())
        variants=[payload[:-1],payload.replace(b"WORKER",b"worker",1),payload.replace(b"\n",b"\r\n"),
                  payload+b"CORRUPT\n",payload.replace(b"1\tWORKER",b"2\tWORKER")]
        for raw in variants:
            with self.subTest(raw=raw[-15:]),self.assertRaises(ValueError):
                parse_journal(raw)

    def test_duplicate_header_unknown_commands_wrong_arity(self):
        self.reject(HEAD);self.reject(["CLEAR_ALL"]);self.reject(["BEGIN","1","extra"])

    def test_uuid_digest_and_cells_strict(self):
        for points in ("0,64,0;0,64,0","1,64,0;0,64,0","+0,64,0","0,064,0","33554432,64,0","0,-2049,0"):
            with self.subTest(points=points):
                self.reject(worker(points=points))
        self.reject(worker(),["ACTIVATE","1","B"*64])
        bad=worker();bad[2]="NOT-A-UUID";self.reject(bad)

    def test_independent_expected_binding(self):
        with self.assertRaises(ValueError):parse_journal(journal(),expected_world=EPOCH)
        with self.assertRaises(ValueError):parse_journal(journal(),expected_context=PROOF)

    def test_fixed_canonical_resource_digest(self):
        self.assertEqual(resource_digest(((0,64,0),(1,64,0),(2,64,0))),
                         "012c93792fac8401b113daaa9f0d2ea831800df450c81bf00af514473eafad81")

    def test_history_capacity_includes_denials(self):
        rows=[worker(),*(event(n=n) for n in range(2,129))]
        result=parse_journal(journal(*rows))
        self.assertEqual(len(result["refusals"]),127)
        self.reject(*rows,event(n=129))

    def test_full_matrix_retains_all_nineteen_cases_and_variants(self):
        self.assertEqual(len(SLOTS),24)
        self.assertEqual({c.case_id for c in CASES.values()},{f"OW-N{i:02}" for i in range(1,20)})
        self.assertEqual({s for s in SLOTS if s.startswith("ow-n12-")},{"ow-n12-cut-1","ow-n12-cut-3"})
        self.assertEqual(len([s for s in SLOTS if s.startswith("ow-n18-")]),4)

    def test_guard_and_alias_geometry(self):
        g=geometry("ow-n01-treatment")
        self.assertEqual(len(g["event_guard"]),48)
        alias=geometry("ow-n08-guard-alias")
        self.assertIn(alias["nodes"]["depot"],alias["event_guard"])
        self.assertTrue(all(c not in alias["event_guard"] for c in alias["worker_crops"]))
        distant=geometry("ow-n07-disjoint")
        self.assertTrue(all(c not in distant["event_guard"] for c in distant["worker_crops"]))


class NativeNodeCodecTests(unittest.TestCase):
    def row(self,block="minecraft:air",**fields):
        return dict(x=2048,y=64,z=0,loaded=True,block=block,**fields)

    def test_nullable_nonmaterial_fields_may_be_omitted_by_gson(self):
        missing={"nodes":[self.row()]}
        explicit={"nodes":[self.row(age=None,moisture=None,items=None)]}
        self.assertEqual(native_nodes(missing),native_nodes(explicit))

    def test_crop_and_support_properties_remain_required(self):
        for block,key in (("minecraft:wheat","age"),("minecraft:farmland","moisture")):
            for value in (None,True,-1,8,"7"):
                with self.subTest(block=block,value=value),self.assertRaises(ValueError):
                    native_nodes({"nodes":[self.row(block,**{key:value})]})
            with self.subTest(block=block),self.assertRaises(ValueError):
                native_nodes({"nodes":[self.row(block)]})
            self.assertEqual(native_nodes({"nodes":[self.row(block,**{key:7})]})[(2048,64,0)][key],7)

    def test_container_custody_remains_required(self):
        for block in ("minecraft:chest","minecraft:furnace"):
            with self.subTest(block=block),self.assertRaises(ValueError):
                native_nodes({"nodes":[self.row(block)]})
            self.assertEqual(native_nodes({"nodes":[self.row(block,items={})]})[(2048,64,0)]["items"],{})
        for inventory in ({"minecraft:wheat":True},{"minecraft:wheat":0},{"minecraft:wheat":-1}):
            with self.subTest(inventory=inventory),self.assertRaises(ValueError):
                native_nodes({"nodes":[self.row("minecraft:chest",items=inventory)]})

    def test_duplicate_unloaded_or_inapplicable_fields_rejected(self):
        row=self.row()
        bad=[{"nodes":[row,row]}, {"nodes":[dict(row,loaded=False)]},
             {"nodes":[dict(row,age=0)]},{"nodes":[dict(row,items={})]},
             {"nodes":[dict(row,x=True)]}]
        for snapshot in bad:
            with self.subTest(snapshot=snapshot),self.assertRaises(ValueError):native_nodes(snapshot)


if __name__=="__main__":
    unittest.main()

