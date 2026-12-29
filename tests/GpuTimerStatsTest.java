package org.dot.ps2kit;

/** Host-only rolling elapsed data checks; no JNI or GL context in this test. */
public final class GpuTimerStatsTest {
    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError(label);
    }
    public static void main(String[] args) {
        GpuTimer disabled = new GpuTimer();
        disabled.contextCreated();
        disabled.init(false);
        disabled.poll();
        check(!disabled.begin() && disabled.statusText().contains("NOT_MEASURED")
                && disabled.statusText().contains("not advertised"), "unadvertised never loads JNI");
        disabled.resetWindow();
        disabled.close();
        check(disabled.statusText().contains("NOT_MEASURED"), "inactive NOT_MEASURED");
        GpuTimer.ElapsedStats s = new GpuTimer.ElapsedStats(3);
        check(s.count() == 0 && s.summary().equals("NOT_MEASURED"), "empty");
        s.add(1_000_000); s.add(2_000_000);
        check(s.summary().contains("median 1.500 ms"), "even median");
        s.add(3_000_000); s.add(8_000_000);
        check(s.count() == 3 && s.summary().contains("median 3.000 ms, p95 8.000, p99 8.000"),
                "bounded wrap");
        s.clear();  // Same clearing operation on reset/disjoint.
        check(s.count() == 0 && s.summary().equals("NOT_MEASURED"), "discard previous window");
        s.add(0);
        check(s.summary().contains("median 0.000 ms"), "real zero result allowed");
        boolean invalid = false;
        try { s.add(-1); } catch (IllegalArgumentException expected) { invalid = true; }
        check(invalid && s.count() == 1, "negative rejected");
        System.out.println("PASS GpuTimerStatsTest: bounded elapsed-only metrics, discard, zero, negative (synthetic only)");
    }
}