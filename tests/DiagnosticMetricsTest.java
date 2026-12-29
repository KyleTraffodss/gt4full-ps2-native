package org.dot.ps2kit;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** No Android dependencies. Runs against deterministic synthetic clocks, not handset FPS. */
public final class DiagnosticMetricsTest {
    private static final long MS=1_000_000L;
    private static void require(boolean condition,String message) {
        if(!condition)throw new AssertionError(message);
    }
    private static String object(String json,String key) {
        Matcher m=Pattern.compile("\""+Pattern.quote(key)+"\"\\s*:\\s*\\{([^}]*)\\}").matcher(json);
        require(m.find(),"missing object "+key);return m.group(1);
    }
    private static String field(String json,String key) {
        Matcher m=Pattern.compile("\""+Pattern.quote(key)+"\"\\s*:\\s*([^,}\\s]+)").matcher(json);
        require(m.find(),"missing field "+key);return m.group(1);
    }
    private static void equalsNumber(String json,String key,double expected) {
        double actual=Double.parseDouble(field(json,key));
        require(Math.abs(actual-expected)<0.00001,key+": expected "+expected+", observed "+actual);
    }
    private static DiagnosticMetrics bounded() {
        DiagnosticMetrics n=new DiagnosticMetrics(0,1920,1080,100*MS,3);
        long t=0;n.callback(t);
        for(int i=1;i<=6;i++){t+=i*MS;n.callback(t);}
        n.finish(t,"cancelled","bounded");
        return n;
    }
    public static void main(String[] args) {
        DiagnosticMetrics m=new DiagnosticMetrics(0,854,480,100*MS,120000);
        for(long t:new long[]{0,10*MS,30*MS,60*MS})m.callback(t);
        m.input(20,25);m.input(24,25);m.input(26,25); // coalesced, invalid timestamp
        m.drawStarted(1*MS,30);m.drawFinished(1*MS,3*MS);
        m.drawStarted(11*MS,40);m.drawFinished(11*MS,14*MS);
        m.drawStarted(31*MS,60);m.drawFinished(31*MS,35*MS);
        m.drawStarted(61*MS,90);m.drawFinished(61*MS,66*MS);
        m.input(92,92); // pending event explicitly counted as undrawn
        m.finish(100*MS,"timer_completed","synthetic test");
        String json=m.toJson();
        m.callback(99*MS);m.input(0,0);m.drawStarted(90*MS,90);
        m.finish(101*MS,"cancelled","late mutation");
        require(m.toJson().equals(json),"post-finish mutation");
        require(field(json,"status").equals("\"timer_completed\""),"timer outcome");
        equalsNumber(json,"elapsed_ms",100);equalsNumber(json,"target_ms",100);
        equalsNumber(json,"target_fps",30);
        require(json.contains("accepted paced callbacks"),"counter scope is explicit");
        equalsNumber(json,"callback_count",4);equalsNumber(json,"draw_count",4);
        equalsNumber(json,"input_events",3);equalsNumber(json,"input_coalesced",1);
        equalsNumber(json,"input_invalid_timestamps",1);equalsNumber(json,"input_undrawn_at_end",1);
        for(String key:new String[]{"callback_arrival_interval_ms","draw_arrival_interval_ms"}) {
            String series=object(json,key);
            equalsNumber(series,"count",3);equalsNumber(series,"sample_count",3);
            equalsNumber(series,"median",20);equalsNumber(series,"p95",30);equalsNumber(series,"p99",30);
            equalsNumber(series,"median_fps",50);equalsNumber(series,"one_percent_low_fps",1000.0/30);
            require(field(series,"approximate_quantiles").equals("false"),"exact small sample");
        }
        String work=object(json,"draw_work_elapsed_ms");
        equalsNumber(work,"count",4);equalsNumber(work,"median",3.5);
        equalsNumber(work,"p95",5);equalsNumber(work,"p99",5);
        require(!work.contains("median_fps"),"draw work is not FPS");
        String input=object(json,"latest_input_to_draw_begin_ms");
        equalsNumber(input,"count",1);equalsNumber(input,"median",6);
        require(field(json,"presentation_fps").equals("null"),"no presentation claim");
        require(field(json,"gpu_timing_ms").equals("null"),"no GPU claim");
        require(field(json,"touch_to_photon_ms").equals("null"),"no touch-to-photon claim");

        DiagnosticMetrics b=bounded();
        String bJson=b.toJson();
        require(bJson.equals(bounded().toJson()),"reservoir deterministic");
        String capped=object(bJson,"callback_arrival_interval_ms");
        equalsNumber(capped,"count",6);equalsNumber(capped,"sample_count",3);
        equalsNumber(capped,"max",6);equalsNumber(capped,"mean",3.5);
        require(field(capped,"approximate_quantiles").equals("true"),"cap labeled");
        require(field(bJson,"status").equals("\"cancelled\""),"cancel not completion");

        DiagnosticMetrics empty=new DiagnosticMetrics(0,960,540,100*MS,3);
        boolean rejected=false;
        try{empty.finish(99*MS,"timer_completed","early");}catch(IllegalArgumentException e){rejected=true;}
        require(rejected,"early completion rejected");
        rejected=false;try{empty.toJson();}catch(IllegalStateException e){rejected=true;}
        require(rejected,"running summary rejected");
        empty.finish(0,"interrupted","empty");
        String e=empty.toJson();
        require(field(object(e,"callback_arrival_interval_ms"),"median").equals("null"),"no samples -> null");
        require(!e.contains("NaN")&&!e.contains("Infinity"),"valid JSON numeric fields");
        require(field(e,"status").equals("\"interrupted\""),"interruption not completion");
        rejected=false;
        try{new DiagnosticMetrics(0,854,480,1,DiagnosticMetrics.MAX_SAMPLES+1);}catch(IllegalArgumentException x){rejected=true;}
        require(rejected,"sample limit");

        DiagnosticMetrics zero=new DiagnosticMetrics(0,854,480,10*MS,3);
        zero.input(0,0);zero.drawStarted(1*MS,0);zero.drawFinished(1*MS,1*MS);
        zero.callback(11*MS);zero.drawStarted(11*MS,11); // outside window
        zero.finish(12*MS,"timer_completed","deadline");
        String z=zero.toJson();
        equalsNumber(z,"callback_count",0);equalsNumber(z,"draw_count",1);
        equalsNumber(object(z,"latest_input_to_draw_begin_ms"),"median",0);
        equalsNumber(object(z,"draw_work_elapsed_ms"),"median",0);
        DiagnosticMetrics hot=new DiagnosticMetrics(0,854,480,100*MS,3,60);
        hot.callback(10*MS);hot.drawStarted(11*MS,11);hot.drawFinished(11*MS,12*MS);
        hot.finish(20*MS,"interrupted","Thermal guard: Android status SEVERE (3)");
        String h=hot.toJson();
        equalsNumber(h,"target_fps",60);equalsNumber(h,"elapsed_ms",20);
        require(field(h,"status").equals("\"interrupted\""),"thermal stop is not completion");
        require(h.contains("Thermal guard: Android status SEVERE (3)"),"exact thermal stop reason");
        require(field(h,"presentation_fps").equals("null"),"no presentation metric promoted");
        require(hot.summaryText().contains("60 FPS app cap"),"summary records actual cap");
        boolean invalidCap=false;
        try{new DiagnosticMetrics(0,854,480,100*MS,3,120);}catch(IllegalArgumentException expected){invalidCap=true;}
        require(invalidCap,"unbounded cap rejected");
        System.out.println("PASS DiagnosticMetrics: exact interval/draw/input metrics, coalescing, bounded deterministic sampling, deadline, cancellation, interrupted/null and immutable post-finish results (synthetic clocks only)");
    }
}
