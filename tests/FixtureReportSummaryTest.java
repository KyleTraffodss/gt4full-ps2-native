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
        for(int i=43;i<FixtureReportSummary.MAX_FIXTURES;i++)s.add("extra_"+i,"ok");
        require(s.text().startsWith("Fixtures: 128"),"wrong maximum count");
        rejects(()->s.add("overflow","ok"));
        System.out.println("FixtureReportSummaryTest PASS (counts, duplicates, statuses, bounds, independent oracle distinction)");
    }
}
