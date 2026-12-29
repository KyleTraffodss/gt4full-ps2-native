package org.dot.ps2kit;

import java.util.HashSet;
import java.util.Set;

/** Bounded native-reported counts; intentionally independent of correctness oracle. */
final class FixtureReportSummary {
    static final int MAX_FIXTURES=192; // Legacy complete report only.
    static final int MAX_SHARD_FIXTURES=96;
    static final int MAX_SHARDS=4;
    static final int MAX_REPORT_BYTES=2*1024*1024;
    static boolean validReportSize(long bytes){return bytes>0&&bytes<=MAX_REPORT_BYTES;}
    static boolean validShardCount(int total){return total>=1&&total<=MAX_SHARDS;}
    static boolean legacyAvailable(int total){return validShardCount(total)&&total<=MAX_FIXTURES/MAX_SHARD_FIXTURES;}
    static boolean validShardIndex(int index,int total){return validShardCount(total)&&index>=0&&index<total;}
    static boolean validShardRows(int rows,int index,int total){
        return validShardIndex(index,total)&&rows>0&&rows<=MAX_SHARD_FIXTURES&&
                (index==total-1||rows==MAX_SHARD_FIXTURES);
    }
    static String shardFileName(int index,int total){
        if(!validShardIndex(index,total))throw new IllegalArgumentException("Invalid fixture partition");
        return "fixture-results-shard-"+index+".json";
    }

    private final Set<String> ids=new HashSet<>();
    private final int rowLimit;
    private int ok,fault,rejected;

    FixtureReportSummary(){this(MAX_FIXTURES);}
    FixtureReportSummary(int maxRows){
        if(maxRows!=MAX_FIXTURES&&maxRows!=MAX_SHARD_FIXTURES)
            throw new IllegalArgumentException("Invalid fixture count limit");
        rowLimit=maxRows;
    }

    void add(String id,String status) {
        if(id==null||!id.matches("[A-Za-z0-9_-]{1,80}"))throw new IllegalArgumentException("Invalid fixture ID");
        if(ids.size()>=rowLimit)throw new IllegalArgumentException("Too many fixtures");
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
