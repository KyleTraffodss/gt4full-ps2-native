"""Synthetic mocks only: no adb, phone, real files, or native result claims."""
import importlib.util
from pathlib import Path
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch as mock_patch

SPEC=importlib.util.spec_from_file_location("ps2_device_qa",Path(__file__).resolve().parents[1]/"scripts/device-qa.py")
qa=importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name]=qa
SPEC.loader.exec_module(qa)

AUTH=b"List of devices attached\nMOCK-123\tdevice\n"
PKG=qa.PACKAGE
REPORT=qa.REPORTS["fixture"][0]
META=["shell","run-as",PKG,"stat","-c","%i:%s:%Y:%y",REPORT]
READ=["exec-out","run-as",PKG,"head","-c",str(qa.MAX_REPORT+1),REPORT]


class SequenceRunner:
    def __init__(self,steps):
        self.steps=list(steps)
        self.calls=[]
    def __call__(self,args,timeout):
        assert self.steps, ("extra command",args)
        wanted,result=self.steps.pop(0)
        assert args==wanted,(wanted,args)
        assert 0<timeout<=120
        self.calls.append(args)
        return result


def device_runner(steps):
    return SequenceRunner([(["adb","devices"],qa.Result(0,AUTH))]+
        [(["adb","-s","MOCK-123",*a],r) for a,r in steps])


def meta(data,inode=7,epoch=10):
    return f"{inode}:{len(data)}:{epoch}:1970-01-01 00:00:10.012345678 +0000\n".encode()


class FakeClock:
    def __init__(self):
        self.value=0
    def monotonic(self):
        return self.value
    def sleep(self,x):
        self.value+=x


class PollDevice:
    def __init__(self,states,markers=(),thermal=(0,)):
        self.states=list(states)
        self.markers=set(markers)
        self.thermal=list(thermal)
        self.snapshot_count=0
    def snapshot(self,_):
        self.snapshot_count+=1
        state=self.states.pop(0) if len(self.states)>1 else self.states[0]
        if isinstance(state, Exception):
            raise state
        return state
    def project_markers(self,_):
        return self.markers
    def sample_pss(self):
        return 1000
    def sample_thermal(self):
        value=self.thermal.pop(0) if len(self.thermal)>1 else self.thermal[0]
        if isinstance(value,Exception):
            raise value
        return value
    def sample_frame_stats(self):
        return {"status":"UNAVAILABLE"}


