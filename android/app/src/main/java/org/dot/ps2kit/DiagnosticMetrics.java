package org.dot.ps2kit;

import java.util.Arrays;
import java.util.Locale;

/**
 * App-local, bounded, monotonic diagnostic metrics. No Android or renderer dependency.
 * Time samples are nanoseconds, except input event timestamps which use uptimeMillis.
 * All writes must be on the UI thread; after finish, one worker owns summary sorting.
 */
final class DiagnosticMetrics {
    static final long TARGET_NS = 900_000_000_000L;
    static final int MAX_SAMPLES = 120_000;
    private final long startNs, deadlineNs;
    private final int width, height, sampleLimit, targetFps;
    private final Series callbacks, drawIntervals, drawWork, inputDelay;
    private long lastCallback = -1, lastDraw = -1, lastInputUptimeMs = -1;
    private long callbackCount, drawCount, inputEvents, coalescedInputs, invalidInputs, undrawnInputs;
    private long endNs = -1;
    private String status, reason;
    private Summary callbackSummary, drawIntervalSummary, drawWorkSummary, inputSummary;

    DiagnosticMetrics(long startNs, int width, int height) {
        this(startNs, width, height, TARGET_NS, MAX_SAMPLES, 30);
    }

    DiagnosticMetrics(long startNs, int width, int height, int fps) {
        this(startNs, width, height, TARGET_NS, MAX_SAMPLES, fps);
    }

    // Short bounded durations and sample capacity are injectable for the host-only tests.
    DiagnosticMetrics(long startNs, int width, int height, long durationNs, int limit) {
        this(startNs, width, height, durationNs, limit, 30);
    }

    DiagnosticMetrics(long startNs, int width, int height, long durationNs, int limit, int fps) {
        if ((fps != 30 && fps != 60) || startNs < 0 || width <= 0 || height <= 0 || durationNs <= 0 ||
                durationNs > TARGET_NS || startNs > Long.MAX_VALUE - durationNs ||
                limit <= 0 || limit > MAX_SAMPLES)
            throw new IllegalArgumentException("Invalid profile bounds");
        this.startNs = startNs;
        this.deadlineNs = startNs + durationNs;
        this.width = width;
        this.height = height;
        this.sampleLimit = limit;
        this.targetFps = fps;
        callbacks = new Series(limit, 0x3184b7cb38c9980bL);
        drawIntervals = new Series(limit, 0x4cb203651cd86083L);
        drawWork = new Series(limit, 0x46b5ed27ba8da19dL);
        inputDelay = new Series(limit, 0x3585d34423ba9f53L);
    }

    boolean isDue(long nowNs) { return nowNs >= deadlineNs; }
    long elapsedNs(long nowNs) { return Math.max(0L, nowNs - startNs); }
    long remainingNs(long nowNs) { return Math.max(0L, deadlineNs - nowNs); }
    long callbackCount() { return callbackCount; }
    long drawCount() { return drawCount; }
    private boolean openAt(long nowNs) {
        return endNs < 0 && nowNs >= startNs && nowNs < deadlineNs;
    }

    void callback(long nowNs) {
        if (!openAt(nowNs)) return;
        callbackCount++;
        if (lastCallback >= 0 && nowNs > lastCallback) callbacks.add(nowNs - lastCallback);
        lastCallback = nowNs;
    }

    void input(long eventUptimeMs, long observedUptimeMs) {
        if (endNs >= 0) return;
        if (eventUptimeMs < 0 || eventUptimeMs > observedUptimeMs) {
            invalidInputs++;
            return;
        }
        inputEvents++;
        if (lastInputUptimeMs >= 0) coalescedInputs++;
        lastInputUptimeMs = eventUptimeMs;
    }

    void drawStarted(long nowNs, long uptimeMs) {
        if (!openAt(nowNs)) return;
        drawCount++;
        if (lastDraw >= 0 && nowNs > lastDraw) drawIntervals.add(nowNs - lastDraw);
        lastDraw = nowNs;
        if (lastInputUptimeMs >= 0) {
            long milliseconds = uptimeMs - lastInputUptimeMs;
            if (milliseconds >= 0 && milliseconds <= Long.MAX_VALUE / 1_000_000L) {
                inputDelay.add(milliseconds * 1_000_000L);
            } else {
                invalidInputs++;
            }
            lastInputUptimeMs = -1;
        }
    }

