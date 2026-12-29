package org.dot.ps2kit;

import android.app.Activity;
import android.content.Intent;
import android.content.UriPermission;
import android.provider.DocumentsContract;
import android.widget.EditText;
import android.text.InputType;
import java.util.ArrayList;
import java.util.List;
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
import android.os.SystemClock;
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
    private static final int PICK_TREE=2045;
    private static final int[] HEIGHT={480,540,720,1080};
    private static final int[] WIDTH={854,960,1280,1920};
    private static final int BG=Color.rgb(20,28,40), FG=Color.rgb(233,239,245), ACCENT=Color.rgb(53,202,181);
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final ExecutorService profileWorker=Executors.newSingleThreadExecutor();
    private final Handler ui=new Handler(Looper.getMainLooper());
    private TextView report, metadata, storageStatus, saveStatus;
    private Spinner gamePicker, savePicker, psuPicker;
    private EditText slotInput, expectedInput, backupInput, psuRootInput;
    private Button profileStart, profileCancel;
    private TextView profileStatus;
    private SharedTree sharedTree;
    private AndroidSaveStore saveStore;
    private boolean storageBusy;
    private final List<Button> storageButtons=new ArrayList<>();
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
        layout.addView(label("Profile: keep this Canvas mostly visible and the app in foreground for 15 minutes. Reports callback/draw arrival intervals and CPU-side draw elapsed time, not GPU/presentation or PS2-game FPS.",14));
        LinearLayout profileButtons=new LinearLayout(this);profileButtons.setOrientation(LinearLayout.HORIZONTAL);
        profileStart=new Button(this);profileStart.setText("Start 15 min");
        profileCancel=new Button(this);profileCancel.setText("Cancel profile");profileCancel.setEnabled(false);
        profileButtons.addView(profileStart,new LinearLayout.LayoutParams(0,-2,1));
        profileButtons.addView(profileCancel,new LinearLayout.LayoutParams(0,-2,1));
        layout.addView(profileButtons);
        profileStatus=label("Profile not run; no device performance claim.",14);profileStatus.setTextIsSelectable(true);
        layout.addView(profileStatus);
        profileStart.setOnClickListener(v->diagnostic.beginProfile());
        profileCancel.setOnClickListener(v->diagnostic.finishProfile("cancelled","Cancelled by user"));
        quality.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            @Override public void onItemSelected(AdapterView<?> parent,View view,int pos,long id){diagnostic.resize(pos);}
            @Override public void onNothingSelected(AdapterView<?> parent){}
        });
        layout.addView(label("Shared storage",20));
        layout.addView(label("Internal storage / gt4-native / game and savegame. Create or select the gt4-native folder using the Android folder picker. Only that folder is authorized; no root or Android/data access.",14));
        addStorageButton(layout,"Choose gt4-native folder",()->chooseTree());
        addStorageButton(layout,"Refresh folder listings",()->loadFolder(null,0,false));
        storageStatus=label("No shared folder selected.",14);layout.addView(storageStatus);
        layout.addView(label("Game input (read-only)",20));
        gamePicker=new Spinner(this);layout.addView(gamePicker);
        addStorageButton(layout,"Inspect selected game file",()->inspectGame());
        metadata=label("No file selected. No ISO execution or retail game compatibility claim.",14);layout.addView(metadata);
        layout.addView(label("Save slots",20));
        layout.addView(label("Select a save directory inside savegame. Imported data uses app-private slots. Game ID is your expected identity, not a proof of completion or a game-specific checksum.",14));
        savePicker=new Spinner(this);layout.addView(savePicker);
        layout.addView(label("PSU files directly inside savegame",13));
        psuPicker=new Spinner(this);layout.addView(psuPicker);
        slotInput=input(layout,"Slot ID","slot1");
        expectedInput=input(layout,"Expected saved-game ID","SCUS-97328");
        backupInput=input(layout,"Backup UUID","");
        psuRootInput=input(layout,"PSU export root name (explicit, not inferred)","");
        layout.addView(label("Restricted PSU payload import/export; export normalizes container metadata. A successful parse/roundtrip does not prove in-game progress, checksum, or compatibility.",14));
        saveStatus=label("No operation performed.",14);saveStatus.setTextIsSelectable(true);layout.addView(saveStatus);
        addStorageButton(layout,"Import selected save folder",()->{
            SharedTree.Entry source=selected(savePicker);
            if(source==null){saveStatus.setText("Select a save directory first.");return;}
            final String slot=slotInput.getText().toString(),expected=expectedInput.getText().toString();
            performSave(()->saveStore().importSave(source.uri,slot,expected),false);
        });
        addStorageButton(layout,"Export slot to savegame folder",()->{
            if(sharedTree==null){saveStatus.setText("Authorize gt4-native first.");return;}
            final Uri destination=sharedTree.savegame();final String slot=slotInput.getText().toString();
            performSave(()->saveStore().exportSave(slot,destination),false);
        });
        addStorageButton(layout,"Import selected PSU file",()->{
            SharedTree.Entry source=selected(psuPicker);
            if(source==null){saveStatus.setText("Select a .psu file first.");return;}
            final String slot=slotInput.getText().toString(),expected=expectedInput.getText().toString();
            performSave(()->saveStore().importPsu(source.uri,slot,expected),false);
        });
        addStorageButton(layout,"Export slot as PSU",()->{
            if(sharedTree==null){saveStatus.setText("Authorize gt4-native first.");return;}
            final String slot=slotInput.getText().toString(),rootName=psuRootInput.getText().toString();
            final Uri destination=sharedTree.savegame();
            performSave(()->saveStore().exportPsu(slot,destination,rootName),false);
        });
        addStorageButton(layout,"Inspect slot",()->{
            final String slot=slotInput.getText().toString();performSave(()->saveStore().current(slot),false);
        });
        addStorageButton(layout,"Create backup",()->{
            final String slot=slotInput.getText().toString();performSave(()->saveStore().backup(slot),true);
        });
        addStorageButton(layout,"Restore selected backup UUID",()->{
            final String slot=slotInput.getText().toString(),backup=backupInput.getText().toString();
            new android.app.AlertDialog.Builder(this).setTitle("Restore backup").setMessage("Replace the current slot pointer with the verified backup "+backup+"? Source files are not changed.")
                .setNegativeButton("Cancel",null).setPositiveButton("Restore",(d,w)->performSave(()->saveStore().restore(slot,backup),false)).show();
        });
        addStorageButton(layout,"Create synthetic TEST-00001 fixture slot",()->performSave(()->saveStore().createFixture("fixture"),false));
        addStorageButton(layout,"Run isolated synthetic save self-test",()->performSave(()->saveStore().selfTest(),false));
        String saved= getPreferences(MODE_PRIVATE).getString("shared-tree",null);
        if(saved!=null){
            Uri previous=Uri.parse(saved);
            if(SharedTree.isExpected(previous))loadFolder(previous,0,false);
            else{
                getPreferences(MODE_PRIVATE).edit().remove("shared-tree").apply();
                storageStatus.setText("Stored folder differs from gt4-native. Select gt4-native; previous folder not accessed.");
            }
        }
    }
    private Button addStorageButton(LinearLayout layout,String title,Runnable action){
        Button b=new Button(this);b.setText(title);b.setOnClickListener(v->{
            if(!storageBusy){
                if(diagnostic!=null&&diagnostic.profile!=null)diagnostic.finishProfile("interrupted","Storage operation requested");
                action.run();
            }
        });layout.addView(b);storageButtons.add(b);return b;
    }
    private EditText input(LinearLayout layout,String title,String initial){
        layout.addView(label(title,13));EditText field=new EditText(this);
        field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);field.setSingleLine();field.setText(initial);layout.addView(field);return field;
    }
    private void setStorageBusy(boolean busy){
        storageBusy=busy;for(Button b:storageButtons)b.setEnabled(!busy);
    }
    private SharedTree.Entry selected(Spinner s){
        Object item=s.getSelectedItem();return item instanceof SharedTree.Entry?(SharedTree.Entry)item:null;
    }
    private void replaceItems(Spinner s,List<SharedTree.Entry> items){
        ArrayAdapter<SharedTree.Entry> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,items);s.setAdapter(a);
    }
    private void chooseTree(){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION|
            Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION|Intent.FLAG_GRANT_PREFIX_URI_PERMISSION);
        i.putExtra(DocumentsContract.EXTRA_INITIAL_URI,SharedTree.hint());
        try{startActivityForResult(i,PICK_TREE);}catch(Exception e){storageStatus.setText("FAIL - folder picker unavailable: "+e);}
    }
    private boolean persistedReadWrite(Uri uri){
        for(UriPermission p:getContentResolver().getPersistedUriPermissions())
            if(uri.equals(p.getUri())&&p.isReadPermission()&&p.isWritePermission())return true;
        return false;
    }
    private void loadFolder(Uri chosen,int returnedFlags,boolean newlySelected){
        if(storageBusy)return;
        final Uri tree=chosen==null?(sharedTree==null?null:sharedTree.tree()):chosen;
        if(tree==null){storageStatus.setText("Choose gt4-native first.");return;}
        setStorageBusy(true);storageStatus.setText("Checking selected folder and its two child directories.");
        worker.execute(()->{
            SharedTree candidate=null;List<SharedTree.Entry> games=new ArrayList<>(),saves=new ArrayList<>(),psus=new ArrayList<>();
            String result;boolean acquired=false;
            try{
                if(!SharedTree.isExpected(tree))throw new IOException("Only the internal shared gt4-native folder may be selected");
                if(newlySelected&&!persistedReadWrite(tree)){
                    int grants=returnedFlags&(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                    if(grants!=(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION))throw new SecurityException("Read and write tree permissions required");
                    getContentResolver().takePersistableUriPermission(tree,grants);acquired=true;
                }
                if(!persistedReadWrite(tree))throw new SecurityException("Persistent folder grant unavailable; select gt4-native again");
                SharedTree t=new SharedTree(this,tree);
                for(SharedTree.Entry e:t.list(t.game()))if(!DocumentsContract.Document.MIME_TYPE_DIR.equals(e.mime))games.add(e);
                for(SharedTree.Entry e:t.list(t.savegame())){
                    if(DocumentsContract.Document.MIME_TYPE_DIR.equals(e.mime))saves.add(e);
                    else if(e.name.toLowerCase(Locale.ROOT).endsWith(".psu"))psus.add(e);
                }
                candidate=t;
                result="FOLDER READY: gt4-native / game ("+games.size()+" files), savegame ("+saves.size()+" directories, "+psus.size()+" PSU files). Refresh after adding files.";
            }catch(Exception e){
                if(acquired){try{getContentResolver().releasePersistableUriPermission(tree,Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);}catch(Exception ignored){}}
                result="FAIL - folder access: "+e;
            }
            final SharedTree valid=candidate;final String message=result;
            ui.post(()->{if(!ended){
                if(valid!=null){sharedTree=valid;getPreferences(MODE_PRIVATE).edit().putString("shared-tree",valid.tree().toString()).apply();replaceItems(gamePicker,games);replaceItems(savePicker,saves);replaceItems(psuPicker,psus);}
                else{sharedTree=null;replaceItems(gamePicker,new ArrayList<>());replaceItems(savePicker,new ArrayList<>());replaceItems(psuPicker,new ArrayList<>());}
                storageStatus.setText(message);setStorageBusy(false);
            }});
        });
    }
    private void inspectGame(){
        SharedTree.Entry e=selected(gamePicker);
        if(sharedTree==null||e==null){metadata.setText("Choose gt4-native and a game file first.");return;}
        setStorageBusy(true);metadata.setText("Checking selected game metadata and read-only access.");
        worker.execute(()->{
            String access;
            try(InputStream in=getContentResolver().openInputStream(e.uri)){
                access=in==null?"FAIL - null input stream":"OPEN OK - "+(in.read()==-1?"empty stream":"one byte readable");
            }catch(Exception problem){access="FAIL - "+problem;}
            final String message="Metadata only: "+e.name+"\nSize (bytes): "+(e.size<0?"unknown":e.size)+"\nMIME: "+e.mime+"\n"+access+"\nNo data copied or changed; serial and compatibility not verified.";
            ui.post(()->{if(!ended){metadata.setText(message);setStorageBusy(false);}});
        });
    }
    private interface SaveOperation {String run() throws Exception;}
    private AndroidSaveStore saveStore() throws Exception{
        if(saveStore==null)saveStore=new AndroidSaveStore(this);return saveStore;
    }
    private void performSave(SaveOperation operation,boolean fillBackup){
        if(storageBusy)return;
        setStorageBusy(true);saveStatus.setText("RUNNING - save operation");
        worker.execute(()->{
            String outcome;boolean success=false;
            try{outcome=operation.run();if(outcome==null||outcome.isEmpty())throw new IOException("Empty save result");success=true;}
            catch(Exception e){outcome="FAIL - "+e;}
            final String result=outcome;final boolean ok=success;
            ui.post(()->{if(!ended){saveStatus.setText(result);if(ok&&fillBackup)backupInput.setText(result);setStorageBusy(false);}});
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
        return saveVerifiedJson(f,value,"FIXTURE_REPORT_SAVED");
    }
    private static String saveVerifiedJson(AtomicFile f,String value,String event) throws IOException, JSONException, NoSuchAlgorithmException{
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
        Log.i("PS2Kit",event+" bytes="+observed+" sha256="+digest);
        return "Report saved and verified: "+observed+" bytes, SHA-256 "+digest+"\n";
    }
    private void runNative(){
        if(diagnostic!=null&&diagnostic.profile!=null)diagnostic.finishProfile("interrupted","Native fixture execution requested");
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
        if(request!=PICK_TREE||result!=RESULT_OK||data==null||data.getData()==null)return;
        loadFolder(data.getData(),data.getFlags(),true);
    }
    @Override protected void onResume(){super.onResume();if(diagnostic!=null)diagnostic.start();}
    @Override protected void onPause(){if(diagnostic!=null)diagnostic.stop();super.onPause();}
    @Override protected void onDestroy(){ended=true;if(diagnostic!=null)diagnostic.dispose();worker.shutdownNow();profileWorker.shutdown();super.onDestroy();}
    @Override public boolean dispatchGenericMotionEvent(MotionEvent event){
        if(diagnostic!=null&&(event.getSource()&InputDevice.SOURCE_JOYSTICK)==InputDevice.SOURCE_JOYSTICK&&event.getAction()==MotionEvent.ACTION_MOVE){
            diagnostic.axisX=axis(event,MotionEvent.AXIS_X);diagnostic.axisY=axis(event,MotionEvent.AXIS_Y);diagnostic.recordInput(event.getEventTime());return true;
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
            if(e.getAction()==KeyEvent.ACTION_DOWN||e.getAction()==KeyEvent.ACTION_UP)diagnostic.recordInput(e.getEventTime());
        }
        return super.dispatchKeyEvent(e);
    }
    private final class DiagnosticView extends View implements Choreographer.FrameCallback {
        final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        final RectF dst=new RectF();
        final Rect profileVisibleRect=new Rect();
        final long[] intervals=new long[120];
        final float[] touchX=new float[10],touchY=new float[10];
        Bitmap buffer; Canvas surface;
        int res=0,touches=0,count=0,index=0;
        long lastFrame=0, nextOverlayNs=0, nextProfileUpdateNs=0;boolean active,profileFinishing;
        DiagnosticMetrics profile;
        String overlayTiming="Frame callbacks: waiting",overlayInput="";
        final Runnable profileDeadline=()->checkProfileDeadline();
        float axisX,axisY;
        String lastKey="none",bufferError="";
        DiagnosticView(){super(MainActivity.this);setClickable(true);setFocusable(true);resize(0);}
        void resize(int value){
            if(value<0||value>=HEIGHT.length)return;
            if(buffer!=null&&res==value)return;
            if(profile!=null)finishProfile("interrupted","Resolution changed");
            Bitmap next;
            try{next=Bitmap.createBitmap(WIDTH[value],HEIGHT[value],Bitmap.Config.ARGB_8888);}
            catch(OutOfMemoryError|IllegalArgumentException e){bufferError="Buffer allocation failed: "+value;invalidate();return;}
            buffer=next;surface=new Canvas(next);res=value;bufferError="";
            // Let GC reclaim the previous bitmap; the renderer may still hold it.
            count=0;index=0;lastFrame=0;nextOverlayNs=0;invalidate();
        }
        void start(){if(active)return;active=true;lastFrame=0;count=0;index=0;nextOverlayNs=0;Choreographer.getInstance().postFrameCallback(this);}
        void stop(){
            if(profile!=null)finishProfile("interrupted","Activity paused or destroyed");
            active=false;Choreographer.getInstance().removeFrameCallback(this);lastFrame=0;touches=0;axisX=axisY=0;lastKey="none";
            ui.removeCallbacks(profileDeadline);
        }
        private boolean profileVisible(){
            if(!active||!isShown()||getWidth()<=0||getHeight()<=0||!getGlobalVisibleRect(profileVisibleRect))return false;
            long full=(long)getWidth()*getHeight(), visible=(long)profileVisibleRect.width()*profileVisibleRect.height();
            return visible>=((full+1)/2);
        }
        void beginProfile(){
            if(profile!=null||profileFinishing)return;
            if(storageBusy||!run.isEnabled()){
                profileStatus.setText("Profile not started: wait until the save/storage or native fixture operation finishes.");
                return;
            }
            if(buffer==null||!bufferError.isEmpty()||!profileVisible()){
                profileStatus.setText("Profile not started: foreground Canvas with working buffer and at least half visible required. Scroll to show the renderer.");
                return;
            }
            long now=SystemClock.elapsedRealtimeNanos();
            try{profile=new DiagnosticMetrics(now,buffer.getWidth(),buffer.getHeight());}
            catch(OutOfMemoryError|IllegalArgumentException e){profileStatus.setText("FAIL - bounded profile allocation: "+e);return;}
            profileStart.setEnabled(false);profileCancel.setEnabled(true);
            nextProfileUpdateNs=now;
            profileStatus.setText("RUNNING 0 / 900 s | Previous saved profile remains until this run is saved. Keep the Canvas visible.");
            ui.removeCallbacks(profileDeadline);ui.postDelayed(profileDeadline,DiagnosticMetrics.TARGET_NS/1_000_000L);
        }
        private void checkProfileDeadline(){
            DiagnosticMetrics running=profile;
            if(running==null)return;
            long now=SystemClock.elapsedRealtimeNanos();
            if(!profileVisible())finishProfile("interrupted","Canvas not visible or Activity inactive");
            else if(running.isDue(now))finishProfile("timer_completed","15 minute diagnostic timer elapsed");
            else ui.postDelayed(profileDeadline,Math.max(1,(running.remainingNs(now)+999_999L)/1_000_000L));
        }
        void finishProfile(String outcome,String reason){
            DiagnosticMetrics snapshot=profile;
            if(snapshot==null)return;
            long now=SystemClock.elapsedRealtimeNanos();
            snapshot.finish(now,outcome,reason);
            profile=null;profileFinishing=true;ui.removeCallbacks(profileDeadline);
            profileCancel.setEnabled(false);profileStart.setEnabled(false);
            profileStatus.setText("Finalizing "+outcome+" profile; sorting bounded samples and verifying app-private report.");
            try{
                profileWorker.execute(()->{
                    String result;
                    try{
                        String json=snapshot.toJson();
                        String summary=snapshot.summaryText();
                        String saved=saveVerifiedJson(new AtomicFile(new File(getFilesDir(),"diagnostic-profile.json")),json,"PROFILE_REPORT_SAVED");
                        result=summary+"\n"+saved;
                    }catch(Exception|LinkageError e){
                        result="FAIL - profile summary/report: "+e+"; previous saved report is not current-run evidence.";
                    }
                    final String message=result;
                    ui.post(()->{
                        profileFinishing=false;
                        if(!ended){profileStatus.setText(message);profileStart.setEnabled(true);}
                    });
                });
            }catch(RuntimeException e){
                profileFinishing=false;profileStatus.setText("FAIL - profile worker unavailable: "+e);
                if(!ended)profileStart.setEnabled(true);
            }
        }
        void recordInput(long eventUptimeMs){
            if(profile!=null&&!profile.isDue(SystemClock.elapsedRealtimeNanos()))
                profile.input(eventUptimeMs,SystemClock.uptimeMillis());
        }
        private void sampleProfileCallback(long now){
            DiagnosticMetrics running=profile;
            if(running==null)return;
            if(!profileVisible()){finishProfile("interrupted","Canvas less than half visible or Activity inactive");return;}
            if(running.isDue(now)){finishProfile("timer_completed","15 minute diagnostic timer elapsed");return;}
            running.callback(now);
            if(now>=nextProfileUpdateNs){
                nextProfileUpdateNs=now+1_000_000_000L;
                profileStatus.setText(String.format(Locale.US,"RUNNING %d / 900 s | %,d callbacks, %,d draw invocations",
                    running.elapsedNs(now)/1_000_000_000L,running.callbackCount(),running.drawCount()));
            }
        }
        void dispose(){stop();if(buffer!=null){buffer=null;surface=null;}}
        @Override public void doFrame(long time){
            if(!active)return;
            if(lastFrame>0&&time>lastFrame){intervals[index]=time-lastFrame;index=(index+1)%intervals.length;count=Math.min(count+1,intervals.length);}
            lastFrame=time;sampleProfileCallback(SystemClock.elapsedRealtimeNanos());invalidate();Choreographer.getInstance().postFrameCallback(this);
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
            // Refresh diagnostic text at most four times per second instead of formatting on every draw.
            long now=SystemClock.elapsedRealtimeNanos();
            if(now>=nextOverlayNs){
                nextOverlayNs=now+250_000_000L;
                double total=0,max=0;for(int i=0;i<count;i++){double ms=intervals[i]/1_000_000d;total+=ms;max=Math.max(max,ms);}
                overlayTiming=count==0?"Frame callbacks: waiting":String.format(Locale.US,"Callback interval avg %.1f ms, max %.1f ms (%d)",total/count,max,count);
                overlayInput=String.format(Locale.US,"Touch %d  |  Axis %.2f %.2f  |  %s",touches,axisX,axisY,lastKey);
            }
            surface.drawText(overlayTiming,w*0.04f,h*0.92f,paint);
            surface.drawText(overlayInput,w*0.04f,h*0.98f,paint);
        }
        @Override protected void onDraw(Canvas c){
            DiagnosticMetrics sampled=profile;
            long begin=sampled==null?0:SystemClock.elapsedRealtimeNanos();
            if(sampled!=null)sampled.drawStarted(begin,SystemClock.uptimeMillis());
            try{
                super.onDraw(c);c.drawColor(Color.BLACK);
                if(buffer==null){paint.setColor(FG);paint.setTextSize(dp(14));c.drawText("Buffer unavailable",dp(10),dp(25),paint);return;}
                geometry();
                float scale=Math.min(getWidth()/(float)buffer.getWidth(),getHeight()/(float)buffer.getHeight());
                float w=buffer.getWidth()*scale,h=buffer.getHeight()*scale;
                dst.set((getWidth()-w)/2,(getHeight()-h)/2,(getWidth()+w)/2,(getHeight()+h)/2);
                paint.setFilterBitmap(true);paint.setColor(Color.WHITE);c.drawBitmap(buffer,null,dst,paint);
                if(!bufferError.isEmpty()){paint.setColor(FG);paint.setTextSize(dp(14));c.drawText(bufferError,dp(10),dp(25),paint);}
            }finally{
                if(sampled!=null)sampled.drawFinished(begin,SystemClock.elapsedRealtimeNanos());
            }
        }
        @Override public boolean onTouchEvent(MotionEvent e){
            recordInput(e.getEventTime());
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