class QATests(unittest.TestCase):
    def test_device_selection(self):
        self.assertEqual(qa.select_device(AUTH,"MOCK-123"),"MOCK-123")
        cases=[b"List of devices attached\n",b"List of devices attached\nX\tunauthorized\n",
               b"List of devices attached\nX\toffline\n",AUTH+b"Y\tdevice\n",
               AUTH+b"X\toffline\n",b"daemon missing\n",b"List of devices attached\nX;bad\tdevice\n"]
        for value in cases:
            with self.subTest(value=value),self.assertRaises(qa.QAError):
                qa.select_device(value)
        with self.assertRaises(qa.QAError):
            qa.select_device(AUTH,"WRONG")

    def test_no_live_without_explicit_allow(self):
        # No path/access before missing authorization gate, never device.
        self.assertEqual(qa.main(["--mode","fixture","--apk","ignored.apk","--sha256","a"*64]),2)

    def test_thermal_only_cli_no_mutation(self):
        with mock_patch.object(qa,"Device",side_effect=AssertionError("unexpected device access")):
            with redirect_stdout(StringIO()):
                self.assertEqual(qa.main(["--mode","thermal-preflight"]),2)
                self.assertEqual(qa.main(["--mode","thermal-preflight","--allow-device","--launch"]),2)
        for status,exit_code,outcome in ((0,0,"THERMAL_PREFLIGHT_CLEAR"),
                (1,0,"THERMAL_PREFLIGHT_CLEAR"),(2,2,"THERMAL_PREFLIGHT_BLOCKED"),
                (None,2,"THERMAL_PREFLIGHT_BLOCKED")):
            device=PollDevice([],thermal=(status,))
            with mock_patch.object(qa,"Device",return_value=device) as getter:
                with redirect_stdout(StringIO()) as stdout:
                    self.assertEqual(qa.main(["--mode","thermal-preflight","--allow-device",
                        "--adb","fake-adb","--expected-serial","MOCK-123"]),exit_code)
                    self.assertIn(outcome,stdout.getvalue())
                getter.assert_called_once_with("fake-adb","MOCK-123")
                self.assertEqual(device.snapshot_count,0)

    def test_permission_denied_not_missing(self):
        for code in (0,1):
            runner=device_runner([(META,qa.Result(code,b"run-as: package not debuggable: "+PKG.encode()))])
            d=qa.Device("adb",runner=runner)
            with self.assertRaises(qa.QAError) as cm:
                d.snapshot("fixture")
            self.assertNotIsInstance(cm.exception,qa.MissingReport)
            self.assertFalse(runner.steps)

    def test_real_missing_explicit_enoent(self):
        runner=device_runner([(META,qa.Result(1,b"",f"stat: '{REPORT}': No such file or directory".encode()))])
        with self.assertRaises(qa.MissingReport):
            qa.Device("adb",runner=runner).snapshot("fixture")

    def test_exit_zero_bounded_read_error_rejected(self):
        invalid=b"run-as: package not debuggable: org.dot.ps2kit"
        runner=device_runner([(META,qa.Result(0,meta(invalid))), (READ,qa.Result(0,invalid))])
        d=qa.Device("adb",runner=runner)
        with self.assertRaises(qa.QAError) as cm:
            d.snapshot("fixture")
        self.assertNotIsInstance(cm.exception,qa.UnstableReport)
        self.assertFalse(runner.steps)

    def test_read_valid_and_race(self):
        data=b'{"fixtures":[{"id":"SYNTHETIC"}]}'
        runner=device_runner([(META,qa.Result(0,meta(data))), (READ,qa.Result(0,data)),
                              (META,qa.Result(0,meta(data)))])
        snap=qa.Device("adb",runner=runner).snapshot("fixture")
        self.assertEqual(snap.sha256,qa.digest(data))
        self.assertEqual(snap.data,data)
        self.assertFalse(runner.steps)
        runner=device_runner([(META,qa.Result(0,meta(data))), (READ,qa.Result(0,data)),
                              (META,qa.Result(0,meta(data,inode=8)))])
        with self.assertRaises(qa.UnstableReport):
            qa.Device("adb",runner=runner).snapshot("fixture")

    def test_reject_bad_json_and_oversize(self):
        for data in (b"",b"{}",b'{"k":1,"k":2}',b'{"x":NaN}',b"[]",b"cat: error"):
            if data==b"{}":
                self.assertEqual(qa.unique_json(data),{})
            else:
                with self.assertRaises(qa.QAError):
                    qa.unique_json(data)
        with self.assertRaises(qa.QAError):
            qa.parse_stat(f"7:{qa.MAX_REPORT+1}:10:stamp".encode())
        oversize=b"x"*(qa.MAX_REPORT+1)
        with self.assertRaisesRegex(qa.QAError,"oversized JSON"):
            qa.unique_json(oversize)
        runner=device_runner([(META,qa.Result(0,meta(oversize)))])
        with self.assertRaisesRegex(qa.QAError,"Report exceeds bound"):
            qa.Device("adb",runner=runner).snapshot("fixture")
        self.assertFalse(runner.steps) # oversized stat must prevent read
        runner=device_runner([(META,qa.Result(0,meta(b"{}"))),(READ,qa.Result(0,oversize))])
        with self.assertRaisesRegex(qa.QAError,"Scoped read exceeds report bound"):
            qa.Device("adb",runner=runner).snapshot("fixture")
        self.assertFalse(runner.steps) # race must never validate
        runner=SequenceRunner([(["mock"],qa.Result(0,b"x"*(qa.MAX_OUTPUT+1)))])
        with self.assertRaisesRegex(qa.QAError,"output bound"):
            qa.ok(runner,["mock"],1,"synthetic output")

    def test_freshness_same_hash_different_inode_vs_stale(self):
        data=b'{"fixtures":[]}'
        old=qa.Snapshot(1,len(data),10,"stamp1",qa.digest(data),data)
        new=qa.Snapshot(2,len(data),10,"stamp2",qa.digest(data),data)
        fake=FakeClock()
        fresh,e=qa.wait_for_fresh(PollDevice([old,new]),"fixture",old,set(),4,
            monotonic=fake.monotonic,sleep=fake.sleep,announce=lambda _:None)
        self.assertEqual(fresh,new)
        self.assertEqual(fresh.sha256,old.sha256)
        self.assertFalse(e["start_marker_observed"])
        fake=FakeClock()
        with self.assertRaisesRegex(qa.QAError,"No fresh"):
            qa.wait_for_fresh(PollDevice([old]),"fixture",old,set(),3,
                monotonic=fake.monotonic,sleep=fake.sleep,announce=lambda _:None)

    def test_fresh_after_absent_marker_profile(self):
        data=b'{}'
        new=qa.Snapshot(1,len(data),10,"stamp",qa.digest(data),data)
        fake=FakeClock()
        msg=[]
        fresh,e=qa.wait_for_fresh(PollDevice([qa.MissingReport(),new],{("begin","synth-id",None)}),
             "profile",None,set(),5,monotonic=fake.monotonic,sleep=fake.sleep,announce=msg.append)
        self.assertTrue(e["start_marker_observed"])
        self.assertEqual(e["poll_transient_count"],1)
        self.assertEqual(e["app_samples"][0]["app_pss_kib"],1000)
        self.assertEqual(fresh,new)
        self.assertTrue(any("START_MARKER_OBSERVED" in s for s in msg))

    def test_thermal_parser_aggregate_status_only(self):
        for status in range(7):
            self.assertEqual(qa.parse_thermal(f"IsStatusOverride: false\r\n  Thermal Status: {status} \r\nOther sensor: 5"),status)
        for value in ("", "Sensor Thermal Status: 0", "Thermal Status: 0 extra",
                      "Thermal Status: 07", "Thermal Status: 0\nThermal Status: 4",
                      "Thermal Status: ?\nThermal Status: 1",
                      "IsStatusOverride: true\nThermal Status: 0",
                      "IsStatusOverride: false\nIsStatusOverride: false\nThermal Status: 0"):
            with self.subTest(value=value):
                self.assertIsNone(qa.parse_thermal(value))

    def test_thermal_unknown_or_elevated_aborts_mutation(self):
        command=["shell","dumpsys","-t","5","thermalservice"]
        for verb in ("install","launch"):
            for out in (qa.Result(0,b"Thermal Status: 2"),qa.Result(0,b"Thermal Status: 3"),
                        qa.Result(0,b"unknown"),qa.Result(1,b"",b"permission denied")):
                with self.subTest(verb=verb,out=out):
                    runner=SequenceRunner([(["adb","devices"],qa.Result(0,AUTH)),
                        (["adb","devices"],qa.Result(0,AUTH)),
                        (["adb","-s","MOCK-123",*command],out)])
                    device=qa.Device("adb",runner=runner)
                    with self.assertRaises(qa.ThermalGateError) as cm:
                        if verb=="install":
                            device.install(Path("never-read.apk"),"a"*64)
                        else:
                            device.launch()
                    self.assertEqual(cm.exception.phase,"before_"+verb)
                    self.assertFalse(cm.exception.report()["app_stop_verified"])
                    self.assertFalse(runner.steps)

    def test_thermal_status_check_blocks_fresh_report(self):
        data=b'{}'
        old=qa.Snapshot(1,len(data),10,"stamp",qa.digest(data),data)
        new=qa.Snapshot(2,len(data),10,"stamp2",qa.digest(data),data)
        for elevated in (2,3,None,qa.QAError("thermal status failed (exit 1, stderr or output bound)")):
            with self.subTest(thermal=elevated):
                fake=FakeClock()
                device=PollDevice([old,new],thermal=(0,0,elevated))
                msg=[]
                with self.assertRaises(qa.ThermalGateError) as cm:
                    qa.wait_for_fresh(device,"profile",old,set(),8,
                        monotonic=fake.monotonic,sleep=fake.sleep,announce=msg.append)
                self.assertEqual(cm.exception.phase,"during_wait")
                self.assertEqual(device.snapshot_count,1)
                self.assertTrue(any("THERMAL_STOP_REQUIRED" in v for v in msg))
        for allowed in (0,1):
            self.assertEqual(qa.require_safe_thermal(PollDevice([new],thermal=(allowed,)),"preflight"),allowed)
        blocked=PollDevice([new],thermal=(2,))
        with self.assertRaises(qa.ThermalGateError) as cm:
            qa.wait_for_fresh(blocked,"fixture",None,set(),4,
                monotonic=FakeClock().monotonic,sleep=lambda _:None,announce=lambda _:None)
        self.assertEqual(cm.exception.phase,"before_manual_start")
        self.assertEqual(blocked.snapshot_count,0)

    def test_apk_path_and_hash_fail_closed(self):
        path="/data/app/~~hash/org.dot.ps2kit-a==/base.apk"
        data=f"package:{path}\n".encode()
        self.assertEqual(qa.parse_pm_path(data),path)
        self.assertEqual(qa.parse_sha_sum(f"{'a'*64}  {path}\n".encode(),path),"a"*64)
        for bad in (b"package:/sdcard/a.apk\n",data+b"package:/data/app/split.apk\n",
                    b"package:/data/app/x;cat/base.apk\n"):
            with self.assertRaises(qa.QAError):
                qa.parse_pm_path(bad)
        with self.assertRaises(qa.QAError):
            qa.parse_sha_sum(b"x",path)
        with self.assertRaises(qa.QAError):
            qa.pinned("123")

    def test_badging_expected_package_debug_abi(self):
        good=b"package: name='org.dot.ps2kit' versionCode='5' versionName='0.5.0'\napplication-debuggable\nnative-code: 'arm64-v8a'\n"
        self.assertEqual(qa.parse_badging(good)["version_code"],5)
        for invalid in (good.replace(b"org.dot.ps2kit",b"other.app"),
                        good.replace(b"arm64-v8a",b"x86_64"),
                        good.replace(b"application-debuggable\n",b"")):
            with self.assertRaises(qa.QAError):
                qa.parse_badging(invalid)

    def test_metrics_arithmetic_and_frame_scope(self):
        out=qa.metrics_ms([10,20,30])
        self.assertEqual(out["median_interval_fps"],50)
        self.assertAlmostEqual(out["one_percent_low_fps"],1000/30)
        self.assertEqual((out["p95_ms"],out["p99_ms"]),(30,30))
        self.assertIsNone(qa.metrics_ms([])["median_interval_fps"])
        self.assertEqual(qa.metrics_ms([2,3,4,5],False)["median_ms"],3.5)
        self.assertEqual(qa.parse_pss_kib("TOTAL PSS: 1234  TOTAL RSS: 999"),1234)
        self.assertIsNone(qa.parse_pss_kib("TOTAL 1234 1234"))
        self.assertEqual(qa.parse_thermal("Thermal Status: 2"),2)
        s="---PROFILEDATA---\nFlags,IntendedVsync,FrameCompleted,\n0,1000000,11000000,\n1,1,2,\n0,3,2,\n---PROFILEDATA---"
        f=qa.parse_framestats(s)
        self.assertEqual(f["median_ms"],10)
        self.assertNotIn("median_interval_fps",f)
        self.assertEqual(f["count"],1)

    def test_profile_explicit_outcomes(self):
        series={"count":3,"sample_count":3,"approximate_quantiles":False,
                "median":20,"p95":30,"p99":30,"max":30,"mean":20}
        interval={**series,"median_fps":50,"one_percent_low_fps":1000/30}
        obj={"schema":"canvas-diagnostic-v1","status":"timer_completed",
            "target_ms":900000,"elapsed_ms":900010,"logical_width":1280,"logical_height":720,
            "callback_count":100,"draw_count":100,"input_events":0,
            "presentation_fps":None,"gpu_timing_ms":None,"touch_to_photon_ms":None,
            "retail_game_performance":None,"callback_arrival_interval_ms":interval,
            "draw_arrival_interval_ms":interval,"draw_work_elapsed_ms":series,
            "latest_input_to_draw_begin_ms":series}
        self.assertEqual(qa.valid_profile(obj)["status"],"timer_completed")
        for status in ("cancelled","interrupted"):
            self.assertEqual(qa.valid_profile({**obj,"status":status,"elapsed_ms":2000})["status"],status)
        for patch in ({"elapsed_ms":899999},{"status":"running"},{"gpu_timing_ms":1},
                      {"callback_count":0},{"callback_arrival_interval_ms":{**interval,"median_fps":100}}):
            with self.assertRaises(qa.QAError):
                qa.valid_profile({**obj,**patch})
        paced={**obj,"target_fps":30,"counter_scope":qa.PACED_COUNTER_SCOPE,
               "reason":"15 minute diagnostic timer elapsed"}
        self.assertEqual(qa.valid_profile(paced,30)["target_fps"],30)
        for patch in ({"target_fps":60},{"target_fps":30.0},{"target_fps":True},
                      {"target_fps":None},{"counter_scope":""},{"reason":""}):
            with self.subTest(patch=patch),self.assertRaises(qa.QAError):
                qa.valid_profile({**paced,**patch},30)
        with self.assertRaises(qa.QAError):
            qa.valid_profile(obj,30)
        for status in range(3,7):
            report={**paced,"elapsed_ms":122000,"status":"interrupted",
                "reason":f"Thermal guard: Android status {qa.THERMAL_NAMES[status]} ({status})"}
            validated=qa.valid_profile(report,30)
            self.assertEqual(validated["reason"],report["reason"])
            self.assertEqual(validated["thermal_interruption_status"],status)
            self.assertEqual(validated["status"],"interrupted")
            for patch in ({"status":"cancelled"},{"status":"timer_completed","elapsed_ms":900010},
                          {"reason":"Thermal guard: Android status LIGHT (3)"}):
                with self.assertRaises(qa.QAError):
                    qa.valid_profile({**report,**patch},30)


if __name__=="__main__":
    unittest.main()