    void drawFinished(long beginNs, long nowNs) {
        if (openAt(beginNs) && nowNs >= beginNs) drawWork.add(nowNs - beginNs);
    }

    void finish(long nowNs, String outcome, String detail) {
        if (endNs >= 0) return;
        if (!"timer_completed".equals(outcome) && !"cancelled".equals(outcome) &&
                !"interrupted".equals(outcome))
            throw new IllegalArgumentException("Unknown profile outcome");
        if ("timer_completed".equals(outcome) && nowNs < deadlineNs)
            throw new IllegalArgumentException("Profile timer ended early");
        endNs = Math.max(startNs, nowNs);
        status = outcome;
        reason = detail == null ? "" : detail;
        if (lastInputUptimeMs >= 0) undrawnInputs++;
        lastInputUptimeMs = -1;
    }

    private void summarize() {
        if (endNs < 0) throw new IllegalStateException("Profile still running");
        if (callbackSummary != null) return;
        callbackSummary = callbacks.summary();
        drawIntervalSummary = drawIntervals.summary();
        drawWorkSummary = drawWork.summary();
        inputSummary = inputDelay.summary();
    }

    String summaryText() {
        summarize();
        StringBuilder s = new StringBuilder();
        s.append(status.toUpperCase(Locale.US)).append(" - ").append(reason).append('\n');
        s.append(String.format(Locale.US, "%dx%d logical buffer | %d FPS app cap | %.2fs elapsed | %d paced callbacks, %d diagnostic draws\n",
                width, height, targetFps, (endNs - startNs) / 1e9, callbackCount, drawCount));
        s.append("Callback arrivals: ").append(callbackSummary.intervalText()).append('\n');
        s.append("Draw arrivals: ").append(drawIntervalSummary.intervalText()).append('\n');
        s.append("Draw work (CPU-side elapsed): ").append(drawWorkSummary.durationText()).append('\n');
        s.append("Latest input event to draw begin: ").append(inputSummary.durationText()).append('\n');
        s.append("Not GPU presentation, PS2 workload FPS, or touch-to-photon latency.");
        return s.toString();
    }

    String toJson() {
        summarize();
        StringBuilder s = new StringBuilder(1800);
        s.append('{').append("\"schema\":\"canvas-diagnostic-v1\",");
        s.append("\"status\":").append(quote(status)).append(",\"reason\":").append(quote(reason)).append(',');
        s.append("\"target_ms\":").append(number((deadlineNs - startNs) / 1e6)).append(',');
        s.append("\"elapsed_ms\":").append(number((endNs - startNs) / 1e6)).append(',');
        s.append("\"logical_width\":").append(width).append(",\"logical_height\":").append(height).append(',');
        s.append("\"target_fps\":").append(targetFps).append(',');
        s.append("\"counter_scope\":\"accepted paced callbacks and actual diagnostic draw invocations, not all display vsyncs or cached UI reblits\",");
        s.append("\"sample_limit_per_series\":").append(sampleLimit).append(',');
        s.append("\"callback_count\":").append(callbackCount).append(",\"draw_count\":").append(drawCount).append(',');
        s.append("\"input_events\":").append(inputEvents).append(",\"input_coalesced\":").append(coalescedInputs);
        s.append(",\"input_invalid_timestamps\":").append(invalidInputs).append(",\"input_undrawn_at_end\":").append(undrawnInputs).append(',');
        s.append("\"callback_arrival_interval_ms\":").append(callbackSummary.json(true)).append(',');
        s.append("\"draw_arrival_interval_ms\":").append(drawIntervalSummary.json(true)).append(',');
        s.append("\"draw_work_elapsed_ms\":").append(drawWorkSummary.json(false)).append(',');
        s.append("\"latest_input_to_draw_begin_ms\":").append(inputSummary.json(false)).append(',');
        s.append("\"clock\":\"elapsedRealtimeNanos for arrival/work; uptimeMillis event to draw begin\",");
        s.append("\"fps_definition\":\"1000 / median interval ms; 1% low = 1000 / mean slowest ceil(1%) intervals\",");
        s.append("\"quantiles\":\"median midpoint; p95/p99 nearest rank; deterministic reservoir only beyond sample limit\",");
        s.append("\"presentation_fps\":null,\"gpu_timing_ms\":null,\"touch_to_photon_ms\":null,\"retail_game_performance\":null");
        return s.append('}').toString();
    }

