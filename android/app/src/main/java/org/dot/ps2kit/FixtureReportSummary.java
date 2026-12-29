package org.dot.ps2kit;

import java.util.HashSet;
import java.util.Set;

/** Bounded native-reported counts; intentionally independent of correctness oracle. */
final class FixtureReportSummary {
    static final int MAX_FIXTURES=192;
    static final int MAX_REPORT_BYTES=2*1024*1024;
    static boolean validReportSize(long bytes){return bytes>0&&bytes<=MAX_REPORT_BYTES;}
    private final Set<String> ids=new HashSet<>();
    private int ok,fault,rejected;

    void add(String id,String status) {
        if(id==null||!id.matches("[A-Za-z0-9_-]{1,80}"))throw new IllegalArgumentException("Invalid fixture ID");
        if(ids.size()>=MAX_FIXTURES)throw new IllegalArgumentException("Too many fixtures");
        if(ids.contains(id))throw new IllegalArgumentException("Duplicate fixture ID");
        if(!"ok".equals(status)&&!"fault".equals(status)&&!"rejected".equals(status))
            throw new IllegalArgumentException("Unknown fixture status");
        ids.add(id);
        if("ok".equals(status))ok++;
        else if("fault".equals(status))fault++;
        else rejected++;
    }

    String text() {
        if(ids.isEmpty())throw new IllegalStateException("No fixtures");
        return "Fixtures: "+ids.size()+" | Reported OK: "+ok+
            " | Runtime faults: "+fault+" | Translation rejections: "+rejected+
            "\nCounts reflect native-reported observations, not independent oracle PASS.";
    }
}
