package org.dot.ps2kit;

/** Synthetic monotonic clocks only; no Android, device, GPU or OS-refresh access. */
public final class FramePacerThermalTest {
    private static void check(boolean v,String msg){if(!v)throw new AssertionError(msg);}
    private static void near(int actual,int expected,String name){
        check(Math.abs(actual-expected)<=1,name+": expected "+expected+", observed "+actual);
    }
    private static int simulate(int hz,int cap,int seconds){
        FramePacer p=new FramePacer(cap);int accepted=0;long prev=-1;
        for(int i=0;i<=hz*seconds;i++){
            long t=i*1_000_000_000L/hz;
            if(p.accept(t)){
                if(prev>=0)check(t-prev>p.periodNs()/2,"catch-up burst");prev=t;accepted++;
            }
        }
        return accepted;
    }
    public static void main(String[] args){
        check(FramePacer.DEFAULT_FPS==30,"default 30");
        near(simulate(120,30,10),301,"120Hz -> 30 cap");
        near(simulate(90,30,10),301,"90Hz -> 30 cap");
        near(simulate(60,30,10),301,"60Hz -> 30 cap");
        near(simulate(120,60,10),601,"120Hz -> 60 cap");
        FramePacer p=new FramePacer(30);
        check(p.accept(0),"first frame accepts");
        check(!p.accept(0)&&!p.accept(10_000_000),"duplicate and early callbacks skipped");
        check(p.delayMillis(0)>=30&&p.delayMillis(0)<=33,"scheduler delay is bounded and nonbusy");
        check(p.accept(34_000_000),"due frame accepted");
        check(p.accept(2_000_000_000L),"late callback accepted once");
        check(!p.accept(2_001_000_000L),"missed slots do not queue catch-up");
        check(!p.accept(100),"non-monotonic callback denied");
        p.setTargetFps(60);check(p.targetFps()==60&&p.accept(3_000_000_000L),"cap change resets");
        check(!p.accept(3_001_000_000L),"early after change");
        p.reset();check(p.accept(0),"lifecycle reset");
        boolean invalid=false;
        try{p.setTargetFps(120);}catch(IllegalArgumentException ex){invalid=true;}
        check(invalid&&p.targetFps()==60,"invalid cap rejected without mutation");

        ThermalGuard g=new ThermalGuard(false);
        check(g.status()==ThermalGuard.UNKNOWN&&g.mayRender()&&!g.mayResume(),"API unavailable explicit");
        check(!g.allowSingleTest(400),"unknown thermal status blocks test");
        for(int status=0;status<=6;status++){
            ThermalGuard single=new ThermalGuard(false);
            single.update(status);
            check(single.allowSingleTest(450)==(status<=3),"45.0 C inclusive up to severe");
            check(single.allowSingleTest(410)==(status<=3),"critical and above must block");
            for(int bad:new int[]{Integer.MIN_VALUE,-1,0,451,500,Integer.MAX_VALUE})
                check(!single.allowSingleTest(bad),"missing or hot battery rejected");
            check(single.paused()==(status>=3),"test cannot release renderer latch");
        }
        g.update(2);check(g.mayRender(),"moderate no false severe");
        g.update(3);check(g.paused()&&!g.mayRender()&&!g.resume(),"severe immediately latched");
        g.update(6);check(g.paused()&&!g.resume(),"worse state still blocked");
        g.update(1);check(g.paused()&&g.mayResume()&&!g.mayRender(),"cooldown is not auto-resume");
        g.update(-1);check(g.paused()&&!g.mayResume()&&!g.resume(),"unavailable cannot clear hot latch");
        g.update(0);check(g.resume()&&g.mayRender()&&!g.paused(),"manual cool resume");
        g.update(4);check(g.paused(),"repeat severe event relatches");
        ThermalGuard restored=new ThermalGuard(true);
        restored.update(0);check(restored.paused()&&!restored.mayRender(),"persisted latch retained");
        check(restored.resume()&&restored.mayRender(),"persisted latch manual confirmation");
        restored.restorePause();restored.update(7);
        check(restored.status()==ThermalGuard.UNKNOWN&&!restored.resume(),"invalid status fail-closed");

        // Exercise the same pure metric object with actual accepted pacer ticks.
        FramePacer accepted=new FramePacer(30);
        DiagnosticMetrics metrics=new DiagnosticMetrics(0,854,480,1_100_000_000L,100,30);
        int callbacks=0;
        for(int i=0;i<=120;i++){
            long t=i*1_000_000_000L/120;
            if(accepted.accept(t)){metrics.callback(t);callbacks++;}
        }
        metrics.finish(1_010_000_000L,"interrupted","Thermal guard: Android status SEVERE (3)");
        near(callbacks,31,"accepted paced callbacks only");
        check(metrics.callbackCount()==callbacks,"skipped vsyncs not recorded");
        check(metrics.drawCount()==0,"no draw invocations fabricated from callbacks");
        check(metrics.toJson().contains("\"target_fps\":30"),"actual target retained");
        System.out.println("PASS FramePacerThermal: synthetic cap, early/missed/duplicate events, lifecycle reset, thermal latch/manual cool resume, accepted callback metrics");
    }
}
