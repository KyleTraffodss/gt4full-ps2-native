package org.dot.ps2kit;

/**
 * UI-thread scheduler for diagnostic redraws, independent of OS refresh.
 * Uses monotonic nanoseconds, skips early pulses and resets after a badly
 * missed deadline rather than queueing catch-up frames. The small tolerance
 * permits normal vsync quantization, not extra frame work.
 */
final class FramePacer {
    static final int DEFAULT_FPS=30;
    private static final long EARLY_TOLERANCE_NS=500_000L;
    private static final long SCHEDULE_LEAD_NS=2_000_000L;
    private int targetFps;
    private long periodNs,nextDueNs=-1,lastAcceptedNs=-1;

    FramePacer(int fps){setTargetFps(fps);}
    static boolean validFps(int fps){return fps==30||fps==60;}
    int targetFps(){return targetFps;}
    long periodNs(){return periodNs;}

    void setTargetFps(int fps){
        if(!validFps(fps))throw new IllegalArgumentException("Diagnostic cap must be 30 or 60 FPS");
        if(fps==targetFps)return;
        targetFps=fps;periodNs=(1_000_000_000L+fps-1)/fps;reset();
    }
    void reset(){nextDueNs=-1;lastAcceptedNs=-1;}
    private static long plus(long a,long b){return a>Long.MAX_VALUE-b?Long.MAX_VALUE:a+b;}

    boolean accept(long nowNs){
        if(nowNs<0||nowNs<=lastAcceptedNs)return false;
        if(nextDueNs>=0&&nowNs<nextDueNs-EARLY_TOLERANCE_NS)return false;
        // No catch-up bursts. A moderately delayed vsync keeps nominal phase;
        // a badly missed slot restarts the deadline from this accepted pulse.
        if(nextDueNs<0||nowNs-nextDueNs>=periodNs/3){
            nextDueNs=plus(nowNs,periodNs);
        }else{
            nextDueNs=plus(nextDueNs,periodNs);
        }
        lastAcceptedNs=nowNs;return true;
    }

    // Choreographer applies the remaining display alignment. Request just
    // before the ideal deadline, but accept only a due callback.
    long delayMillis(long nowNs){
        if(nextDueNs<0||nowNs<0||nowNs>=nextDueNs)return 0;
        return Math.max(0L,(nextDueNs-nowNs-SCHEDULE_LEAD_NS)/1_000_000L);
    }
}
