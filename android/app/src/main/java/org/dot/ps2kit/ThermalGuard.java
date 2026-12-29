package org.dot.ps2kit;

/** Pure state machine; a hot stop is latched until an explicit cool resume. */
final class ThermalGuard {
    static final int UNKNOWN=-1,SEVERE=3;
    private int status=UNKNOWN;
    private boolean latched;

    ThermalGuard(boolean paused){latched=paused;}
    void restorePause(){latched=true;}
    void update(int value){
        status=value>=0&&value<=6?value:UNKNOWN;
        if(status>=SEVERE)latched=true;
    }
    int status(){return status;}
    boolean paused(){return latched;}
    // Only for an individual manual CPU partition, HLE test or software frame.
    // The persistent render latch is never cleared by this decision.
    static final int MAX_BATTERY_TENTHS=450;
    boolean allowSingleTest(int batteryTenths){
        return status>=0 && status<=SEVERE && batteryTenths>0 &&
                batteryTenths<=MAX_BATTERY_TENTHS;
    }
    boolean mayRender(){return !latched;}
    boolean mayResume(){return latched&&status>=0&&status<SEVERE;}
    boolean resume(){
        if(!mayResume())return false;
        latched=false;return true;
    }
    String statusName(){
        switch(status){
            case 0:return "NONE (0)";
            case 1:return "LIGHT (1)";
            case 2:return "MODERATE (2)";
            case 3:return "SEVERE (3)";
            case 4:return "CRITICAL (4)";
            case 5:return "EMERGENCY (5)";
            case 6:return "SHUTDOWN (6)";
            default:return "UNAVAILABLE";
        }
    }
}
