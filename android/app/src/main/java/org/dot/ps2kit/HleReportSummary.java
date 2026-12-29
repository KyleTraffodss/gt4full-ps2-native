package org.dot.ps2kit;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONException;
import org.json.JSONTokener;

/** Validate the exact authored synthetic HLE test contract, never a PS2 BIOS oracle. */
final class HleReportSummary {
    static final int MAX_BYTES=16*1024;
    // Fixed independent expectations for the synthetic service contract.
    private static final String[][] CASES={
        {"unmounted_clock","not_ready"},
        {"unknown_service","unsupported_service"},
        {"reject_traversal_mount","invalid_name"},
        {"failed_mount_atomic","not_ready"},
        {"valid_mount","ok"},
        {"reject_remount","already_mounted"},
        {"reject_traversal_open","invalid_name"},
        {"missing_blob","not_found"},
        {"open_copy","ok:6:1"},
        {"separate_handles","ok:1"},
        {"reject_overread","out_of_range:0:0:cccccccc"},
        {"copied_bytes","ok:3:3:19e000cc"},
        {"reject_seek_past_end","out_of_range"},
        {"short_eof_read","ok:6:3:ff42a7cc"},
        {"eof_unchanged","ok:6:0:ff42a7cc"},
        {"independent_cursor","ok:2:2:19e0cccc"},
        {"seek_blob","ok:4"},
        {"seek_read_bytes","ok:6:2:42a7cccc"},
        {"close_blob","ok"},
        {"stale_handle","invalid_handle:0:0:42a7cccc"},
        {"no_handle_alias","ok:1"},
        {"mount_empty","ok"},
        {"clock_initial","ok:0"},
        {"clock_inject","ok:50"},
        {"clock_no_regression","time_regression"},
        {"clock_unchanged","ok:50"},
        {"timer_create","ok:54:0:1"},
        {"timer_remaining","ok:4:0"},
        {"timer_cross_type_reject","invalid_handle"},
        {"clock_advance","ok:53"},
        {"timer_before_deadline","ok:1:0"},
        {"clock_deadline","ok:54"},
        {"timer_signaled","ok:0:1"},
        {"timer_cancel","ok"},
        {"timer_stale","invalid_handle"},
        {"initial_input","ok:0:0:0:0:0:0"},
        {"inject_snapshot","ok:1:1:54:33027:-32767:1789"},
        {"read_snapshot","ok:1:1:54:33027:-32767:1789"},
        {"reject_input_sequence","invalid_input"},
        {"reject_input_timestamp","invalid_input"},
        {"reject_input_button_mask","invalid_input"},
        {"reject_input_axis","invalid_input"},
        {"snapshot_unchanged","ok:1:1:54:33027:-32767:1789"},
        {"advance_input","ok:1:2:54:0:26:-12"},
        {"clock_near_overflow","ok:18446744073709551614"},
        {"reject_deadline_overflow","arithmetic_overflow"}
    };
    final int passed;
    final int failed;
    final String failures;

    private HleReportSummary(int passed,int failed,String failures){
        this.passed=passed;this.failed=failed;this.failures=failures;
    }

    static HleReportSummary parse(byte[] raw) throws IOException,JSONException{
        if(raw.length==0||raw.length>MAX_BYTES)throw new IOException("Invalid HLE report size");
        for(byte b:raw)if(b<32||b>126)throw new IOException("HLE report must contain printable ASCII");
        JSONTokener parser=new JSONTokener(new String(raw,StandardCharsets.US_ASCII));
        Object root=parser.nextValue();
        if(!(root instanceof JSONObject)||parser.nextClean()!=0)throw new JSONException("Expected one HLE JSON object");
        JSONObject report=(JSONObject)root;
        if(report.length()!=6||!"synthetic-hle-selftest-v1".equals(report.opt("schema"))||
                !"fixture-only-not-ps2-bios-or-syscall-compatibility".equals(report.opt("scope"))||
                !Integer.valueOf(CASES.length).equals(report.opt("checks")))
            throw new JSONException("Unexpected HLE report schema/scope/count");
        Object rows=report.opt("cases");
        if(!(rows instanceof JSONArray)||((JSONArray)rows).length()!=CASES.length)
            throw new JSONException("Incomplete HLE case list");
        JSONArray array=(JSONArray)rows;
        int passed=0,failed=0;
        StringBuilder failures=new StringBuilder();
        for(int i=0;i<CASES.length;i++){
            Object row=array.get(i);
            if(!(row instanceof JSONObject))throw new JSONException("Invalid HLE case row");
            JSONObject item=(JSONObject)row;
            Object observed=item.opt("observed");
            if(item.length()!=4||!CASES[i][0].equals(item.opt("id"))||
                    !CASES[i][1].equals(item.opt("expected"))||
                    !(observed instanceof String)||!((String)observed).matches("[-a-z0-9_:]{1,128}"))
                throw new JSONException("Unexpected HLE case: "+CASES[i][0]);
            boolean equal=CASES[i][1].equals(observed);
            if(!Boolean.valueOf(equal).equals(item.opt("passed")))
                throw new JSONException("HLE assertion result inconsistent: "+CASES[i][0]);
            if(equal)passed++;
            else{
                failed++;
                if(failed<=3){
                    if(failures.length()>0)failures.append(", ");
                    failures.append(CASES[i][0]);
                }
            }
        }
        if(!Integer.valueOf(passed).equals(report.opt("passed"))||
                !Integer.valueOf(failed).equals(report.opt("failed")))
            throw new JSONException("HLE totals inconsistent");
        return new HleReportSummary(passed,failed,failures.toString());
    }

    String text(){
        return (failed==0?"PASS":"FAIL")+" - "+passed+"/"+(passed+failed)+
                " authored HLE service checks | "+failed+" failures"+
                (failed==0?"":" ("+failures+(failed>3?", more":"")+")")+
                "\nSynthetic blobs, clock/timers and input snapshots only. Not PS2 BIOS/syscall or game compatibility.";
    }
}
