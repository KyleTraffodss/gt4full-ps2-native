package org.dot.ps2kit;

import java.util.Arrays;
import java.util.Locale;

/** Optional JNI EXT_disjoint_timer_query; owned exclusively by the GLES render thread. */
final class GpuTimer {
    private static final int QUERY_CAPACITY = 8;
    private final long[] results = new long[QUERY_CAPACITY + 1];
    private final ElapsedStats elapsed = new ElapsedStats(240);
    private boolean linked, initialized, enabled;
    private int bits;
    private long skipped, rejected, disjoints;
    private String unavailable = "waiting for GL capability check";

    void contextCreated() {
        // A newly created context cannot delete the previous context's query names.
        if (linked) {
            try { nativeAbandon(); }
            catch (LinkageError | SecurityException e) { linked = false; }
        }
        initialized = enabled = false;
        unavailable = "waiting for GL capability check";
        clearStats();
    }

    void resetWindow() {
        clearStats();
        if (enabled) {
            try { nativeDiscard(); }
            catch (LinkageError | SecurityException e) { disable("JNI discard unavailable"); }
        }
    }

    void close() {
        if (linked && initialized) {
            try { nativeClose(); }
            catch (LinkageError | SecurityException e) { linked = false; }
        }
        initialized = enabled = false;
        unavailable = "diagnostic inactive";
        clearStats();
    }

    private void clearStats() {
        elapsed.clear();
        skipped = rejected = disjoints = 0;
    }

    void init(boolean advertised) {
        if (initialized) return;
        initialized = true;
        if (!advertised) {
            unavailable = "GL_EXT_disjoint_timer_query not advertised";
            return;
        }
        try {
            // MainActivity may load ps2kit asynchronously. The same classloader
            // can safely load it here too; failure disables only this diagnostic.
            if (!linked) {
                System.loadLibrary("ps2kit");
                linked = true;
            }
            int code = nativeInit();
            if (code >= 30 && code <= 64) {
                bits = code;
                enabled = true;
            } else {
                switch (code) {
                    case -3: unavailable = "no current EGL context"; break;
                    case -4: unavailable = "native GL context does not advertise extension"; break;
                    case -5: unavailable = "required EXT entry point missing"; break;
                    case -6: unavailable = "unusable elapsed counter width"; break;
                    case -7: unavailable = "elapsed query target already active"; break;
                    default: unavailable = "native timer initialization failed"; break;
                }
            }
        } catch (LinkageError | SecurityException e) {
            disable("JNI timer unavailable");
        }
    }

    private void disable(String reason) {
        enabled = false;
        elapsed.clear();
        unavailable = reason;
        if (linked) {
            try { nativeClose(); }
            catch (LinkageError | SecurityException e) { linked = false; }
        }
    }

    /** Poll after setup, before draw; only already-available results can be collected. */
    void poll() {
        if (!enabled) return;
        try {
            int count = nativePoll(results);
            if (count < -1 || count > QUERY_CAPACITY || results[QUERY_CAPACITY] < 0) {
                disable("EXT poll failed");
                return;
            }
            rejected += results[QUERY_CAPACITY];
            if (count == -1) {
                elapsed.clear();
                disjoints++;
                return;
            }
            for (int i = 0; i < count; i++) {
                if (results[i] < 0) {
                    disable("invalid elapsed result");
                    return;
                }
                elapsed.add(results[i]);
            }
        } catch (LinkageError | SecurityException e) { disable("JNI poll unavailable"); }
    }

    boolean begin() {
        if (!enabled) return false;
        try {
            int code = nativeBegin();
            if (code == 1) return true;
            if (code == 0) skipped++;
            else disable("EXT begin failed");
        } catch (LinkageError | SecurityException e) { disable("JNI begin unavailable"); }
        return false;
    }

    void end(boolean keep) {
        if (!enabled) return;
        try {
            if (nativeEnd(keep) != 1) disable("EXT end failed");
        } catch (LinkageError | SecurityException e) { disable("JNI end unavailable"); }
    }

    String statusText() {
        if (!enabled) return "GPU elapsed (scene + blit): NOT_MEASURED (" + unavailable + ")";
        String counters = String.format(Locale.US,
                "%d-bit counter; %,d ring-full skips, %,d discarded results, %,d disjoint events",
                bits, skipped, rejected, disjoints);
        if (elapsed.count() == 0)
            return "GPU elapsed (scene + blit): NOT_MEASURED (awaiting valid EXT samples); " + counters;
        return "GPU elapsed (scene + blit, EXT TIME_ELAPSED): " + elapsed.summary() + "; " + counters;
    }

    static final class ElapsedStats {
        private final long[] data;
        private int count, next;
        ElapsedStats(int capacity) {
            if (capacity < 1 || capacity > 4096) throw new IllegalArgumentException("Invalid capacity");
            data = new long[capacity];
        }
        void clear() { count = next = 0; }
        int count() { return count; }
        void add(long nanoseconds) {
            if (nanoseconds < 0) throw new IllegalArgumentException("Negative GPU elapsed duration");
            data[next] = nanoseconds;
            next = (next + 1) % data.length;
            if (count < data.length) count++;
        }
        String summary() {
            if (count == 0) return "NOT_MEASURED";
            long[] sorted = Arrays.copyOf(data, count);
            Arrays.sort(sorted);
            int mid = count / 2;
            double median = count % 2 == 1 ? sorted[mid] : sorted[mid-1]/2.0 + sorted[mid]/2.0;
            return String.format(Locale.US, "median %.3f ms, p95 %.3f, p99 %.3f (%d samples)",
                    median/1e6, sorted[(count*95+99)/100-1]/1e6,
                    sorted[(count*99+99)/100-1]/1e6, count);
        }
    }

    private static native void nativeAbandon();
    private static native void nativeClose();
    private static native int nativeInit();
    private static native void nativeDiscard();
    private static native int nativePoll(long[] samples);
    private static native int nativeBegin();
    private static native int nativeEnd(boolean keep);
}