    private static String number(double value) {
        return Double.isFinite(value) ? String.format(Locale.US, "%.6f", value) : "null";
    }
    private static String quote(String value) {
        StringBuilder s = new StringBuilder("\"");
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c == '\\' || c == '"') s.append('\\').append(c);
            else if (c < 32) s.append(String.format(Locale.US, "\\u%04x", (int)c));
            else s.append(c);
        }
        return s.append('"').toString();
    }

    private static final class Series {
        final long[] samples;
        long observations, maximum = -1, randomState;
        double sum;
        Series(int count, long seed) { samples = new long[count]; randomState = seed; }
        void add(long ns) {
            if (ns < 0) return;
            observations++;
            sum += ns;
            maximum = Math.max(maximum, ns);
            if (observations <= samples.length) {
                samples[(int)observations - 1] = ns;
            } else {
                // Deterministic Algorithm R reservoir; full observation count, sum and max retained.
                randomState ^= randomState << 13;
                randomState ^= randomState >>> 7;
                randomState ^= randomState << 17;
                long selected = Long.remainderUnsigned(randomState, observations);
                if (selected < samples.length) samples[(int)selected] = ns;
            }
        }
        Summary summary() {
            int n = (int)Math.min(observations, samples.length);
            if (n == 0) return new Summary(0, 0, Double.NaN, Double.NaN, Double.NaN,
                    Double.NaN, Double.NaN, Double.NaN);
            Arrays.sort(samples, 0, n);
            double median = n % 2 == 0 ? (samples[n/2 - 1] / 2.0 + samples[n/2] / 2.0) : samples[n/2];
            double p95 = samples[(int)Math.ceil(n * 0.95) - 1];
            double p99 = samples[(int)Math.ceil(n * 0.99) - 1];
            int slow = Math.max(1, (int)Math.ceil(n * 0.01));
            double slowSum = 0;
            for (int i = n - slow; i < n; i++) slowSum += samples[i];
            return new Summary(observations, n, median / 1e6, p95 / 1e6, p99 / 1e6,
                    maximum / 1e6, sum / observations / 1e6, slowSum / slow / 1e6);
        }
    }
    private static final class Summary {
        final long count;
        final int sampleCount;
        final double median, p95, p99, max, mean, tailMean;
        Summary(long count, int sampleCount, double median, double p95, double p99,
                double max, double mean, double tailMean) {
            this.count=count; this.sampleCount=sampleCount; this.median=median; this.p95=p95;
            this.p99=p99; this.max=max; this.mean=mean; this.tailMean=tailMean;
        }
        String intervalText() {
            if (count == 0) return "no samples";
            return String.format(Locale.US, "median %.2f FPS, 1%% low %.2f FPS | p95 %.2f ms, p99 %.2f ms (%d measured, %d sampled)",
                    median > 0 ? 1000 / median : Double.NaN, tailMean > 0 ? 1000 / tailMean : Double.NaN,
                    p95, p99, count, sampleCount);
        }
        String durationText() {
            if (count == 0) return "no samples";
            return String.format(Locale.US, "median %.2f ms, p95 %.2f, p99 %.2f, max %.2f (%d measured, %d sampled)",
                    median, p95, p99, max, count, sampleCount);
        }
        String json(boolean interval) {
            String common = "{\"count\":"+count+",\"sample_count\":"+sampleCount+
                    ",\"approximate_quantiles\":"+(count>sampleCount)+
                    ",\"median\":"+number(median)+",\"p95\":"+number(p95)+
                    ",\"p99\":"+number(p99)+",\"max\":"+number(max)+
                    ",\"mean\":"+number(mean);
            if (interval) common += ",\"median_fps\":"+number(median>0?1000/median:Double.NaN)+
                    ",\"one_percent_low_fps\":"+number(tailMean>0?1000/tailMean:Double.NaN);
            return common+"}";
        }
    }
}
