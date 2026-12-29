package org.dot.ps2kit;

/** Pure host test of the bounded CPU-diagnostic metrics (no GL/device assertions). */
public final class GpuFrameStatsTest {
    private static void same(double observed, double expected) {
        if (Math.abs(observed - expected) > 0.000001 || Double.isNaN(observed))
            throw new AssertionError("Expected " + expected + ", got " + observed);
    }
    private static void check(boolean test, String message) {
        if (!test) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        GpuFrameStats s = new GpuFrameStats(3);
        check(s.arrivalSummary().count == 0 && Double.isNaN(s.arrivalSummary().medianMs),
                "empty interval series must be unavailable");
        s.recordFrame(0,4_000_000);
        check(s.arrivalSummary().count == 0,"first frame has no interval");
        s.recordFrame(10_000_000,2_000_000);
        s.recordFrame(30_000_000,3_000_000);
        s.recordFrame(60_000_000,0);
        GpuFrameStats.Summary a = s.arrivalSummary();
        check(a.count == 3 && s.frames() == 4,"bounded interval samples, total frames");
        same(a.medianMs,20); same(a.p95Ms,30); same(a.p99Ms,30);
        same(a.slowestOnePercentMeanMs,30);
        GpuFrameStats.Summary w = s.workSummary();
        check(w.count == 3,"bounded work samples");
        same(w.medianMs,2); same(w.p95Ms,3);
        check(a.arrivalText().contains("50.0 calls/s") &&
                a.arrivalText().contains("33.3 calls/s"),"rates explicitly callback invocations");
        s.recordFrame(100_000_000,7_000_000);
        same(s.arrivalSummary().medianMs,30); // [20,30,40] after ring wrap
        same(s.workSummary().medianMs,3); // [3,0,7]
        check(s.frames() == 5,"total not capped");
        boolean rejected = false;
        try { s.recordFrame(100_000_000,1); }
        catch (IllegalArgumentException expected) { rejected = true; }
        check(rejected && s.frames() == 5,"nonmonotonic arrival rejected");
        s.reset();
        check(s.frames() == 0 && s.arrivalSummary().count == 0 && s.workSummary().count == 0,
                "reset discards paused/resolution timing gaps");
        s.recordFrame(1_000_000_000,0);
        s.recordFrame(1_010_000_000,5_000_000);
        same(s.arrivalSummary().medianMs,10);
        same(s.workSummary().medianMs,2.5);
        System.out.println("PASS GpuFrameStats: bounded rolling callback/work metrics, null/zero handling, rates, reset, monotonic guard (synthetic clocks only).");
    }
}
