package org.dot.ps2kit;

public final class FixtureReportSummaryTest {
    private static void require(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}
    private static void rejects(Runnable action){
        try{action.run();}catch(IllegalArgumentException|IllegalStateException expected){return;}
        throw new AssertionError("Expected invalid summary to be rejected");
    }
    public static void main(String[] args){
        FixtureReportSummary s=new FixtureReportSummary();
        rejects(s::text);
        for(int i=0;i<14;i++)s.add("ok_"+i,"ok");
        for(int i=0;i<22;i++)s.add("fault_"+i,"fault");
        for(int i=0;i<7;i++)s.add("reject_"+i,"rejected");
        require(s.text().startsWith("Fixtures: 43 | Reported OK: 14 | Runtime faults: 22 | Translation rejections: 7"),"wrong counts");
        require(s.text().contains("not independent oracle PASS"),"missing limitation");
        rejects(()->s.add("ok_1","fault"));
        rejects(()->s.add("unexpected","pass"));
        rejects(()->s.add("newline\nsecret","ok"));
        rejects(()->s.add(null,"ok"));
        rejects(()->s.add("valid",null));
        for(int i=43;i<139;i++)s.add("extra_"+i,"ok");
        require(s.text().startsWith("Fixtures: 139"),"W7 corpus count rejected");
        for(int i=139;i<FixtureReportSummary.MAX_FIXTURES;i++)s.add("extra_"+i,"ok");
        require(s.text().startsWith("Fixtures: 192"),"wrong maximum count");
        require(FixtureReportSummary.MAX_REPORT_BYTES==2097152,"unexpected 2 MiB CPU report cap");
        require(FixtureReportSummary.validReportSize(2097152),"2 MiB not accepted");
        require(!FixtureReportSummary.validReportSize(2097153),"2 MiB + 1 accepted");
        require(!FixtureReportSummary.validReportSize(0),"zero bytes accepted");
        require(!FixtureReportSummary.validReportSize(Long.MAX_VALUE),"overflow accepted");
        rejects(()->s.add("overflow","ok"));
        require(FixtureReportSummary.legacyAvailable(2)&&!FixtureReportSummary.legacyAvailable(3),"legacy");
        require(!FixtureReportSummary.validShardCount(0)&&!FixtureReportSummary.validShardCount(5),"count");
        require(FixtureReportSummary.validShardRows(1,3,4)&&FixtureReportSummary.validShardRows(96,0,4),"valid");
        require(!FixtureReportSummary.validShardRows(95,0,4)&&!FixtureReportSummary.validShardRows(97,3,4),"invalid");
        rejects(()->FixtureReportSummary.shardFileName(-1,2));
        rejects(()->FixtureReportSummary.shardFileName(2,2));
        FixtureReportSummary part=new FixtureReportSummary(96);
        for(int i=0;i<96;i++)part.add("row_"+i,"ok");
        rejects(()->part.add("extra","ok"));
        System.out.println("FixtureReportSummaryTest PASS (counts, duplicates, statuses, bounds, independent oracle distinction)");
    }
}
