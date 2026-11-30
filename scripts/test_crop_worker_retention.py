"""Failure-path preservation tests; mocks are not native-world evidence."""
import json
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import run_crop_worker_probe as runner


class FakeRcon:
    def __init__(self,failures=(),frame_count=3,state="HELD"):
        self.commands=[]
        self.failures=set(failures)
        self.frame_count=frame_count
        self.state=state

    def run(self,command):
        self.commands.append(command)
        if command in self.failures:
            raise OSError("synthetic transport failure: "+command)
        if command=="hearthbound-village stop":
            return "VILLAGE_OK Stopped; unfinished ownership retained\n"
        if command=="save-all flush":
            return "Saved the game\n"
        if command=="stop":
            return "Stopping the server\n"
        value=dict(status="OK",state=self.state,reason="original capture fault",frameCount=self.frame_count)
        if command.startswith("hb-crop-worker frames "):
            offset=int(command.rsplit(" ",1)[1])
            value.update(offset=offset,next=offset+1,total=self.frame_count,frames=[dict(sequence=offset)])
        elif command=="hb-crop-worker snapshot":
            value["snapshot"]={"tick":1497}
        return "CFW "+json.dumps(value)+"\n"

    def require(self,command,expected):
        response=self.run(command)
        if expected.lower() not in response.lower():
            raise ValueError("synthetic unexpected response")
        return response


class FakeBoot:
    def __init__(self):
        self.ended=False

    def end(self,rcon):
        rcon.run("stop")
        self.ended=True


class WorkerRetentionTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.base=Path(self.directory.name)
        self.out=self.base/"evidence"
        self.out.mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def live_failure(self,rcon=None):
        rcon=rcon or FakeRcon()
        boot=FakeBoot()
        original=ValueError("genuine unloaded and expired interval did not occur")
        errors=[]
        with self.assertRaises(ValueError) as caught:
            with runner.retain_live_on_failure(self.out,rcon,boot,errors):
                raise original
        self.assertIs(caught.exception,original)
        report=json.loads((self.out/"failure-retention-errors.json").read_text())
        self.assertEqual(report["status"],"failed")
        self.assertFalse(report["acceptance"])
        self.assertEqual(report["original_error"],repr(original))
        return rcon,boot,report

    def test_held_capture_retains_all_frames_and_remains_failed(self):
        rcon,boot,report=self.live_failure()
        self.assertTrue(boot.ended)
        self.assertEqual(rcon.commands[:4],["hearthbound-village stop","hb-crop-worker snapshot",
                                           "hb-crop-worker stop","hb-crop-worker status"])
        self.assertEqual(rcon.commands[-2:],["save-all flush","stop"])
        self.assertEqual(len(list((self.out/"failure/frames").glob("*.json"))),3)
        for offset in range(3):
            page=json.loads((self.out/"failure/frames"/f"{offset:03}.json").read_text())
            self.assertEqual(page["state"],"HELD")
            self.assertEqual(page["frames"],[{"sequence":offset}])
        self.assertEqual(report["errors"],[])
        self.assertFalse((self.out/"stopped").exists())
        self.assertFalse((self.out/"frames").exists())

    def test_identity_snapshot_is_retained_before_release_makes_actor_unavailable(self):
        rcon=FakeRcon()
        original_run=rcon.run
        released=False
        def unload_after_release(command):
            nonlocal released
            if command=="hb-crop-worker snapshot" and released:
                rcon.commands.append(command)
                return 'CFW {"status":"REFUSED","reason":"worker identity or server context changed"}\n'
            response=original_run(command)
            if command=="hb-crop-worker stop":
                released=True
            return response
        rcon.run=unload_after_release
        rcon,boot,report=self.live_failure(rcon)
        self.assertTrue(released)
        self.assertTrue(boot.ended)
        self.assertEqual(report["errors"],[])
        self.assertEqual(json.loads((self.out/"failure/snapshot.json").read_text())["snapshot"],{"tick":1497})
        self.assertEqual(len(list((self.out/"failure/frames").glob("*.json"))),3)
        self.assertIn('"status":"REFUSED"',rcon.run("hb-crop-worker snapshot"))

    def test_stop_and_frame_failure_do_not_prevent_remaining_evidence_or_shutdown(self):
        rcon=FakeRcon(failures=("hearthbound-village stop","hb-crop-worker stop","hb-crop-worker frames 1"))
        rcon,boot,report=self.live_failure(rcon)
        self.assertTrue(boot.ended)
        self.assertTrue((self.out/"failure/frames/000.json").is_file())
        self.assertFalse((self.out/"failure/frames/001.json").exists())
        self.assertTrue((self.out/"failure/frames/002.json").is_file())
        self.assertEqual({e["operation"] for e in report["errors"]},
                         {"village-stop","probe-stop","frame-1"})

    def test_unbound_partial_setup_still_saves_and_stops(self):
        rcon=FakeRcon()
        original_run=rcon.run
        def unbound(command):
            if command.startswith("hb-crop-worker"):
                rcon.commands.append(command)
                return 'CFW {"status":"REFUSED","reason":"foreign or absent worker trial"}\n'
            return original_run(command)
        rcon.run=unbound
        rcon,boot,report=self.live_failure(rcon)
        self.assertTrue(boot.ended)
        self.assertIn("frame-count",{e["operation"] for e in report["errors"]})
        self.assertFalse(any(c.startswith("hb-crop-worker frames") for c in rcon.commands))
        self.assertIn("save-all flush",rcon.commands)
        self.assertTrue((self.out/"failure/status.response.txt").is_file())

    def test_raw_evidence_write_failure_does_not_abort_cleanup(self):
        original_persist=runner.persist
        def broken_status(path,payload):
            if path.name=="status.response.txt":
                raise OSError("synthetic evidence disk failure")
            return original_persist(path,payload)
        with patch.object(runner,"persist",side_effect=broken_status):
            _,boot,report=self.live_failure()
        self.assertTrue(boot.ended)
        self.assertIn("status-raw-write",{e["operation"] for e in report["errors"]})
        self.assertTrue((self.out/"failure/frames/002.json").is_file())

    def test_malformed_cfw_containers_do_not_skip_remaining_pages_or_shutdown(self):
        rcon=FakeRcon()
        original_run=rcon.run
        malformed={"hb-crop-worker stop":"[]", "hb-crop-worker snapshot":"42",
                   "hb-crop-worker frames 1":"null"}
        def malformed_response(command):
            if command in malformed:
                rcon.commands.append(command)
                return "CFW "+malformed[command]+"\n"
            return original_run(command)
        rcon.run=malformed_response
        rcon,boot,report=self.live_failure(rcon)
        self.assertTrue(boot.ended)
        self.assertEqual(rcon.commands[-2:],["save-all flush","stop"])
        self.assertTrue((self.out/"failure/frames/000.json").is_file())
        self.assertTrue((self.out/"failure/frames/002.json").is_file())
        self.assertEqual((self.out/"failure/frames/001.response.txt").read_text(),"CFW null\n")
        self.assertFalse((self.out/"failure/frames/001.json").exists())
        self.assertEqual({e["operation"] for e in report["errors"]},
                         {"probe-stop-response-shape","snapshot-response-shape","001-response-shape"})

    def test_invalid_frame_bound_is_not_used_for_unbounded_capture(self):
        rcon,boot,report=self.live_failure(FakeRcon(frame_count=1000000))
        self.assertTrue(boot.ended)
        self.assertFalse(any(c.startswith("hb-crop-worker frames") for c in rcon.commands))
        self.assertIn("frame-count",{e["operation"] for e in report["errors"]})

    def test_partial_saved_prefix_and_existing_debug_report_are_retained(self):
        world=self.base/"run/cf07-world"
        (world/"data").mkdir(parents=True)
        (world/"level.dat").write_bytes(b"partial saved level")
        (world/"data/chunks.dat").write_bytes(b"retained forced-chunk data")
        (world.parent/"debug").mkdir()
        (world.parent/"debug/chunks.csv").write_bytes(b"native ticket diagnostic\n")
        original=RuntimeError("failed during setup")
        errors=[]
        with patch.object(runner,"WORLD",world):
            with self.assertRaises(RuntimeError) as caught:
                with runner.retain_disk_on_failure(self.out,errors):
                    raise original
        self.assertIs(caught.exception,original)
        prefix=self.out/"failure/saved-prefix"
        self.assertEqual((prefix/"level.dat").read_bytes(),b"partial saved level")
        self.assertEqual((prefix/"chunks.dat").read_bytes(),b"retained forced-chunk data")
        self.assertEqual((prefix/"debug/chunks.csv").read_bytes(),b"native ticket diagnostic\n")
        manifest=json.loads((prefix/"manifest.json").read_text())
        self.assertFalse(manifest["acceptance"])
        self.assertIn("cf07-world/data/hearthbound_world_identity_v1.dat",manifest["missing"])
        self.assertEqual({r["path"] for r in manifest["copied"]},{"level.dat","chunks.dat","debug/chunks.csv"})
        report=json.loads((self.out/"failure-retention-errors.json").read_text())
        self.assertEqual({e["operation"] for e in report["errors"]},{"saved-chunk-128-0","saved-chunk-144-0"})

    def test_cleanup_and_error_report_failures_preserve_original_exception(self):
        original=ValueError("native failure must survive")
        errors=[]
        with patch.object(runner,"retain_live_failure",side_effect=OSError("cleanup failed")), \
             patch.object(runner,"save",side_effect=OSError("error report failed")), \
             patch("sys.stderr.write",side_effect=OSError("stderr failed")):
            with self.assertRaises(ValueError) as caught:
                with runner.retain_live_on_failure(self.out,FakeRcon(),FakeBoot(),errors):
                    raise original
        self.assertIs(caught.exception,original)
        self.assertEqual(errors[0]["operation"],"live-retention")

    def test_result_write_failure_does_not_replace_original_trial_failure(self):
        original=ValueError("native unload failed")
        real_save=runner.save
        def fail_result_update(path,value):
            if path.name=="result.json" and path.exists():
                raise OSError("failed result update")
            return real_save(path,value)
        with patch.object(runner.subprocess,"check_output",return_value="source\n"), \
             patch.object(runner.subprocess,"call",return_value=0), \
             patch.dict(runner.os.environ,{"HEARTHBOUND_CROP_WORKER_PROBE":"1"},clear=True), \
             patch.object(runner,"trial",side_effect=original), \
             patch.object(runner,"save",side_effect=fail_result_update):
            with self.assertRaises(ValueError) as caught:
                runner.run("worker-loaded-treatment",self.out,"source")
        self.assertIs(caught.exception,original)
        report=json.loads((self.out/"failure-retention-errors.json").read_text())
        self.assertEqual(report["original_error"],repr(original))
        self.assertEqual(report["status"],"failed")
        self.assertIn("failure-result-write",{e["operation"] for e in report["errors"]})
        self.assertNotEqual(json.loads((self.out/"result.json").read_text())["status"],"passed")

    def test_successful_path_does_not_invoke_failure_retention(self):
        with patch.object(runner,"retain_live_failure") as live,patch.object(runner,"retain_saved_failure") as disk:
            with runner.retain_disk_on_failure(self.out,[]):
                with runner.retain_live_on_failure(self.out,FakeRcon(),FakeBoot(),[]):
                    pass
        live.assert_not_called()
        disk.assert_not_called()
        self.assertEqual(list(self.out.iterdir()),[])

    def test_server_teardown_cannot_replace_observed_trial_failure(self):
        original=ValueError("native unload failed")
        cleanup=OSError("synthetic server context teardown failure")
        errors=[]
        @contextmanager
        def broken_server(*args):
            try:
                yield FakeBoot(),FakeRcon()
            finally:
                raise cleanup
        with patch.object(runner,"server",side_effect=broken_server) as standard, \
             patch.object(runner,"retain_saved_failure") as disk:
            with self.assertRaises(ValueError) as caught:
                with runner.retain_disk_on_failure(self.out,errors):
                    with runner.failure_preserving_server(self.out,"password",errors) as (boot,rcon):
                        with runner.retain_live_on_failure(self.out,rcon,boot,errors):
                            raise original
        self.assertIs(caught.exception,original)
        self.assertIs(caught.exception.__cause__,cleanup)
        self.assertTrue(boot.ended)
        standard.assert_called_once_with(self.out,"worker","inspect","password")
        disk.assert_called_once_with(self.out,original,errors)
        report=json.loads((self.out/"failure-retention-errors.json").read_text())
        self.assertEqual(report["original_error"],repr(original))
        self.assertEqual(report["errors"],[{"operation":"server-context-cleanup","error":repr(cleanup)}])

    def test_standard_server_success_and_sole_cleanup_failure_keep_their_outcomes(self):
        boot,rcon=FakeBoot(),FakeRcon()
        errors=[]
        @contextmanager
        def ordinary_server(*args):
            yield boot,rcon
        with patch.object(runner,"server",side_effect=ordinary_server) as standard:
            with runner.failure_preserving_server(self.out,"password",errors) as running:
                self.assertEqual(running,(boot,rcon))
        standard.assert_called_once_with(self.out,"worker","inspect","password")
        self.assertEqual(errors,[])
        cleanup=OSError("standalone teardown failure")
        @contextmanager
        def broken_server(*args):
            yield boot,rcon
            raise cleanup
        with patch.object(runner,"server",side_effect=broken_server):
            with self.assertRaises(OSError) as caught:
                with runner.failure_preserving_server(self.out,"password",errors):
                    pass
        self.assertIs(caught.exception,cleanup)
        self.assertEqual(errors,[])


if __name__=="__main__":
    unittest.main()
