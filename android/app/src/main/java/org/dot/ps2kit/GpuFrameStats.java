package org.dot.ps2kit;

import java.util.Arrays;
import java.util.Locale;

/** Rolling CPU-side timings of successful GLSurfaceView draws; no GPU/presentation timing. */
final class GpuFrameStats {
    static final int DEFAULT_CAPACITY = 240;
    private final Ring arrivals, work;
    private long lastArrival = -1;
    private long frames;

    GpuFrameStats() { this(DEFAULT_CAPACITY); }
    GpuFrameStats(int capacity) {
        if (capacity < 1 || capacity > 4096) throw new IllegalArgumentException("Invalid timing capacity");
        arrivals = new Ring(capacity);
        work = new Ring(capacity);
    }

    void reset() {
        arrivals.clear();
        work.clear();
        lastArrival = -1;
        frames = 0;
    }

    /** Call only after successful scene and blit submission; monotonic nanoseconds. */
    void recordFrame(long arrivalNs, long workNs) {
        if (arrivalNs < 0 || workNs < 0 || (lastArrival >= 0 && arrivalNs <= lastArrival))
            throw new IllegalArgumentException("Invalid monotonic frame sample");
        if (lastArrival >= 0) arrivals.add(arrivalNs - lastArrival);
        lastArrival = arrivalNs;
        work.add(workNs);
        frames++;
    }

    long frames() { return frames; }
    Summary arrivalSummary() { return arrivals.summary(); }
    Summary workSummary() { return work.summary(); }

    private static final class Ring {
        final long[] data;
        int count, next;
        Ring(int capacity) { data = new long[capacity]; }
        void clear() { count = next = 0; }
        void add(long sample) {
            data[next] = sample;
            next = (next + 1) % data.length;
            if (count < data.length) count++;
        }
        Summary summary() {
            if (count == 0) return new Summary(0, Double.NaN, Double.NaN, Double.NaN, Double.NaN);
            // When not full next == count; once full the input order is irrelevant to quantiles.
            long[] sorted = Arrays.copyOf(data, count);
            Arrays.sort(sorted);
            int middle = count / 2;
            double median = count % 2 == 1 ? sorted[middle]
                    : sorted[middle - 1] / 2.0 + sorted[middle] / 2.0;
            int tail = Math.max(1, (count + 99) / 100);
            double tailMean = 0;
            for (int i = count - tail; i < count; i++) tailMean += (double) sorted[i] / tail;
            return new Summary(count, median / 1e6, nearest(sorted, 95) / 1e6,
                    nearest(sorted, 99) / 1e6, tailMean / 1e6);
        }
        private static long nearest(long[] sorted, int percentile) {
            int rank = (sorted.length * percentile + 99) / 100;
            return sorted[Math.max(0, rank - 1)];
        }
    }

    static final class Summary {
        final int count;
        final double medianMs, p95Ms, p99Ms, slowestOnePercentMeanMs;
        Summary(int count, double medianMs, double p95Ms, double p99Ms, double tailMs) {
            this.count = count;
            this.medianMs = medianMs;
            this.p95Ms = p95Ms;
            this.p99Ms = p99Ms;
            this.slowestOnePercentMeanMs = tailMs;
        }
        String durationText() {
            if (count == 0) return "waiting for samples";
            return String.format(Locale.US, "median %.2f ms, p95 %.2f, p99 %.2f (%d samples)",
                    medianMs, p95Ms, p99Ms, count);
        }
        String arrivalText() {
            if (count == 0) return "waiting for intervals";
            if (medianMs <= 0 || slowestOnePercentMeanMs <= 0) return durationText();
            return durationText() + String.format(Locale.US,
                    "; %.1f calls/s (median), %.1f calls/s (slowest 1%% mean)",
                    1000.0 / medianMs, 1000.0 / slowestOnePercentMeanMs);
        }
    }
}
