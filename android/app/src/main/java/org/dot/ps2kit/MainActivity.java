package org.dot.ps2kit;

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.net.Uri;
import android.os.Bundle;
import android.os.Build;
import android.view.WindowInsets;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.view.Choreographer;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.AdapterView;
import java.io.InputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import android.util.AtomicFile;
import android.util.Log;
import org.json.JSONObject;
import org.json.JSONTokener;
import org.json.JSONException;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int PICK=2045;
    private static final int[] HEIGHT={480,540,720,1080};
    private static final int[] WIDTH={854,960,1280,1920};
    private static final int BG=Color.rgb(20,28,40), FG=Color.rgb(233,239,245), ACCENT=Color.rgb(53,202,181);
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final Handler ui=new Handler(Looper.getMainLooper());
    private TextView report, metadata;
    private Button run;
    private DiagnosticView diagnostic;
    private volatile boolean ended=false;
    private boolean libraryLoaded;
    private String libraryError;
    private native String nativeRunFixtures();

    private int dp(float value){return (int)(value*getResources().getDisplayMetrics().density+0.5f);}
    private TextView label(String text,int size){TextView v=new TextView(this);v.setTextColor(FG);v.setTextSize(size);v.setText(text);v.setPadding(0,dp(5),0,dp(5));return v;}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        try{System.loadLibrary("ps2kit");libraryLoaded=true;}catch(LinkageError|SecurityException e){libraryError=e.toString();}
        ScrollView scroll=new ScrollView(this);
        LinearLayout layout=new LinearLayout(this);layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(dp(18),dp(16),dp(18),dp(24));layout.setBackgroundColor(BG);
        scroll.addView(layout);setContentView(scroll);
        if(Build.VERSION.SDK_INT>=35){scroll.setOnApplyWindowInsetsListener((v, insets)->{android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());v.setPadding(bars.left,bars.top,bars.right,bars.bottom);return insets;});scroll.requestApplyInsets();}
        layout.addView(label("PS2 / ARM64",28));
        TextView title=label("COMPATIBILITY LAB  •  SYNTHETIC FIXTURES",13);title.setTextColor(ACCENT);layout.addView(title);
        layout.addView(label("Native CPU fixture test + separate Java Canvas diagnostics. Not Gran Turismo 4, not a playable PS2 runtime or Graphics Synthesizer implementation.",15));
        layout.addView(label("AOT CPU test",20));
        run=new Button(this);run.setText("Run native fixtures");layout.addView(run);
        report=label(libraryLoaded?"READY · native library loaded; fixtures have not run.":"FAIL · native library missing: "+libraryError,14);
        report.setTextIsSelectable(true);layout.addView(report);
        run.setOnClickListener(v->runNative());
        layout.addView(label("Diagnostic renderer",20));
        layout.addView(label("Java Canvas logical buffer only. Touch anywhere, move an attached gamepad, or press D-pad/buttons. This is not PS2 graphics.",14));
        Spinner quality=new Spinner(this);
        ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"854 × 480","960 × 540","1280 × 720","1920 × 1080"});
        quality.setAdapter(adapter);layout.addView(quality);
        diagnostic=new DiagnosticView();
        layout.addView(diagnostic,new LinearLayout.LayoutParams(-1,dp(285)));
        quality.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            @Override public void onItemSelected(AdapterView<?> parent,View view,int pos,long id){diagnostic.resize(pos);}
            @Override public void onNothingSelected(AdapterView<?> parent){}
        });
        layout.addView(label("Local input inspection",20));
        Button choose=new Button(this);choose.setText("Inspect file metadata (read-only)");layout.addView(choose);
        metadata=label("No file selected. No ISO execution or save import implemented.",14);layout.addView(metadata);
        choose.setOnClickListener(v->{
            Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);
            i.setType("*/*");i.addCategory(Intent.CATEGORY_OPENABLE);i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            try{startActivityForResult(i,PICK);}catch(Exception e){metadata.setText("FAIL · file picker unavailable: "+e);}
        });
    }
    private static final int MAX_REPORT_BYTES=1024*1024;
    private static String hexSha256(byte[] bytes) throws NoSuchAlgorithmException{
        byte[] sum=MessageDigest.getInstance("SHA-256").digest(bytes);
        StringBuilder result=new StringBuilder(64);
        for(byte value:sum)result.append(String.format(Locale.US,"%02x",value&255));
        return result.toString();
    }
    private static void discardOldReport(AtomicFile f) throws IOException{
        f.delete();
        File base=f.getBaseFile();
        if(base.exists()||new File(base.getPath()+".bak").exists()||new File(base.getPath()+".new").exists())
            throw new IOException("Previous report still exists");
    }
    private static String saveNativeReport(AtomicFile f,String value) throws IOException, JSONException, NoSuchAlgorithmException{
        if(value.length()>MAX_REPORT_BYTES)throw new IOException("Native report exceeds size limit");
        byte[] exact=value.getBytes(StandardCharsets.UTF_8);
        if(exact.length>MAX_REPORT_BYTES)throw new IOException("UTF-8 report exceeds size limit");
        JSONTokener parser=new JSONTokener(value);
        Object parsed=parser.nextValue();
        if(!(parsed instanceof JSONObject)||parser.nextClean()!=0)throw new JSONException("Expected exactly one JSON object");
        String digest=hexSha256(exact);
        FileOutputStream stream=null;
        try{
            stream=f.startWrite();
            stream.write(exact);
            f.finishWrite(stream);stream=null;
        }catch(IOException|RuntimeException error){
            if(stream!=null)f.failWrite(stream);
            throw error;
        }
        // AtomicFile itself may log rather than throw for rename/fsync errors.
        // Read back its actual bytes through openRead; compare SHA and length.
        long observed=0;
        MessageDigest check=MessageDigest.getInstance("SHA-256");
        try(InputStream in=f.openRead()){
            byte[] chunk=new byte[4096];int n;
            while((n=in.read(chunk))!=-1){
                observed+=n;
                if(observed>MAX_REPORT_BYTES)throw new IOException("Stored report exceeds size limit");
                check.update(chunk,0,n);
            }
        }
        byte[] actual=check.digest(), intended=MessageDigest.getInstance("SHA-256").digest(exact);
        if(observed!=exact.length||!MessageDigest.isEqual(actual,intended))throw new IOException("Stored report differs from native output");
        Log.i("PS2Kit","FIXTURE_REPORT_SAVED bytes="+observed+" sha256="+digest);
        return "Report saved and verified: "+observed+" bytes, SHA-256 "+digest+"\n";
    }
    private void runNative(){
        if(!libraryLoaded){report.setText("FAIL · native library missing: "+libraryError);return;}
        run.setEnabled(false);report.setText("RUNNING · native fixture call in background…");
        worker.execute(()->{
            String value;
            AtomicFile output=new AtomicFile(new File(getFilesDir(),"fixture-results.json"));
            try{
                discardOldReport(output);
                String nativeJson=nativeRunFixtures();
                if(nativeJson==null||nativeJson.trim().isEmpty()){
                    value="FAIL · native returned empty report";
                }else{
                    try{
                        value=saveNativeReport(output,nativeJson)+"NATIVE RETURN (verbatim; independent oracle pending)\n"+nativeJson;
                    }catch(JSONException e){
                        output.delete();value="FAIL · malformed native JSON: "+e;
                    }catch(IOException|NoSuchAlgorithmException|RuntimeException e){
                        output.delete();value="FAIL · report save/verification: "+e;
                    }
                }
            }catch(IOException e){value="FAIL · report reset: "+e;}
            catch(LinkageError|RuntimeException e){value="FAIL · native fixture invocation: "+e;}
            final String result=value;
            ui.post(()->{if(!ended){report.setText(result);run.setEnabled(true);}});
        });
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=PICK||result!=RESULT_OK||data==null||data.getData()==null)return;
        Uri selected=data.getData();
        metadata.setText("Reading metadata and testing read-only access…");
        worker.execute(()->{
            String name="unknown",size="unknown",type="unknown",access;
            try{
                type=getContentResolver().getType(selected);
                try(Cursor c=getContentResolver().query(selected,new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE},null,null,null)){
                    if(c!=null&&c.moveToFirst()){
                        if(!c.isNull(0))name=c.getString(0);
                        if(!c.isNull(1))size=Long.toString(c.getLong(1));
                    }
                }
                try(InputStream in=getContentResolver().openInputStream(selected)){
                    access=in==null?"FAIL · null input stream":"OPEN OK · "+(in.read()==-1?"empty stream":"one byte readable");
                }
            }catch(Exception e){access="FAIL · "+e.getClass().getSimpleName()+": "+e.getMessage();}
            String text="Metadata only: "+name+"\nSize (bytes): "+size+"\nMIME: "+type+"\n"+access+"\nNot a format, region, or compatibility check. No data copied or changed.";
            ui.post(()->{if(!ended)metadata.setText(text);});
        });
    }
    @Override protected void onResume(){super.onResume();if(diagnostic!=null)diagnostic.start();}
    @Override protected void onPause(){if(diagnostic!=null)diagnostic.stop();super.onPause();}
    @Override protected void onDestroy(){ended=true;if(diagnostic!=null)diagnostic.dispose();worker.shutdownNow();super.onDestroy();}
    @Override public boolean dispatchGenericMotionEvent(MotionEvent event){
        if(diagnostic!=null&&(event.getSource()&InputDevice.SOURCE_JOYSTICK)==InputDevice.SOURCE_JOYSTICK&&event.getAction()==MotionEvent.ACTION_MOVE){
            diagnostic.axisX=axis(event,MotionEvent.AXIS_X);diagnostic.axisY=axis(event,MotionEvent.AXIS_Y);return true;
        }
        return super.dispatchGenericMotionEvent(event);
    }
    private static float axis(MotionEvent e,int axis){
        float value=e.getAxisValue(axis);InputDevice d=e.getDevice();
        InputDevice.MotionRange range=d==null?null:d.getMotionRange(axis,e.getSource());
        float dead=range==null?0.12f:Math.max(0.12f,range.getFlat());return Math.abs(value)>dead?value:0;
    }
    @Override public boolean dispatchKeyEvent(KeyEvent e){
        if(diagnostic!=null&&(KeyEvent.isGamepadButton(e.getKeyCode())||
            (e.getKeyCode()>=KeyEvent.KEYCODE_DPAD_UP&&e.getKeyCode()<=KeyEvent.KEYCODE_DPAD_CENTER))){
            if(e.getAction()==KeyEvent.ACTION_DOWN)diagnostic.lastKey=KeyEvent.keyCodeToString(e.getKeyCode());
            else if(e.getAction()==KeyEvent.ACTION_UP)diagnostic.lastKey="released "+KeyEvent.keyCodeToString(e.getKeyCode());
        }
        return super.dispatchKeyEvent(e);
    }
    private final class DiagnosticView extends View implements Choreographer.FrameCallback {
        final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        final RectF dst=new RectF();
        final long[] intervals=new long[120];
        final float[] touchX=new float[10],touchY=new float[10];
        Bitmap buffer; Canvas surface;
        int res=0,touches=0,count=0,index=0;
        long lastFrame=0;boolean active;
        float axisX,axisY;
        String lastKey="none",bufferError="";
        DiagnosticView(){super(MainActivity.this);setClickable(true);setFocusable(true);resize(0);}
        void resize(int value){
            if(value<0||value>=HEIGHT.length)return;
            if(buffer!=null&&res==value)return;
            Bitmap next;
            try{next=Bitmap.createBitmap(WIDTH[value],HEIGHT[value],Bitmap.Config.ARGB_8888);}
            catch(OutOfMemoryError|IllegalArgumentException e){bufferError="Buffer allocation failed: "+value;invalidate();return;}
            buffer=next;surface=new Canvas(next);res=value;bufferError="";
            // Let GC reclaim the previous bitmap; the renderer may still hold it.
            count=0;index=0;lastFrame=0;invalidate();
        }
        void start(){if(active)return;active=true;lastFrame=0;count=0;index=0;Choreographer.getInstance().postFrameCallback(this);}
        void stop(){active=false;Choreographer.getInstance().removeFrameCallback(this);lastFrame=0;touches=0;axisX=axisY=0;lastKey="none";}
        void dispose(){stop();if(buffer!=null){buffer=null;surface=null;}}
        @Override public void doFrame(long time){
            if(!active)return;
            if(lastFrame>0&&time>lastFrame){intervals[index]=time-lastFrame;index=(index+1)%intervals.length;count=Math.min(count+1,intervals.length);}
            lastFrame=time;invalidate();Choreographer.getInstance().postFrameCallback(this);
        }
        void geometry(){
            int w=buffer.getWidth(),h=buffer.getHeight();surface.drawColor(Color.rgb(8,16,27));
            paint.setColor(Color.rgb(35,52,73));paint.setStrokeWidth(Math.max(1,h/400f));
            for(int i=1;i<10;i++)surface.drawLine(i*w/10f,0,i*w/10f,h,paint);
            for(int i=1;i<6;i++)surface.drawLine(0,i*h/6f,w,i*h/6f,paint);
            float x=w/2f+axisX*w*0.28f,y=h/2f+axisY*h*0.28f;
            paint.setColor(ACCENT);surface.drawCircle(x,y,h*0.075f,paint);
            paint.setColor(Color.rgb(236,183,89));for(int i=0;i<touches;i++)surface.drawCircle(touchX[i]*w,touchY[i]*h,h*0.035f,paint);
            paint.setColor(FG);paint.setTextSize(h*0.037f);
            surface.drawText("JAVA CANVAS  |  "+w+" × "+h,w*0.04f,h*0.08f,paint);
            double total=0,max=0;for(int i=0;i<count;i++){double ms=intervals[i]/1_000_000d;total+=ms;max=Math.max(max,ms);}
            String timing=count==0?"Frame callbacks: waiting":String.format(Locale.US,"Callback interval avg %.1f ms, max %.1f ms (%d)",total/count,max,count);
            surface.drawText(timing,w*0.04f,h*0.92f,paint);
            surface.drawText(String.format(Locale.US,"Touch %d  |  Axis %.2f %.2f  |  %s",touches,axisX,axisY,lastKey),w*0.04f,h*0.98f,paint);
        }
        @Override protected void onDraw(Canvas c){
            super.onDraw(c);c.drawColor(Color.BLACK);
            if(buffer==null){paint.setColor(FG);paint.setTextSize(dp(14));c.drawText("Buffer unavailable",dp(10),dp(25),paint);return;}
            geometry();
            float scale=Math.min(getWidth()/(float)buffer.getWidth(),getHeight()/(float)buffer.getHeight());
            float w=buffer.getWidth()*scale,h=buffer.getHeight()*scale;
            dst.set((getWidth()-w)/2,(getHeight()-h)/2,(getWidth()+w)/2,(getHeight()+h)/2);
            paint.setFilterBitmap(true);paint.setColor(Color.WHITE);c.drawBitmap(buffer,null,dst,paint);
            if(!bufferError.isEmpty()){paint.setColor(FG);paint.setTextSize(dp(14));c.drawText(bufferError,dp(10),dp(25),paint);}
        }
        @Override public boolean onTouchEvent(MotionEvent e){
            switch(e.getActionMasked()){
                case MotionEvent.ACTION_UP: case MotionEvent.ACTION_CANCEL:
                    touches=0;getParent().requestDisallowInterceptTouchEvent(false);performClick();return true;
                case MotionEvent.ACTION_DOWN: getParent().requestDisallowInterceptTouchEvent(true);break;
                default: break;
            }
            touches=0;
            for(int i=0;i<e.getPointerCount()&&touches<10;i++){
                if(e.getActionMasked()==MotionEvent.ACTION_POINTER_UP&&i==e.getActionIndex())continue;
                if(dst.width()<=0||dst.height()<=0)continue;
                touchX[touches]=Math.max(0,Math.min(1,(e.getX(i)-dst.left)/dst.width()));
                touchY[touches]=Math.max(0,Math.min(1,(e.getY(i)-dst.top)/dst.height()));touches++;
            }
            return true;
        }
        @Override public boolean performClick(){super.performClick();return true;}
    }
}