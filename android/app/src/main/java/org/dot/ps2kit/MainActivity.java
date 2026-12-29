package org.dot.ps2kit;

import android.app.Activity;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.BatteryManager;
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
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Build;
import android.view.WindowInsets;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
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
import android.widget.ProgressBar;
import android.widget.Spinner;
import android.widget.ImageView;
import android.widget.TextView;
import android.widget.AdapterView;
import java.io.InputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import android.util.AtomicFile;
import android.util.Log;
import org.json.JSONObject;
import org.json.JSONArray;
import org.json.JSONTokener;
import org.json.JSONException;
import java.util.Locale;
import java.util.UUID;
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
    private static final int CPU_PAGE=0,STORAGE_PAGE=1,SAVES_PAGE=2,RENDER_PAGE=3;
    private final LinearLayout[] pages=new LinearLayout[4];
    private final Button[] tabs=new Button[4];
    private ScrollView pageScroll;
    private TextView banner, report, reportExportStatus, hleReport, metadata, storageStatus, saveStatus;
    private ProgressBar busyIndicator;
    private int currentPage=CPU_PAGE, logicalResolution=0, targetFps=FramePacer.DEFAULT_FPS;
    private final ThermalGuard thermalGuard=new ThermalGuard(false);
    private Api29ThermalMonitor thermalMonitor;
    private TextView thermalStatus;
    private Button thermalResume;
    private boolean resumed,windowFocused,gpuMode,gpuResumed,canvasRunning;
    private boolean pickerPending,nativeBusy,hleBusy,libraryLoading=true;
    private String storageWork="";
    private LinearLayout canvasPanel,gpuPanel;
    private Button canvasModeButton,gpuModeButton;
    private TextView gpuStatus;
    private GpuDiagnosticView gpuDiagnostic;
    private Spinner gamePicker, savePicker, psuPicker;
    private EditText slotInput, expectedInput, backupInput, psuRootInput;
    private Button profileStart, profileCancel;
    private TextView profileStatus;
    private SharedTree sharedTree;
    private AndroidSaveStore saveStore;
    private boolean storageBusy;
    private final List<Button> storageButtons=new ArrayList<>();
    private Button run,exportReport,runHle;
    private DiagnosticView diagnostic;
    private volatile boolean ended=false;
    private boolean libraryLoaded;
    private String libraryError;
    private int frameX=12;
    private TextView frameStatus;
    private ImageView frameView;
    private final List<Button> frameButtons=new ArrayList<>();
    private native byte[] nativeFrame(int x);
    private Spinner partition;
    private int shardCount;
    private String lastReportName="fixture-results.json";
    private native int nativeFixtureShardCount();
    private native String nativeRunFixtureShard(int index);
    private native String nativeRunFixtures();
    private native String nativeBootDisc();
    private native String nativeBootMapped();
    private native String nativeRunHleSelfTest();

    private int dp(float value){return (int)(value*getResources().getDisplayMetrics().density+0.5f);}
    private TextView label(String text,int size){TextView v=new TextView(this);v.setTextColor(FG);v.setTextSize(size);v.setText(text);v.setPadding(0,dp(5),0,dp(5));return v;}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        // Keep the Activity's background stable before layout and while
        // returning from the external chooser's system animation.
        getWindow().setBackgroundDrawable(new ColorDrawable(BG));
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        if(getSharedPreferences("diagnostic-thermal",MODE_PRIVATE).getBoolean("paused",false))
            thermalGuard.restorePause();
        if(state!=null){
            frameX=Math.max(0,Math.min(24,state.getInt("frame-x",12)));
            int cap=state.getInt("target-fps",FramePacer.DEFAULT_FPS);
            if(FramePacer.validFps(cap))targetFps=cap;
            if(state.getBoolean("thermal-paused",false))thermalGuard.restorePause();
            currentPage=Math.max(CPU_PAGE,Math.min(RENDER_PAGE,state.getInt("page",CPU_PAGE)));
            logicalResolution=Math.max(0,Math.min(HEIGHT.length-1,state.getInt("resolution",0)));
            gpuMode=state.getBoolean("gpu-mode",false);
            pickerPending=state.getBoolean("picker-pending",false);
        }
        LinearLayout shell=new LinearLayout(this);shell.setOrientation(LinearLayout.VERTICAL);
        shell.setBackgroundColor(BG);shell.setPadding(dp(12),dp(8),dp(12),dp(8));
        setContentView(shell);
        if(Build.VERSION.SDK_INT>=35){
            shell.setOnApplyWindowInsetsListener((v,insets)->{
                android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
                v.setPadding(dp(12)+bars.left,dp(8)+bars.top,dp(12)+bars.right,dp(8)+bars.bottom);
                return insets;
            });shell.requestApplyInsets();
        }
        TextView title=label("PS2 / ARM64 COMPATIBILITY LAB",20);title.setTextColor(ACCENT);shell.addView(title);
        banner=label("Starting synthetic fixture toolkit…",13);
        banner.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);shell.addView(banner);
        busyIndicator=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        busyIndicator.setIndeterminate(true);busyIndicator.setVisibility(View.INVISIBLE);
        shell.addView(busyIndicator,new LinearLayout.LayoutParams(-1,dp(4)));

        LinearLayout navigation=new LinearLayout(this);navigation.setOrientation(LinearLayout.HORIZONTAL);
        String[] names={"CPU","Storage","Saves","Render"};
        for(int i=0;i<tabs.length;i++){
            final int page=i;
            Button b=new Button(this);b.setAllCaps(false);b.setText(names[i]);b.setSingleLine(true);
            b.setTextSize(12);b.setMinWidth(0);b.setMinimumWidth(0);b.setPadding(dp(4),0,dp(4),0);
            b.setContentDescription("Open "+names[i]+" section");
            b.setOnClickListener(v->selectPage(page));
            tabs[i]=b;navigation.addView(b,new LinearLayout.LayoutParams(0,dp(48),1));
        }
        shell.addView(navigation);
        pageScroll=new ScrollView(this);pageScroll.setFillViewport(true);
        shell.addView(pageScroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout container=new LinearLayout(this);container.setOrientation(LinearLayout.VERTICAL);
        container.setBackgroundColor(BG);pageScroll.addView(container);
        for(int i=0;i<pages.length;i++){
            LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);
            page.setPadding(dp(6),dp(8),dp(6),dp(24));
            pages[i]=page;container.addView(page,new LinearLayout.LayoutParams(-1,-2));page.setVisibility(View.GONE);
        }
        buildCpuPage(pages[CPU_PAGE]);buildStoragePage(pages[STORAGE_PAGE]);
        buildSavesPage(pages[SAVES_PAGE]);buildRenderPage(pages[RENDER_PAGE]);
        updateThermalUi();selectPage(currentPage);

        // Native library preparation/report reading cannot block first layout.
        // Native and storage operations use the same serial background worker.
        worker.execute(()->{
            boolean loaded=false;String error=null;int total=0;
            try{System.loadLibrary("ps2kit");
                total=nativeFixtureShardCount();
                if(!FixtureReportSummary.validShardCount(total))throw new IllegalStateException("Invalid partition count");
                loaded=true;}
            catch(LinkageError|RuntimeException e){error=e.toString();}
            String previous=null;
            try{
                AtomicFile f=new AtomicFile(new File(getFilesDir(),"fixture-results.json"));
                if(f.getBaseFile().exists())previous="PREVIOUS SAVED REPORT (not a new run)\n"+describeReport(readReport(f));
            }catch(Exception invalid){previous="Previous report not verified: "+boundedMessage(invalid);}
            String previousHle=null;
            try{
                AtomicFile f=new AtomicFile(new File(getFilesDir(),"hle-results.json"));
                if(f.getBaseFile().exists()){
                    byte[] raw=readReport(f,HleReportSummary.MAX_BYTES);
                    previousHle="PREVIOUS SAVED HLE REPORT (not a new run)\n"+
                            HleReportSummary.parse(raw).text()+"\nSHA-256: "+hexSha256(raw);
                }
            }catch(Exception invalid){previousHle="Previous HLE report not verified: "+boundedMessage(invalid);}
            final int partitions=total;
            final boolean ready=loaded;final String why=error;final String last=previous;
            final String lastHle=previousHle;
            ui.post(()->{if(!ended){
                if(ready){
                    shardCount=partitions;
                    List<String> options=new ArrayList<>();
                    for(int i=0;i<partitions;i++)options.add("Partition "+(i+1)+" of "+partitions);
                    if(FixtureReportSummary.legacyAvailable(partitions))options.add("Full report (legacy)");
                    partition.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,options));
                    int selected=state==null?0:state.getInt("partition",0);
                    if(selected>=0&&selected<options.size())partition.setSelection(selected);
                }
                libraryLoaded=ready;libraryError=why;libraryLoading=false;
                report.setText(last!=null?last:(ready?"READY - native library loaded; fixtures not run.":"FAIL - native library unavailable: "+why));
                hleReport.setText(lastHle!=null?lastHle:(ready?"READY - HLE self-test not run.":"FAIL - native library unavailable."));
                updateControls();
            }});
        });
        if(pickerPending)storageStatus.setText("Returning from Android folder picker…");
        else restoreStoredFolder();
        updateControls();
    }
    private void buildCpuPage(LinearLayout layout){
        layout.addView(label("AOT CPU test",21));
        layout.addView(label("Authored synthetic fixtures only. Not GT4, not a playable PS2 runtime. App results need independent expected-state verification.",14));
        layout.addView(label("One test at a time. Battery limit 45 C. Continuous rendering pauses at SEVERE.",13));
        Button boot=new Button(this);
        boot.setText("Boot synthetic disc");
        boot.setOnClickListener(v->runNative(true));
        frameButtons.add(boot);
        layout.addView(boot);
        Button mapped=new Button(this);
        mapped.setText("Boot mapped ELF");
        mapped.setOnClickListener(v->runNative(true,true));
        frameButtons.add(mapped);
        layout.addView(mapped);
        partition=new Spinner(this);partition.setContentDescription("Fixture partition");layout.addView(partition);
        run=new Button(this);run.setText("Run native fixtures");layout.addView(run);run.setOnClickListener(v->runNative(false));run.setEnabled(false);
        buildFramePanel(layout);
        report=label("Preparing native library in background.",14);
        report.setTextIsSelectable(true);report.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);layout.addView(report);
        exportReport=new Button(this);exportReport.setText("Export last raw report (JSON)");layout.addView(exportReport);
        exportReport.setOnClickListener(v->exportLastReport());
        reportExportStatus=label("Raw fixture JSON stays app-private unless you explicitly export it to the selected savegame directory.",13);
        layout.addView(reportExportStatus);
        layout.addView(label("Synthetic HLE service self-test",20));
        layout.addView(label("Authored service fixtures only; no BIOS, retail code or PS2 syscall execution.",14));
        runHle=new Button(this);runHle.setText("Run synthetic HLE self-test");layout.addView(runHle);
        runHle.setEnabled(false);runHle.setOnClickListener(v->runHleSelfTest());
        hleReport=label("Preparing native library in background.",14);
        hleReport.setTextIsSelectable(true);hleReport.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        layout.addView(hleReport);
    }
    private void buildFramePanel(LinearLayout layout){
        layout.addView(label("AOT input demo  -  32 x 20 software pixels",16));
        LinearLayout controls=new LinearLayout(this);
        layout.addView(controls);
        for(String action:new String[]{"Left","Draw","Right","Save","Load"}){
            Button button=new Button(this);
            button.setText(action);button.setTextSize(12);button.setAllCaps(false);
            button.setPadding(0,0,0,0);
            button.setContentDescription("Frame "+action);
            button.setOnClickListener(v->runFrame(action));
            controls.addView(button,new LinearLayout.LayoutParams(0,dp(48),1));
            frameButtons.add(button);
        }
        frameView=new ImageView(this);
        frameView.setVisibility(View.GONE);
        frameView.setContentDescription("Synthetic framebuffer");
        layout.addView(frameView,new LinearLayout.LayoutParams(-1,dp(160)));
        frameStatus=label("Draw a frame or move the triangle. Save uses one private demo slot.",13);
        layout.addView(frameStatus);
    }
    private void runFrame(String action){
        if(operationBusy()||!libraryLoaded||!safeForTest(frameStatus))return;
        final int delta="Left".equals(action)?-1:"Right".equals(action)?1:0;
        final int requested=Math.max(0,Math.min(24,frameX+delta));
        nativeBusy=true;updateControls();
        worker.execute(()->{
            try{
                AtomicFile slot=new AtomicFile(new File(getFilesDir(),"demo-frame-v1.dat"));
                byte[] previous="Load".equals(action)?readReport(slot,FrameSlot.SIZE):null;
                int axis=previous==null?requested:FrameSlot.decode(previous);
                byte[] raw=nativeFrame(axis);
                byte[] encoded=FrameSlot.encode(axis,raw);
                if(previous!=null&&!MessageDigest.isEqual(previous,encoded))
                    throw new IOException("Replayed pixels differ from saved frame");
                if("Save".equals(action)){
                    FileOutputStream stream=slot.startWrite();
                    try{
                        stream.write(encoded);
                        slot.finishWrite(stream);
                    }catch(IOException|RuntimeException error){slot.failWrite(stream);throw error;}
                    if(!MessageDigest.isEqual(encoded,readReport(slot,FrameSlot.SIZE)))
                        throw new IOException("Demo slot readback mismatch");
                }
                int[] colors=new int[640];
                for(int i=0;i<colors.length;i++){
                    int k=4*i;
                    colors[i]=Color.argb(raw[k+3]&255,raw[k]&255,raw[k+1]&255,raw[k+2]&255);
                }
                Bitmap bitmap=Bitmap.createBitmap(colors,32,20,Bitmap.Config.ARGB_8888);
                String digest=hexSha256(raw);
                String result=action+"  -  x = "+axis+"  -  RGBA SHA-256 "+digest;
                Log.i("PS2Kit","FRAME_DONE action="+action+" x="+axis+" sha256="+digest);
                ui.post(()->{if(!ended){
                    frameX=axis;
                    android.graphics.drawable.BitmapDrawable image=
                            new android.graphics.drawable.BitmapDrawable(getResources(),bitmap);
                    image.setFilterBitmap(false);
                    frameView.setImageDrawable(image);frameView.setVisibility(View.VISIBLE);
                    frameStatus.setText(result);nativeBusy=false;updateControls();
                }});
            }catch(Exception|LinkageError e){
                String error="Frame failed. "+boundedMessage(e);
                ui.post(()->{if(!ended){frameStatus.setText(error);nativeBusy=false;updateControls();}});
            }
        });
    }
    private void buildStoragePage(LinearLayout layout){
        layout.addView(label("Shared storage",21));
        layout.addView(label("Internal storage / gt4-native / game and savegame. Choose that exact folder using Android's folder picker. No root or Android/data access.",14));
        addStorageButton(layout,"Choose gt4-native folder",()->chooseTree());
        addStorageButton(layout,"Refresh folder listings",()->loadFolder(null,0,false));
        storageStatus=label("No shared folder selected.",14);storageStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);layout.addView(storageStatus);
        layout.addView(label("Game input (read-only)",20));
        gamePicker=new Spinner(this);layout.addView(gamePicker);
        addStorageButton(layout,"Inspect selected game file",()->inspectGame());
        metadata=label("No file selected. No ISO execution or retail game compatibility claim.",14);layout.addView(metadata);
    }
    private void buildSavesPage(LinearLayout layout){
        layout.addView(label("Save verification",21));
        layout.addView(label("Run authored data checks before importing personal saves. These synthetic checks do not prove a real GT4 save or in-game completion.",14));
        saveStatus=label("No operation performed.",14);saveStatus.setTextIsSelectable(true);
        saveStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);layout.addView(saveStatus);
        addStorageButton(layout,"Run isolated synthetic save self-test",()->performSave(()->saveStore().selfTest(),false));
        addStorageButton(layout,"Run synthetic external SAF roundtrip",()->{
            if(sharedTree==null){saveStatus.setText("Authorize gt4-native in Storage first.");return;}
            final Uri destination=sharedTree.savegame();
            performSave(()->saveStore().externalSyntheticRoundtrip(destination),false,true);
        });
        layout.addView(label("Manual save slots",20));
        layout.addView(label("Select one source only; imported data uses app-private slots. Expected game ID is not a game-specific checksum or proof of completion.",14));
        layout.addView(label("Save directories inside savegame",13));savePicker=new Spinner(this);layout.addView(savePicker);
        layout.addView(label("PSU files directly inside savegame",13));psuPicker=new Spinner(this);layout.addView(psuPicker);
        slotInput=input(layout,"Slot ID","slot1");
        expectedInput=input(layout,"Expected saved-game ID","SCUS-97328");
        addStorageButton(layout,"Import selected save folder",()->{
            SharedTree.Entry source=selected(savePicker);
            if(source==null){saveStatus.setText("Select a save directory first.");return;}
            final String slot=slotInput.getText().toString(),expected=expectedInput.getText().toString();
            performSave(()->saveStore().importSave(source.uri,slot,expected),false);
        });
        addStorageButton(layout,"Import selected PSU file",()->{
            SharedTree.Entry source=selected(psuPicker);
            if(source==null){saveStatus.setText("Select a .psu file first.");return;}
            final String slot=slotInput.getText().toString(),expected=expectedInput.getText().toString();
            performSave(()->saveStore().importPsu(source.uri,slot,expected),false);
        });
        addStorageButton(layout,"Inspect slot",()->{
            final String slot=slotInput.getText().toString();performSave(()->saveStore().current(slot),false);
        });
        layout.addView(label("Backup and restore",18));
        backupInput=input(layout,"Backup UUID","");
        addStorageButton(layout,"Create backup",()->{
            final String slot=slotInput.getText().toString();performSave(()->saveStore().backup(slot),true);
        });
        addStorageButton(layout,"Restore selected backup UUID",()->{
            final String slot=slotInput.getText().toString(),backup=backupInput.getText().toString();
            new android.app.AlertDialog.Builder(this).setTitle("Restore backup").setMessage("Replace the current slot pointer with the verified backup "+backup+"? Source files are not changed.")
                .setNegativeButton("Cancel",null).setPositiveButton("Restore",(d,w)->performSave(()->saveStore().restore(slot,backup),false)).show();
        });
        layout.addView(label("Export",18));
        addStorageButton(layout,"Export slot to savegame folder",()->{
            if(sharedTree==null){saveStatus.setText("Authorize gt4-native first.");return;}
            final Uri destination=sharedTree.savegame();final String slot=slotInput.getText().toString();
            performSave(()->saveStore().exportSave(slot,destination),false,true);
        });
        psuRootInput=input(layout,"PSU export root name (explicit, not inferred)","");
        layout.addView(label("Restricted PSU export normalizes container metadata. Payload verification is not a guarantee of retail game compatibility.",14));
        addStorageButton(layout,"Export slot as PSU",()->{
            if(sharedTree==null){saveStatus.setText("Authorize gt4-native first.");return;}
            final String slot=slotInput.getText().toString(),rootName=psuRootInput.getText().toString();
            final Uri destination=sharedTree.savegame();
            performSave(()->saveStore().exportPsu(slot,destination,rootName),false,true);
        });
        addStorageButton(layout,"Create synthetic TEST-00001 fixture slot",()->performSave(()->saveStore().createFixture("fixture"),false));
    }
    private void buildRenderPage(LinearLayout layout){
        layout.addView(label("Independent renderer diagnostics",21));
        layout.addView(label("These renderers draw original synthetic diagnostics only; neither is PS2 Graphics Synthesizer or a retail game.",14));
        thermalStatus=label("Thermal status: waiting for Android.",13);
        thermalStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        layout.addView(thermalStatus);
        thermalResume=new Button(this);thermalResume.setAllCaps(false);
        thermalResume.setText("Resume diagnostics after cooling");
        thermalResume.setOnClickListener(v->manualThermalResume());
        layout.addView(thermalResume);thermalResume.setVisibility(View.GONE);
        LinearLayout modes=new LinearLayout(this);modes.setOrientation(LinearLayout.HORIZONTAL);
        canvasModeButton=new Button(this);canvasModeButton.setText("Java Canvas");
        gpuModeButton=new Button(this);gpuModeButton.setText("GLES diagnostic");
        modes.addView(canvasModeButton,new LinearLayout.LayoutParams(0,-2,1));
        modes.addView(gpuModeButton,new LinearLayout.LayoutParams(0,-2,1));layout.addView(modes);
        canvasModeButton.setOnClickListener(v->chooseRenderer(false));
        gpuModeButton.setOnClickListener(v->chooseRenderer(true));
        Spinner frameCap=new Spinner(this);
        ArrayAdapter<String> capAdapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,
                new String[]{"30 FPS cap (default)","60 FPS cap"});
        frameCap.setAdapter(capAdapter);frameCap.setSelection(targetFps==60?1:0);
        frameCap.setContentDescription("Diagnostic frame cap");layout.addView(frameCap);
        frameCap.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            @Override public void onItemSelected(AdapterView<?> parent,View view,int pos,long id){
                if(pos==0||pos==1)setFrameCap(pos==1?60:30);
            }
            @Override public void onNothingSelected(AdapterView<?> parent){}
        });
        Spinner quality=new Spinner(this);
        ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"854 x 480","960 x 540","1280 x 720","1920 x 1080"});
        quality.setAdapter(adapter);quality.setSelection(logicalResolution);layout.addView(quality);
        quality.setContentDescription("Diagnostic logical resolution");
        quality.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            @Override public void onItemSelected(AdapterView<?> parent,View view,int pos,long id){
                if(pos<0||pos>=HEIGHT.length)return;
                logicalResolution=pos;
                if(diagnostic!=null&&!gpuMode&&currentPage==RENDER_PAGE&&canvasRunning)diagnostic.resize(pos);
                if(gpuDiagnostic!=null&&gpuMode&&gpuResumed)gpuDiagnostic.setLogicalHeight(HEIGHT[pos]);
            }
            @Override public void onNothingSelected(AdapterView<?> parent){}
        });
        canvasPanel=new LinearLayout(this);canvasPanel.setOrientation(LinearLayout.VERTICAL);layout.addView(canvasPanel);
        canvasPanel.addView(label("Canvas logical buffer and touch/gamepad diagnostic.",14));
        diagnostic=new DiagnosticView();diagnostic.setTargetFps(targetFps);
        canvasPanel.addView(diagnostic,new LinearLayout.LayoutParams(-1,dp(285)));
        canvasPanel.addView(label("Profile: keep the Canvas mostly visible and app in foreground for 15 minutes. Paced callback/draw arrivals and CPU elapsed work, not GPU timing or presentation FPS. A thermal pause interrupts the profile.",13));
        LinearLayout profileButtons=new LinearLayout(this);profileButtons.setOrientation(LinearLayout.HORIZONTAL);
        profileStart=new Button(this);profileStart.setText("Start 15 min");
        profileCancel=new Button(this);profileCancel.setText("Cancel profile");profileCancel.setEnabled(false);
        profileButtons.addView(profileStart,new LinearLayout.LayoutParams(0,-2,1));
        profileButtons.addView(profileCancel,new LinearLayout.LayoutParams(0,-2,1));canvasPanel.addView(profileButtons);
        profileStatus=label("Profile not run; no device performance claim.",14);profileStatus.setTextIsSelectable(true);canvasPanel.addView(profileStatus);
        profileStart.setOnClickListener(v->diagnostic.beginProfile());
        profileCancel.setOnClickListener(v->diagnostic.finishProfile("cancelled","Cancelled by user"));
        gpuPanel=new LinearLayout(this);gpuPanel.setOrientation(LinearLayout.VERTICAL);layout.addView(gpuPanel);
        gpuPanel.addView(label("GLES offscreen logical buffer and blit. Actual API/renderer information and CPU submission timing; no gameplay or presentation FPS claim.",14));
        gpuStatus=label("GLES context not yet created.",13);gpuStatus.setTextIsSelectable(true);gpuPanel.addView(gpuStatus);
        canvasPanel.setVisibility(gpuMode?View.GONE:View.VISIBLE);
        gpuPanel.setVisibility(gpuMode?View.VISIBLE:View.GONE);
        updateModeButtons();
    }
    private void selectPage(int index){
        if(index<CPU_PAGE||index>RENDER_PAGE)return;
        if(currentPage==RENDER_PAGE&&index!=RENDER_PAGE&&diagnostic!=null&&diagnostic.profile!=null)
            diagnostic.finishProfile("interrupted","Renderer section left");
        if(currentPage==RENDER_PAGE&&index!=RENDER_PAGE)stopRenderers();
        currentPage=index;
        for(int i=0;i<pages.length;i++){
            boolean selected=i==index;
            pages[i].setVisibility(selected?View.VISIBLE:View.GONE);
            tabs[i].setSelected(selected);tabs[i].setAlpha(selected?1f:.68f);
        }
        final int opened=index;
        pageScroll.post(()->{if(!ended&&currentPage==opened)pageScroll.scrollTo(0,0);});
        syncRenderState();
    }
    private void chooseRenderer(boolean useGpu){
        if(gpuMode==useGpu)return;
        if(useGpu&&diagnostic!=null&&diagnostic.profile!=null)diagnostic.finishProfile("interrupted","Renderer changed");
        // Pause the old renderer before making the new view visible.
        stopRenderers();
        gpuMode=useGpu;canvasPanel.setVisibility(useGpu?View.GONE:View.VISIBLE);
        gpuPanel.setVisibility(useGpu?View.VISIBLE:View.GONE);
        updateModeButtons();syncRenderState();
    }
    private void updateModeButtons(){
        canvasModeButton.setSelected(!gpuMode);canvasModeButton.setAlpha(gpuMode?.68f:1f);
        gpuModeButton.setSelected(gpuMode);gpuModeButton.setAlpha(gpuMode?1f:.68f);
    }
    private void setFrameCap(int fps){
        if(!FramePacer.validFps(fps)||targetFps==fps)return;
        targetFps=fps;
        if(diagnostic!=null)diagnostic.setTargetFps(fps);
        if(gpuDiagnostic!=null)gpuDiagnostic.setTargetFps(fps);
    }
    private void storeThermalPause(){
        getSharedPreferences("diagnostic-thermal",MODE_PRIVATE).edit()
                .putBoolean("paused",thermalGuard.paused()).apply();
    }
    private void updateThermalUi(){
        if(thermalStatus==null||thermalResume==null)return;
        String text="Thermal status: "+thermalGuard.statusName()+". ";
        if(thermalGuard.paused()){
            text+="Rendering paused. "+(thermalGuard.mayResume()
                    ?"Below SEVERE; manually resume when ready."
                    :"Wait until Android reports below SEVERE. No automatic restart.");
        }else if(thermalGuard.status()==ThermalGuard.UNKNOWN){
            text+="Thermal monitoring unavailable; use low cap and stop if device heats up.";
        }else text+="SEVERE or worse stops diagnostics.";
        if(!text.contentEquals(thermalStatus.getText()))thermalStatus.setText(text);
        thermalResume.setVisibility(thermalGuard.paused()?View.VISIBLE:View.GONE);
        thermalResume.setEnabled(resumed&&thermalGuard.mayResume());
        if(profileStart!=null&&diagnostic!=null&&diagnostic.profile==null&&!diagnostic.profileFinishing)
            profileStart.setEnabled(thermalGuard.mayRender());
    }
    private void thermalChanged(int status){
        if(ended)return;
        boolean wasPaused=thermalGuard.paused();
        thermalGuard.update(status);
        if(thermalGuard.paused()){
            if(diagnostic!=null&&diagnostic.profile!=null)
                diagnostic.finishProfile("interrupted","Thermal guard: Android status "+thermalGuard.statusName());
            stopRenderers();
        }
        if(wasPaused!=thermalGuard.paused())storeThermalPause();
        updateThermalUi();syncRenderState();
    }
    private void manualThermalResume(){
        if(!resumed||thermalMonitor==null)return;
        // Read the current OS status again at the user's action. An old
        // below-SEVERE callback or unavailable status cannot clear the latch.
        thermalChanged(thermalMonitor.current());
        if(!thermalGuard.resume())return;
        storeThermalPause();updateThermalUi();syncRenderState();
    }
    private void startThermalMonitor(){
        if(Build.VERSION.SDK_INT<29){thermalChanged(ThermalGuard.UNKNOWN);return;}
        try{
            PowerManager manager=(PowerManager)getSystemService(POWER_SERVICE);
            if(manager==null){thermalChanged(ThermalGuard.UNKNOWN);return;}
            Api29ThermalMonitor next=new Api29ThermalMonitor(manager);
            thermalMonitor=next;
            // A synchronous read before registering the listener prevents a
            // render from briefly starting on an already-hot device.
            int initial=next.current();
            thermalGuard.update(initial);
            if(thermalGuard.paused())storeThermalPause();
            next.start();thermalChanged(next.current());
        }catch(RuntimeException|LinkageError unavailable){
            stopThermalMonitor();thermalChanged(ThermalGuard.UNKNOWN);
        }
    }
    private void stopThermalMonitor(){
        Api29ThermalMonitor prior=thermalMonitor;thermalMonitor=null;
        if(prior!=null)prior.stop();
    }
    // Class only instantiated on API 29+. Keep API-specific symbols out of
    // the ordinary API 28 lifecycle path.
    private final class Api29ThermalMonitor{
        final PowerManager manager;
        final PowerManager.OnThermalStatusChangedListener listener;
        boolean registered;
        Api29ThermalMonitor(PowerManager value){
            manager=value;listener=status->{if(resumed&&!ended&&thermalMonitor==this)thermalChanged(status);};
        }
        int current(){
            try{return manager.getCurrentThermalStatus();}
            catch(RuntimeException|LinkageError unavailable){return ThermalGuard.UNKNOWN;}
        }
        void start(){
            manager.addThermalStatusListener(getMainExecutor(),listener);registered=true;
        }
        void stop(){
            if(!registered)return;
            registered=false;
            try{manager.removeThermalStatusListener(listener);}
            catch(RuntimeException|LinkageError ignored){/* no app sensor state exposed */}
        }
    }
    private void syncRenderState(){
        if(diagnostic==null)return;
        boolean active=resumed&&windowFocused&&currentPage==RENDER_PAGE&&!operationBusy()&&!ended&&thermalGuard.mayRender();
        if(!active||gpuMode){
            if(canvasRunning){diagnostic.stop();canvasRunning=false;}
        }else if(!canvasRunning){
            diagnostic.setTargetFps(targetFps);diagnostic.resize(logicalResolution);diagnostic.start();canvasRunning=true;
        }
        if(active&&gpuMode){
            if(gpuDiagnostic==null){
                try{
                    gpuDiagnostic=new GpuDiagnosticView(this,status->{if(!ended&&gpuMode&&currentPage==RENDER_PAGE&&thermalGuard.mayRender())gpuStatus.setText(status);});
                    gpuDiagnostic.setTargetFps(targetFps);gpuDiagnostic.setLogicalHeight(HEIGHT[logicalResolution]);
                    gpuPanel.addView(gpuDiagnostic,1,new LinearLayout.LayoutParams(-1,dp(285)));
                }catch(RuntimeException|LinkageError e){
                    gpuStatus.setText("FAIL - GLES diagnostic creation: "+boundedMessage(e));
                    gpuDiagnostic=null;return;
                }
            }
            if(!gpuResumed){
                gpuDiagnostic.setTargetFps(targetFps);gpuDiagnostic.setLogicalHeight(HEIGHT[logicalResolution]);
                gpuDiagnostic.setActive(true);gpuDiagnostic.onResume();gpuResumed=true;
                gpuStatus.setText(gpuDiagnostic.getStatus());
            }
        }else if(gpuResumed&&gpuDiagnostic!=null){
            gpuDiagnostic.setActive(false);gpuDiagnostic.onPause();gpuResumed=false;
        }
    }
    private void stopRenderers(){
        if(canvasRunning&&diagnostic!=null){diagnostic.stop();canvasRunning=false;}
        if(gpuResumed&&gpuDiagnostic!=null){gpuDiagnostic.setActive(false);gpuDiagnostic.onPause();gpuResumed=false;}
    }
    private Button addStorageButton(LinearLayout layout,String title,Runnable action){
        Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setOnClickListener(v->{
            if(!operationBusy()){
                if(diagnostic!=null&&diagnostic.profile!=null)diagnostic.finishProfile("interrupted","Storage operation requested");
                action.run();
            }
        });layout.addView(b);storageButtons.add(b);return b;
    }
    private EditText input(LinearLayout layout,String title,String initial){
        layout.addView(label(title,13));EditText field=new EditText(this);
        field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.setSingleLine();field.setText(initial);field.setContentDescription(title);layout.addView(field);return field;
    }
    private boolean operationBusy(){return storageBusy||nativeBusy||pickerPending;}
    private void setStorageBusy(boolean busy,String work){
        storageBusy=busy;storageWork=busy?work:"";updateControls();
    }
    private void updateControls(){
        boolean blocked=operationBusy();
        for(Button b:storageButtons)b.setEnabled(!blocked);
        for(Button b:frameButtons)b.setEnabled(libraryLoaded&&!libraryLoading&&!blocked);
        partition.setEnabled(libraryLoaded&&!libraryLoading&&!blocked);
        run.setEnabled(libraryLoaded&&!libraryLoading&&!blocked);
        runHle.setEnabled(libraryLoaded&&!libraryLoading&&!blocked);
        exportReport.setEnabled(sharedTree!=null&&!blocked);
        busyIndicator.setVisibility(blocked||libraryLoading?View.VISIBLE:View.INVISIBLE);
        if(pickerPending)banner.setText("Waiting for Android folder picker. Select only gt4-native.");
        else if(storageBusy)banner.setText(storageWork);
        else if(nativeBusy)banner.setText(hleBusy?"Running synthetic HLE self-test in background.":"Running native fixtures in background…");
        else if(libraryLoading)banner.setText("Preparing native library…");
        else if(!libraryLoaded)banner.setText("Native library unavailable; storage tools remain separate.");
        else banner.setText(sharedTree==null?"Native library ready · Shared folder not selected":"Native library ready · gt4-native authorized");
        syncRenderState();
    }
    private SharedTree.Entry selected(Spinner s){
        Object item=s.getSelectedItem();return item instanceof SharedTree.Entry?(SharedTree.Entry)item:null;
    }
    private void replaceItems(Spinner s,List<SharedTree.Entry> items){
        SharedTree.Entry before=selected(s);int match=-1;
        if(before!=null)for(int i=0;i<items.size();i++)if(before.uri.equals(items.get(i).uri)){match=i;break;}
        ArrayAdapter<SharedTree.Entry> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,items);s.setAdapter(a);
        if(match>=0)s.setSelection(match,false);
    }
    private void restoreStoredFolder(){
        String saved=getPreferences(MODE_PRIVATE).getString("shared-tree",null);
        if(saved==null)return;
        Uri previous=Uri.parse(saved);
        if(SharedTree.isExpected(previous))loadFolder(previous,0,false);
        else{
            getPreferences(MODE_PRIVATE).edit().remove("shared-tree").apply();
            storageStatus.setText("Stored folder differs from gt4-native. Select gt4-native; previous folder not accessed.");
        }
    }
    private void chooseTree(){
        if(operationBusy())return;
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION|
            Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION|Intent.FLAG_GRANT_PREFIX_URI_PERMISSION);
        i.putExtra(DocumentsContract.EXTRA_INITIAL_URI,SharedTree.hint());
        pickerPending=true;storageStatus.setText("Waiting for gt4-native folder selection…");
        updateControls();syncRenderState();
        try{startActivityForResult(i,PICK_TREE);}
        catch(Exception e){
            pickerPending=false;storageStatus.setText("FAIL - folder picker unavailable: "+boundedMessage(e));updateControls();syncRenderState();
        }
    }
    private boolean persistedReadWrite(Uri uri){
        for(UriPermission p:getContentResolver().getPersistedUriPermissions())
            if(uri.equals(p.getUri())&&p.isReadPermission()&&p.isWritePermission())return true;
        return false;
    }
    private void loadFolder(Uri chosen,int returnedFlags,boolean newlySelected){
        if(operationBusy())return;
        final Uri tree=chosen==null?(sharedTree==null?null:sharedTree.tree()):chosen;
        if(tree==null){storageStatus.setText("Choose gt4-native first.");return;}
        setStorageBusy(true,"Checking selected gt4-native folder…");storageStatus.setText("Checking selected folder and its two child directories in background.");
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
                // Preference commit only after both child listings and
                // persistent grant are proved. It runs on the worker.
                if(!getPreferences(MODE_PRIVATE).edit().putString("shared-tree",t.tree().toString()).commit())
                    throw new IOException("Could not save selected folder preference");
                candidate=t;
                result="FOLDER READY: gt4-native / game ("+games.size()+" files), savegame ("+saves.size()+" directories, "+psus.size()+" PSU files). Refresh after adding files.";
            }catch(Exception e){
                if(acquired){try{getContentResolver().releasePersistableUriPermission(tree,Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);}catch(Exception ignored){}}
                result="FAIL - folder access: "+boundedMessage(e);
            }
            final SharedTree valid=candidate;final String message=result;
            ui.post(()->{if(!ended){
                if(valid!=null){sharedTree=valid;replaceItems(gamePicker,games);replaceItems(savePicker,saves);replaceItems(psuPicker,psus);}
                else{sharedTree=null;replaceItems(gamePicker,new ArrayList<>());replaceItems(savePicker,new ArrayList<>());replaceItems(psuPicker,new ArrayList<>());}
                storageStatus.setText(message);setStorageBusy(false,"");syncRenderState();
            }});
        });
    }
    private void inspectGame(){
        SharedTree.Entry e=selected(gamePicker);
        if(sharedTree==null||e==null){metadata.setText("Choose gt4-native and a game file first.");return;}
        setStorageBusy(true,"Inspecting selected game metadata…");metadata.setText("Checking selected game metadata and read-only access.");
        worker.execute(()->{
            String access;
            try(InputStream in=getContentResolver().openInputStream(e.uri)){
                access=in==null?"FAIL - null input stream":"OPEN OK - "+(in.read()==-1?"empty stream":"one byte readable");
            }catch(Exception problem){access="FAIL - "+boundedMessage(problem);}
            final String message="Metadata only: "+e.name+"\nSize (bytes): "+(e.size<0?"unknown":e.size)+"\nMIME: "+e.mime+"\n"+access+"\nNo data copied or changed; serial and compatibility not verified.";
            ui.post(()->{if(!ended){metadata.setText(message);setStorageBusy(false,"");}});
        });
    }
    private interface SaveOperation {String run() throws Exception;}
    private AndroidSaveStore saveStore() throws Exception{
        if(saveStore==null)saveStore=new AndroidSaveStore(this);return saveStore;
    }
    private void performSave(SaveOperation operation,boolean fillBackup){
        performSave(operation,fillBackup,false);
    }
    private void performSave(SaveOperation operation,boolean fillBackup,boolean refreshAfter){
        if(operationBusy())return;
        setStorageBusy(true,"Save operation running in background…");saveStatus.setText("RUNNING - save operation");
        final Uri refreshTree=sharedTree==null?null:sharedTree.tree();
        worker.execute(()->{
            String outcome;boolean success=false;
            try{outcome=operation.run();if(outcome==null||outcome.isEmpty())throw new IOException("Empty save result");success=true;}
            catch(Exception e){outcome="FAIL - "+boundedMessage(e);}
            final String result=outcome;final boolean ok=success;
            ui.post(()->{if(!ended){
                saveStatus.setText(result);if(ok&&fillBackup)backupInput.setText(result);
                setStorageBusy(false,"");
                if(ok&&refreshAfter&&refreshTree!=null)loadFolder(refreshTree,0,false);
            }});
        });
    }
    private static final int MAX_FIXTURE_REPORT_BYTES=FixtureReportSummary.MAX_REPORT_BYTES;
    private static final int MAX_PROFILE_REPORT_BYTES=1024*1024;
    private static String hexSha256(byte[] bytes) throws NoSuchAlgorithmException{
        byte[] sum=MessageDigest.getInstance("SHA-256").digest(bytes);
        StringBuilder result=new StringBuilder(64);
        for(byte value:sum)result.append(String.format(Locale.US,"%02x",value&255));
        return result.toString();
    }
    private static String boundedMessage(Throwable error){
        String value=String.valueOf(error);
        return value.length()>4096?value.substring(0,4096)+"…":value;
    }
    private static byte[] readReport(AtomicFile file) throws IOException{
        return readReport(file,MAX_FIXTURE_REPORT_BYTES);
    }
    private static byte[] readReport(AtomicFile file,int maxBytes) throws IOException{
        ByteArrayOutputStream result=new ByteArrayOutputStream();
        try(InputStream in=file.openRead()){
            byte[] part=new byte[4096];int n;
            while((n=in.read(part))!=-1){
                if(n>maxBytes-result.size())throw new IOException("Stored report exceeds size limit");
                result.write(part,0,n);
            }
        }
        return result.toByteArray();
    }
    private static String describeReport(byte[] raw) throws Exception{
        return describeReport(raw,-1,0);
    }
    private static String describeReport(byte[] raw,int index,int total) throws Exception{
        if(!FixtureReportSummary.validReportSize(raw.length))throw new IOException("Invalid report size");
        String decoded=new String(raw,StandardCharsets.UTF_8);
        if(!java.util.Arrays.equals(decoded.getBytes(StandardCharsets.UTF_8),raw))throw new IOException("Invalid report UTF-8");
        JSONTokener parser=new JSONTokener(decoded);
        Object root=parser.nextValue();
        if(!(root instanceof JSONObject)||parser.nextClean()!=0)throw new JSONException("Expected one JSON object");
        Object fixtures=((JSONObject)root).opt("fixtures");
        if(!(fixtures instanceof JSONArray))throw new JSONException("Missing fixtures array");
        JSONArray array=(JSONArray)fixtures;
        if(array.length()==0||array.length()>FixtureReportSummary.MAX_FIXTURES)throw new JSONException("Fixture count outside bound");
        if(index>=0&&!FixtureReportSummary.validShardRows(array.length(),index,total))
            throw new JSONException("Invalid partition length");
        FixtureReportSummary counts=new FixtureReportSummary(index>=0?
                FixtureReportSummary.MAX_SHARD_FIXTURES:FixtureReportSummary.MAX_FIXTURES);
        for(int i=0;i<array.length();i++){
            Object row=array.get(i);
            if(!(row instanceof JSONObject))throw new JSONException("Invalid fixture row");
            JSONObject item=(JSONObject)row;
            Object id=item.opt("id"),status=item.opt("status");
            if(!(id instanceof String)||!(status instanceof String))throw new JSONException("Invalid fixture id/status");
            counts.add((String)id,(String)status);
        }
        return "Saved report: "+raw.length+" bytes\nSHA-256: "+hexSha256(raw)+"\n"+counts.text()+
                "\nRaw register/memory results retained privately; independent expected-state oracle required.";
    }
    private void exportLastReport(){
        if(operationBusy()||sharedTree==null){reportExportStatus.setText("Authorize gt4-native in Storage first.");return;}
        final SharedTree tree=sharedTree;
        final String fileName=lastReportName;
        setStorageBusy(true,"Exporting last saved fixture report…");
        reportExportStatus.setText("Reading the last app-private report and writing a new JSON file in savegame.");
        worker.execute(()->{
            String outcome;
            try{
                byte[] exact=readReport(new AtomicFile(new File(getFilesDir(),fileName)));
                // Validate the compact report schema; preserve raw bytes.
                describeReport(exact);
                String name=tree.exportFixtureReport(exact,MAX_FIXTURE_REPORT_BYTES);
                outcome="Exported new "+name+"; exact byte readback verified. SHA-256 "+hexSha256(exact);
            }catch(Exception e){outcome="FAIL - report export: "+boundedMessage(e);}
            final String message=outcome;
            ui.post(()->{if(!ended){reportExportStatus.setText(message);setStorageBusy(false,"");}});
        });
    }
    private static void discardOldReport(AtomicFile f) throws IOException{
        f.delete();
        File base=f.getBaseFile();
        if(base.exists()||new File(base.getPath()+".bak").exists()||new File(base.getPath()+".new").exists())
            throw new IOException("Previous report still exists");
    }
    private static String saveNativeReport(AtomicFile f,String value) throws IOException, JSONException, NoSuchAlgorithmException{
        if(value==null||!FixtureReportSummary.validReportSize(value.length()))throw new IOException("Invalid native CPU report size");
        return saveVerifiedJson(f,value,"FIXTURE_REPORT_SAVED",MAX_FIXTURE_REPORT_BYTES);
    }
    private static String saveVerifiedJson(AtomicFile f,String value,String event) throws IOException, JSONException, NoSuchAlgorithmException{
        return saveVerifiedJson(f,value,event,MAX_PROFILE_REPORT_BYTES);
    }
    private static String saveVerifiedJson(AtomicFile f,String value,String event,int maxBytes) throws IOException, JSONException, NoSuchAlgorithmException{
        if(value.length()>maxBytes)throw new IOException("Native report exceeds size limit");
        byte[] exact=value.getBytes(StandardCharsets.UTF_8);
        if(exact.length>maxBytes)throw new IOException("UTF-8 report exceeds size limit");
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
                if(observed>maxBytes)throw new IOException("Stored report exceeds size limit");
                check.update(chunk,0,n);
            }
        }
        byte[] actual=check.digest(), intended=MessageDigest.getInstance("SHA-256").digest(exact);
        if(observed!=exact.length||!MessageDigest.isEqual(actual,intended))throw new IOException("Stored report differs from native output");
        Log.i("PS2Kit",event+" bytes="+observed+" sha256="+digest);
        return "Report saved and verified: "+observed+" bytes, SHA-256 "+digest+"\n";
    }
    private boolean safeForTest(TextView output){
        if(!resumed||!windowFocused||ended){
            output.setText("Bring the app to the foreground before running a test.");
            return false;
        }
        thermalChanged(thermalMonitor==null?ThermalGuard.UNKNOWN:thermalMonitor.current());
        int tenths=-1;
        try{
            Intent battery=registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if(battery!=null&&battery.getBooleanExtra(BatteryManager.EXTRA_PRESENT,false))
                tenths=battery.getIntExtra(BatteryManager.EXTRA_TEMPERATURE,-1);
        }catch(RuntimeException unavailable){
            // No trustworthy battery reading. Leave the single test blocked.
        }
        if(!thermalGuard.allowSingleTest(tenths)){
            String temperature=tenths>0?(tenths/10.0)+" C":"unavailable";
            output.setText("Test paused. Battery "+temperature+" (limit 45 C). Android "+thermalGuard.statusName());
            return false;
        }
        return true;
    }
    private void runNative(boolean boot){runNative(boot,false);}
    private void runNative(boolean boot,boolean mapped){
        if(operationBusy()||libraryLoading||!libraryLoaded||!safeForTest(report))return;
        final int selected=partition.getSelectedItemPosition(), total=shardCount;
        final boolean legacy=!boot&&selected==total&&FixtureReportSummary.legacyAvailable(total);
        if(!boot&&!legacy&&!FixtureReportSummary.validShardIndex(selected,total))return;
        final String name=mapped?"mapped-results.json":boot?"boot-results.json":legacy?"fixture-results.json":FixtureReportSummary.shardFileName(selected,total);
        final String label=mapped?"Mapped ELF / BOOT2":boot?"Synthetic disc / BOOT2":legacy?"Full report":"Partition "+(selected+1)+" of "+total;
        nativeBusy=true;report.setText(label+" running in background.");
        reportExportStatus.setText("Waiting for current run.");
        updateControls();final String runId=UUID.randomUUID().toString();
        worker.execute(()->{
            String value;boolean saved=false;
            AtomicFile output=new AtomicFile(new File(getFilesDir(),name));
            AtomicFile hash=new AtomicFile(new File(getFilesDir(),name+".sha256.json"));
            Log.i("PS2Kit","FIXTURE_RUN_BEGIN id="+runId);
            try{
                String json=mapped?nativeBootMapped():boot?nativeBootDisc():legacy?nativeRunFixtures():nativeRunFixtureShard(selected);
                if(json==null||!FixtureReportSummary.validReportSize(json.length()))throw new IOException("Invalid report length");
                byte[] raw=json.getBytes(StandardCharsets.UTF_8);
                String summary=describeReport(raw,boot||legacy?-1:selected,total);
                if(boot){
                    JSONArray rows=new JSONObject(json).getJSONArray("fixtures");
                    if(rows.length()!=1)throw new JSONException("Expected one boot report");
                    JSONObject row=rows.getJSONObject(0);
                    summary="Guest "+row.getString("status")+" in "+row.getInt("steps")+
                            " steps. Return register 0x"+row.getJSONArray("regs").getString(2)+"\n"+summary;
                }
                if(!legacy)discardOldReport(hash);
                saveNativeReport(output,json);
                if(!legacy){
                    String metadata=new JSONObject().put("index",boot?0:selected).put("total",boot?1:total)
                        .put("bytes",raw.length).put("sha256",hexSha256(raw)).put("run",runId).toString();
                    saveVerifiedJson(hash,metadata,"PARTITION_HASH_SAVED",1024);
                }
                value=label+"\n"+summary;saved=true;
            }catch(Exception|LinkageError e){value="FAIL - "+label+" "+boundedMessage(e);}
            Log.i("PS2Kit","FIXTURE_RUN_END id="+runId+" status="+(saved?"report_saved":"failed"));
            final String result=value;final boolean reportSaved=saved;
            ui.post(()->{if(!ended){
                report.setText(result);
                if(reportSaved)lastReportName=name;
                reportExportStatus.setText(reportSaved?"Verified private file "+name:"No new verified report. Export uses last saved report.");
                nativeBusy=false;updateControls();
            }});
        });
    }
    private void runHleSelfTest(){
        if(operationBusy()||libraryLoading||!safeForTest(hleReport))return;
        if(diagnostic!=null&&diagnostic.profile!=null)diagnostic.finishProfile("interrupted","HLE self-test requested");
        if(!libraryLoaded){hleReport.setText("FAIL - native library missing: "+libraryError);return;}
        nativeBusy=true;hleBusy=true;hleReport.setText("RUNNING - synthetic HLE service self-test in background.");
        updateControls();final String runId=UUID.randomUUID().toString();
        worker.execute(()->{
            String value;String state="failed";
            AtomicFile output=new AtomicFile(new File(getFilesDir(),"hle-results.json"));
            Log.i("PS2Kit","HLE_RUN_BEGIN id="+runId);
            try{
                discardOldReport(output);
                String json=nativeRunHleSelfTest();
                if(json==null||json.length()>HleReportSummary.MAX_BYTES)
                    throw new IOException("Missing or oversized native HLE report");
                // Verify the authored assertion contract before saving.
                HleReportSummary.parse(json.getBytes(StandardCharsets.UTF_8));
                String saved=saveVerifiedJson(output,json,"HLE_REPORT_SAVED",HleReportSummary.MAX_BYTES);
                HleReportSummary summary=HleReportSummary.parse(readReport(output,HleReportSummary.MAX_BYTES));
                value=summary.text()+"\n"+saved+"App-private hle-results.json (not exported).";
                state=summary.failed==0?"pass_report_saved":"assertion_failed_report_saved";
            }catch(Exception|LinkageError e){
                output.delete();
                value="FAIL - HLE self-test/report: "+boundedMessage(e)+"; no verified current-run report.";
            }
            Log.i("PS2Kit","HLE_RUN_END id="+runId+" status="+state);
            final String result=value;
            ui.post(()->{if(!ended){hleReport.setText(result);nativeBusy=false;hleBusy=false;updateControls();}});
        });
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=PICK_TREE)return;
        pickerPending=false;
        if(result!=RESULT_OK||data==null||data.getData()==null){
            storageStatus.setText("Folder selection cancelled; previous folder (if any) unchanged.");
            updateControls();if(sharedTree==null)restoreStoredFolder();syncRenderState();return;
        }
        // Keep same visible shell and selected page. Only update labels and
        // adapters after asynchronous validation on the single worker.
        updateControls();loadFolder(data.getData(),data.getFlags(),true);syncRenderState();
    }
    @Override protected void onSaveInstanceState(Bundle out){
        out.putInt("page",currentPage);out.putInt("resolution",logicalResolution);
        out.putBoolean("gpu-mode",gpuMode);out.putBoolean("picker-pending",pickerPending);
        out.putInt("frame-x",frameX);
        out.putInt("partition",partition.getSelectedItemPosition());
        out.putInt("target-fps",targetFps);out.putBoolean("thermal-paused",thermalGuard.paused());
        super.onSaveInstanceState(out);
    }
    @Override protected void onResume(){
        super.onResume();resumed=true;windowFocused=hasWindowFocus();startThermalMonitor();updateThermalUi();syncRenderState();
    }
    @Override public void onWindowFocusChanged(boolean focus){
        super.onWindowFocusChanged(focus);windowFocused=focus;syncRenderState();
    }
    @Override protected void onPause(){
        resumed=false;stopThermalMonitor();stopRenderers();super.onPause();
    }
    @Override protected void onDestroy(){
        ended=true;resumed=false;stopThermalMonitor();stopRenderers();
        if(diagnostic!=null)diagnostic.dispose();
        // Allow already submitted atomic storage/report operations to finish;
        // destroyed Activity UI discards the worker callbacks.
        worker.shutdown();profileWorker.shutdown();super.onDestroy();
    }
    @Override public boolean dispatchGenericMotionEvent(MotionEvent event){
        if(canvasRunning&&diagnostic!=null&&(event.getSource()&InputDevice.SOURCE_JOYSTICK)==InputDevice.SOURCE_JOYSTICK&&event.getAction()==MotionEvent.ACTION_MOVE){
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
        if(canvasRunning&&diagnostic!=null&&(KeyEvent.isGamepadButton(e.getKeyCode())||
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
        long lastFrame=0, nextOverlayNs=0, nextProfileUpdateNs=0;boolean active,profileFinishing,pendingFrame;
        final FramePacer pacer=new FramePacer(FramePacer.DEFAULT_FPS);
        DiagnosticMetrics profile;
        String profileRunId;
        String overlayTiming="Frame callbacks: waiting",overlayInput="";
        final Runnable profileDeadline=()->checkProfileDeadline();
        float axisX,axisY;
        String lastKey="none",bufferError="";
        DiagnosticView(){super(MainActivity.this);setClickable(true);setFocusable(true);}
        void setTargetFps(int fps){
            if(pacer.targetFps()==fps)return;
            if(profile!=null)finishProfile("interrupted","Diagnostic frame cap changed");
            pacer.setTargetFps(fps);pendingFrame=false;lastFrame=0;count=0;index=0;nextOverlayNs=0;
            if(active){
                Choreographer.getInstance().removeFrameCallback(this);
                Choreographer.getInstance().postFrameCallback(this);
            }
        }
        void resize(int value){
            if(value<0||value>=HEIGHT.length)return;
            if(buffer!=null&&res==value)return;
            if(profile!=null)finishProfile("interrupted","Resolution changed");
            Bitmap next;
            try{next=Bitmap.createBitmap(WIDTH[value],HEIGHT[value],Bitmap.Config.ARGB_8888);}
            catch(OutOfMemoryError|IllegalArgumentException e){bufferError="Buffer allocation failed: "+value;invalidate();return;}
            buffer=next;surface=new Canvas(next);res=value;bufferError="";
            // Let GC reclaim the previous bitmap; the renderer may still hold it.
            count=0;index=0;lastFrame=0;nextOverlayNs=0;pendingFrame=false;invalidate();
        }
        void start(){
            if(active||!thermalGuard.mayRender())return;
            active=true;lastFrame=0;count=0;index=0;nextOverlayNs=0;pendingFrame=false;pacer.reset();
            Choreographer.getInstance().postFrameCallback(this);
        }
        void stop(){
            if(profile!=null)finishProfile("interrupted","Activity paused or destroyed");
            active=false;pendingFrame=false;pacer.reset();Choreographer.getInstance().removeFrameCallback(this);lastFrame=0;touches=0;axisX=axisY=0;lastKey="none";
            ui.removeCallbacks(profileDeadline);
        }
        private boolean profileVisible(){
            if(!active||!isShown()||getWidth()<=0||getHeight()<=0||!getGlobalVisibleRect(profileVisibleRect))return false;
            long full=(long)getWidth()*getHeight(), visible=(long)profileVisibleRect.width()*profileVisibleRect.height();
            return visible>=((full+1)/2);
        }
        void beginProfile(){
            if(profile!=null||profileFinishing)return;
            if(!thermalGuard.mayRender()){
                profileStatus.setText("Profile not started: thermal pause latched. Cool device and manually resume diagnostics.");
                return;
            }
            if(operationBusy()){
                profileStatus.setText("Profile not started: wait until the save/storage or native fixture operation finishes.");
                return;
            }
            if(buffer==null||!bufferError.isEmpty()||!profileVisible()){
                profileStatus.setText("Profile not started: foreground Canvas with working buffer and at least half visible required. Scroll to show the renderer.");
                return;
            }
            long now=SystemClock.elapsedRealtimeNanos();
            // Do not attribute a queued pre-profile redraw to this run.
            pendingFrame=false;
            try{profile=new DiagnosticMetrics(now,buffer.getWidth(),buffer.getHeight(),pacer.targetFps());}
            catch(OutOfMemoryError|IllegalArgumentException e){profileStatus.setText("FAIL - bounded profile allocation: "+e);return;}
            profileRunId=UUID.randomUUID().toString();Log.i("PS2Kit","PROFILE_RUN_BEGIN id="+profileRunId);
            profileStart.setEnabled(false);profileCancel.setEnabled(true);
            nextProfileUpdateNs=now;
            profileStatus.setText("RUNNING 0 / 900 s | "+pacer.targetFps()+" FPS cap | Previous saved profile remains until this run is saved. Keep the Canvas visible.");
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
            final String runId=profileRunId;profileRunId=null;
            profile=null;profileFinishing=true;ui.removeCallbacks(profileDeadline);
            profileCancel.setEnabled(false);profileStart.setEnabled(false);
            profileStatus.setText("Finalizing "+outcome+" profile; sorting bounded samples and verifying app-private report.");
            try{
                profileWorker.execute(()->{
                    String result;boolean written=false;
                    try{
                        String json=snapshot.toJson();
                        String summary=snapshot.summaryText();
                        String saved=saveVerifiedJson(new AtomicFile(new File(getFilesDir(),"diagnostic-profile.json")),json,"PROFILE_REPORT_SAVED");
                        result=summary+"\n"+saved;written=true;
                    }catch(Exception|LinkageError e){
                        result="FAIL - profile summary/report: "+e+"; previous saved report is not current-run evidence.";
                    }
                    Log.i("PS2Kit","PROFILE_RUN_END id="+runId+" status="+(written?outcome:"report_failed"));
                    final String message=result;
                    ui.post(()->{
                        profileFinishing=false;
                        if(!ended){profileStatus.setText(message);updateThermalUi();}
                    });
                });
            }catch(RuntimeException e){
                Log.i("PS2Kit","PROFILE_RUN_END id="+runId+" status=report_failed");
                profileFinishing=false;profileStatus.setText("FAIL - profile worker unavailable: "+e);
                if(!ended)updateThermalUi();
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
                profileStatus.setText(String.format(Locale.US,"RUNNING %d / 900 s | %d FPS cap | %,d paced callbacks, %,d diagnostic draws",
                    running.elapsedNs(now)/1_000_000_000L,pacer.targetFps(),running.callbackCount(),running.drawCount()));
            }
        }
        void dispose(){stop();if(buffer!=null){buffer=null;surface=null;}}
        @Override public void doFrame(long time){
            if(!active||!thermalGuard.mayRender())return;
            long now=SystemClock.elapsedRealtimeNanos();
            if(pacer.accept(now)){
                if(lastFrame>0&&now>lastFrame){intervals[index]=now-lastFrame;index=(index+1)%intervals.length;count=Math.min(count+1,intervals.length);}
                lastFrame=now;sampleProfileCallback(now);pendingFrame=true;invalidate();
            }
            // At most one next callback, delayed toward the next deadline.
            // Early/skipped vsyncs never update geometry or metrics.
            if(active&&thermalGuard.mayRender())
                Choreographer.getInstance().postFrameCallbackDelayed(this,pacer.delayMillis(SystemClock.elapsedRealtimeNanos()));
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
                overlayTiming=count==0?"Paced callbacks: waiting":String.format(Locale.US,"%d FPS cap | Callback avg %.1f ms, max %.1f ms (%d)",pacer.targetFps(),total/count,max,count);
                overlayInput=String.format(Locale.US,"Touch %d  |  Axis %.2f %.2f  |  %s",touches,axisX,axisY,lastKey);
            }
            surface.drawText(overlayTiming,w*0.04f,h*0.92f,paint);
            surface.drawText(overlayInput,w*0.04f,h*0.98f,paint);
        }
        @Override protected void onDraw(Canvas c){
            // Layout/system redraws can occur outside our pacing loop.
            // Reblit the cached buffer but do not do geometry or report an
            // extra diagnostic draw. Coalesced callbacks never become draws
            // until this actual onDraw consumes the pending frame.
            boolean pacedDraw=active&&pendingFrame&&thermalGuard.mayRender()&&buffer!=null;
            pendingFrame=false;
            DiagnosticMetrics sampled=pacedDraw?profile:null;
            long begin=sampled==null?0:SystemClock.elapsedRealtimeNanos();
            if(sampled!=null)sampled.drawStarted(begin,SystemClock.uptimeMillis());
            try{
                super.onDraw(c);c.drawColor(Color.BLACK);
                if(buffer==null){paint.setColor(FG);paint.setTextSize(dp(14));c.drawText("Buffer unavailable",dp(10),dp(25),paint);return;}
                if(pacedDraw)geometry();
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