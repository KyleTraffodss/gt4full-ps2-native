package org.dot.ps2kit;

import android.content.Context;
import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.util.AtomicFile;
import android.util.JsonReader;
import android.util.JsonToken;
import org.json.JSONObject;
import org.json.JSONArray;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.charset.CodingErrorAction;
import java.security.MessageDigest;
import java.util.*;

/** Transactional folder-v1 store with restricted PSU payload interchange; no game-specific semantics. */
public final class AndroidSaveStore {
    private static final String MANIFEST = "save-manifest.json";
    private static final String ROOT_ID = "primary:gt4-native";
    private static final String SAVE_ID = ROOT_ID + "/savegame";
    private static final String DIRECTORY = DocumentsContract.Document.MIME_TYPE_DIR;
    private static final int MAX_TOTAL = 8 * 1024 * 1024, MAX_MANIFEST = 256 * 1024, MAX_ENTRIES = 1024;
    private static final Object LOCK = new Object();
    private final Context context;
    private final ContentResolver resolver;
    private final File root;

    public AndroidSaveStore(Context context) {
        this(context, new File(context.getFilesDir(), "save-store-v1"));
    }
    private AndroidSaveStore(Context context, File root) {
        this.context = context.getApplicationContext();
        this.resolver = context.getContentResolver();
        this.root = root;
    }
    private static void require(boolean ok, String msg) throws IOException {
        if (!ok) throw new IOException(msg);
    }
    private static String uuid() { return UUID.randomUUID().toString().replace("-", ""); }
    private static boolean validId(String v) { return v != null && v.matches("[A-Z]{4}-[0-9]{5}"); }
    private static boolean token(String v) { return v != null && v.matches("[0-9a-f]{32}"); }
    private static boolean hash(String v) { return v != null && v.matches("[0-9a-f]{64}"); }
    private static boolean reserved(String v) {
        String head = v.split("[.]", 2)[0].toUpperCase(Locale.ROOT);
        return head.matches("CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]");
    }
    private static boolean filename(String v) {
        if(v==null || v.length()<1 || v.length()>32 || v.equals(".") || v.equals("..") ||
                v.endsWith(".") || v.endsWith(" ") || reserved(v) || v.equalsIgnoreCase(MANIFEST))return false;
        for(int i=0;i<v.length();i++){char c=v.charAt(i);if(c<32||c>=127||"/\\:<>\"|?*".indexOf(c)>=0)return false;}
        return true;
    }
    private static String slotName(String v) throws IOException {
        require(v != null && v.matches("[A-Za-z0-9][A-Za-z0-9_-]{0,31}") && !reserved(v), "INVALID_SLOT");
        return v.toLowerCase(Locale.ROOT);
    }
    private static String sha(byte[] data) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(data);
        StringBuilder s = new StringBuilder(64);
        for (byte b : digest) s.append(Character.forDigit((b & 255) >>> 4, 16)).append(Character.forDigit(b & 15, 16));
        return s.toString();
    }
    private static String utf8(byte[] data) throws Exception {
        return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data)).toString();
    }
    private static byte[] bytes(String value) { return value.getBytes(StandardCharsets.UTF_8); }
    private static byte[] bounded(InputStream src, int limit) throws IOException {
        require(src != null, "ACCESS_ERROR: no input stream");
        try (InputStream in = src; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192]; int n;
            while ((n = in.read(buf)) != -1) {
                require(n > 0 && n <= limit - out.size(), "OVERSIZE: bounded read");
                out.write(buf, 0, n);
            }
            return out.toByteArray();
        }
    }
    private static String string(JsonReader r) throws IOException {
        require(r.peek() == JsonToken.STRING, "CORRUPT: expected string");
        return r.nextString();
    }
    private static JsonReader reader(byte[] raw) throws Exception {
        JsonReader r = new JsonReader(new StringReader(utf8(raw)));
        r.setLenient(false); return r;
    }
    private static final class Entry {
        final String name, digest; final int size;
        Entry(String name, int size, String digest) { this.name = name; this.size = size; this.digest = digest; }
    }
    private static final class Manifest {
        final String game; final byte[] raw; final Map<String,Entry> entries;
        Manifest(String game, byte[] raw, Map<String,Entry> entries) { this.game = game; this.raw = raw; this.entries = entries; }
    }
    private static Manifest manifest(byte[] raw, String expected) throws Exception {
        require(validId(expected), "REGION_UNKNOWN: expected ID must match AAAA-00000");
        String game = null, format = null;
        Map<String,Entry> entries = new LinkedHashMap<>();
        Set<String> keys = new HashSet<>(), aliases = new HashSet<>();
        int total = 0;
        try (JsonReader r = reader(raw)) {
            r.beginObject();
            while (r.hasNext()) {
                String key = r.nextName(); require(keys.add(key), "CORRUPT: duplicate manifest field");
                switch (key) {
                    case "format": format = string(r); break;
                    case "game_id": game = string(r); break;
                    case "entries":
                        r.beginArray();
                        while (r.hasNext()) {
                            require(entries.size() < MAX_ENTRIES, "OVERSIZE: too many entries");
                            String name = null, digest = null; int size = -1;
                            Set<String> fields = new HashSet<>();
                            r.beginObject();
                            while (r.hasNext()) {
                                String k = r.nextName(); require(fields.add(k), "CORRUPT: duplicate entry field");
                                switch (k) {
                                    case "name": name = string(r); break;
                                    case "sha256": digest = string(r); break;
                                    case "size":
                                        require(r.peek() == JsonToken.NUMBER, "CORRUPT: size must be integer");
                                        String value = r.nextString();
                                        require(value.matches("0|[1-9][0-9]{0,7}"), "OVERSIZE or CORRUPT: invalid size");
                                        size = Integer.parseInt(value); break;
                                    default: throw new IOException("CORRUPT: unknown entry field");
                                }
                            }
                            r.endObject();
                            require(fields.size() == 3 && filename(name), "UNSAFE_NAME or CORRUPT");
                            require(size >= 0 && hash(digest), "CORRUPT: invalid size/hash");
                            require(aliases.add(name.toLowerCase(Locale.ROOT)), "CORRUPT: duplicate file name");
                            require(size <= MAX_TOTAL - total, "OVERSIZE: payload limit");
                            total += size; entries.put(name, new Entry(name,size,digest));
                        }
                        r.endArray(); break;
                    default: throw new IOException("CORRUPT: unknown manifest field");
                }
            }
            r.endObject(); require(r.peek() == JsonToken.END_DOCUMENT && keys.size() == 3, "CORRUPT: incomplete/trailing manifest");
        }
        require("folder-v1".equals(format), "UNSUPPORTED: only folder-v1");
        require(validId(game) && game.equals(expected), "REGION_MISMATCH or REGION_UNKNOWN: declared ID");
        return new Manifest(game,raw,entries);
    }
    private static final class Payload {
        final Manifest m; final Map<String,byte[]> files;
        Payload(Manifest m,Map<String,byte[]> files) { this.m=m;this.files=files; }
    }
    private static void verify(Entry entry, byte[] data) throws Exception {
        require(data.length == entry.size && sha(data).equals(entry.digest), "HASH_MISMATCH: " + entry.name);
    }
    private static void validateSaf(Uri uri, boolean parent) throws IOException {
        require(uri != null && "content".equals(uri.getScheme()) &&
                "com.android.externalstorage.documents".equals(uri.getAuthority()) &&
                DocumentsContract.isTreeUri(uri) &&
                ROOT_ID.equals(DocumentsContract.getTreeDocumentId(uri)), "ACCESS_SCOPE: select gt4-native folder");
        String id = DocumentsContract.getDocumentId(uri);
        if (parent) {
            require(SAVE_ID.equals(id), "ACCESS_SCOPE: expected savegame directory");
        } else {
            require(id.startsWith(SAVE_ID + "/"), "ACCESS_SCOPE: expected child of savegame");
            String child = id.substring(SAVE_ID.length()+1);
            require(!child.isEmpty() && !child.equals(".") && !child.equals("..") && !child.contains("/"), "ACCESS_SCOPE: direct child required");
        }
    }
    private static final class Doc {
        final Uri uri; final String mime;
        Doc(Uri uri,String mime) { this.uri=uri;this.mime=mime; }
    }
    private Map<String,Doc> list(Uri dir) throws Exception {
        String id = DocumentsContract.getDocumentId(dir);
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(dir,id);
        Map<String,Doc> docs = new LinkedHashMap<>();
        Set<String> aliases=new HashSet<>();
        try(Cursor c = resolver.query(children,new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                    DocumentsContract.Document.COLUMN_DISPLAY_NAME,DocumentsContract.Document.COLUMN_MIME_TYPE},null,null,null)) {
            require(c != null, "ACCESS_ERROR: query failed");
            while(c.moveToNext()){
                require(docs.size() < MAX_ENTRIES+1, "OVERSIZE: too many folder entries");
                String childId=c.getString(0), name=c.getString(1), mime=c.getString(2);
                require(name!=null && (name.equals(MANIFEST)||filename(name)), "UNSAFE_NAME: directory entry");
                require(childId.equals(id + "/" + name), "ACCESS_SCOPE: unexpected document path");
                require(aliases.add(name.toLowerCase(Locale.ROOT)), "CORRUPT: duplicate name");
                require(mime != null && !DIRECTORY.equals(mime), "UNSUPPORTED: nested folder");
                docs.put(name,new Doc(DocumentsContract.buildDocumentUriUsingTree(dir,childId),mime));
            }
        }
        return docs;
    }
    private byte[] readDoc(Doc d, int n) throws Exception {
        require(d != null, "CORRUPT: missing declared document");
        return bounded(resolver.openInputStream(d.uri),n);
    }
    private Payload readSaf(Uri src,String expected) throws Exception {
        validateSaf(src,false);
        Map<String,Doc> docs=list(src);
        require(docs.containsKey(MANIFEST),"UNSUPPORTED: no folder-v1 manifest");
        byte[] raw=readDoc(docs.get(MANIFEST),MAX_MANIFEST);
        Manifest m=manifest(raw,expected);
        require(docs.size()==m.entries.size()+1,"CORRUPT: unexpected folder entries");
        Map<String,byte[]> data=new LinkedHashMap<>();
        for(Entry e:m.entries.values()){
            byte[] b=readDoc(docs.get(e.name),e.size); verify(e,b); data.put(e.name,b);
        }
        Map<String,Doc> after=list(src);
        require(after.keySet().equals(docs.keySet()) && Arrays.equals(raw,readDoc(after.get(MANIFEST),MAX_MANIFEST)),"SOURCE_CHANGED");
        for(Entry e:m.entries.values()) {
            require(Arrays.equals(data.get(e.name),readDoc(after.get(e.name),e.size)),"SOURCE_CHANGED: " + e.name);
        }
        return new Payload(m,data);
    }
    private static File folder(File f) throws IOException {
        require(f.isDirectory() || f.mkdirs(), "STORAGE_ERROR: directory unavailable");
        require(f.getCanonicalFile().equals(new File(f.getParentFile().getCanonicalFile(),f.getName())), "STORAGE_ERROR: unexpected file link");
        return f;
    }
    private File slot(String name) throws IOException {
        return folder(new File(folder(root),slotName(name)));
    }
    private static byte[] readLocal(File f,int limit) throws Exception {
        require(f.isFile() && f.getCanonicalFile().equals(new File(f.getParentFile().getCanonicalFile(),f.getName())),"CORRUPT: invalid local file");
        return bounded(new FileInputStream(f),limit);
    }
    private static void writeNew(File f, byte[] data) throws IOException {
        require(f.createNewFile(),"STORAGE_ERROR: destination exists");
        try(FileOutputStream out=new FileOutputStream(f)){out.write(data);out.getFD().sync();}
    }
    private static void atomic(File f, byte[] data) throws IOException {
        AtomicFile a=new AtomicFile(f); FileOutputStream out=null;
        try {
            out=a.startWrite(); out.write(data); out.getFD().sync(); a.finishWrite(out); out=null;
            require(Arrays.equals(data, bounded(a.openRead(),4096)), "RECOVERY_REQUIRED: pointer readback differs");
        } catch(IOException e){if(out!=null)a.failWrite(out);throw e;}
    }
    private static final class Pointer {
        final String generation,digest,game;
        Pointer(String g,String d,String i){generation=g;digest=d;game=i;}
        byte[] encode() throws Exception {
            return bytes(new JSONObject().put("generation",generation).put("digest",digest).put("game_id",game).toString()+"\n");
        }
    }
    private static Pointer pointer(byte[] raw) throws Exception {
        Set<String> seen=new HashSet<>(); String gen=null,digest=null,id=null;
        try(JsonReader r=reader(raw)){
            r.beginObject();
            while(r.hasNext()){
                String k=r.nextName(); require(seen.add(k),"CORRUPT: duplicate pointer key");
                String v=string(r);
                switch(k){case "generation":gen=v;break;case "digest":digest=v;break;case "game_id":id=v;break;
                    default:throw new IOException("CORRUPT: pointer key");}
            }
            r.endObject();require(r.peek()==JsonToken.END_DOCUMENT && seen.size()==3 && token(gen)&&hash(digest)&&validId(id),"CORRUPT: invalid pointer");
        }
        return new Pointer(gen,digest,id);
    }
    private static void commitPointer(File slot,Pointer next,Pointer prior)throws Exception{
        try {
            atomic(pointerFile(slot),next.encode()); load(slot,next);
        } catch(Exception failure) {
            try {
                if(prior==null){new AtomicFile(pointerFile(slot)).delete();require(currentPointer(slot)==null,"RECOVERY_REQUIRED: initial rollback");}
                else{atomic(pointerFile(slot),prior.encode());load(slot,prior);}
            }catch(Exception rollback){throw new IOException("RECOVERY_REQUIRED: rollback failed; generations retained",rollback);}
            throw failure;
        }
    }
    private static File pointerFile(File slot){return new File(slot,"current.json");}
    private static Pointer currentPointer(File slot) throws Exception {
        AtomicFile p=new AtomicFile(pointerFile(slot));
        try { return pointer(bounded(p.openRead(),4096)); }
        catch(FileNotFoundException e){
            if(pointerFile(slot).exists() || new File(slot,"current.json.bak").exists())throw e;
            return null;
        }
    }
    private static File generation(File slot,String id) throws Exception {
        require(token(id),"INVALID_GENERATION");
        return new File(new File(slot,"generations"),id);
    }
    private static Payload readLocalPayload(File dir,String expected) throws Exception {
        Manifest m=manifest(readLocal(new File(dir,MANIFEST),MAX_MANIFEST),expected);
        String[] actual=dir.list();
        require(actual!=null && actual.length==m.entries.size()+1,"CORRUPT: generation contents");
        Map<String,byte[]> data=new LinkedHashMap<>();
        for(Entry e:m.entries.values()){byte[] b=readLocal(new File(dir,e.name),e.size);verify(e,b);data.put(e.name,b);}
        return new Payload(m,data);
    }
    private static Payload load(File slot,Pointer p)throws Exception{
        require(p!=null,"EMPTY_SLOT");
        Payload data=readLocalPayload(generation(slot,p.generation),p.game);
        require(sha(data.m.raw).equals(p.digest),"HASH_MISMATCH: manifest changed");
        return data;
    }
    private static String backupPointer(File slot,Pointer p)throws Exception{
        load(slot,p);String id=uuid();
        writeNew(new File(folder(new File(slot,"backups")),id+".json"),p.encode());
        return id;
    }
    private static Pointer store(File slot,Payload payload)throws Exception{
        String id=uuid();File gens=folder(new File(slot,"generations"));
        File dest=new File(gens,id);require(dest.mkdir(),"STORAGE_ERROR: new generation");
        for(Map.Entry<String,byte[]> e:payload.files.entrySet())writeNew(new File(dest,e.getKey()),e.getValue());
        writeNew(new File(dest,MANIFEST),payload.m.raw);
        Pointer ptr=new Pointer(id,sha(payload.m.raw),payload.m.game);
        load(slot,ptr);return ptr;
    }
    private static String publish(File slot,Payload payload)throws Exception{
        Pointer prior=currentPointer(slot);
        if(prior!=null){load(slot,prior);require(prior.game.equals(payload.m.game),"REGION_MISMATCH: slot game ID");}
        Pointer next=store(slot,payload);
        String backup=prior==null?"none":backupPointer(slot,prior);
        commitPointer(slot,next,prior);
        return "Imported folder-v1, declared ID "+next.game+", generation "+next.generation+", previous backup "+backup+"; in-game verification NOT RUN.";
    }
    public String importSave(Uri sourceDir,String slot,String expectedId)throws Exception{
        synchronized(LOCK){Payload payload=readSaf(sourceDir,expectedId);return publish(slot(slot),payload);}
    }
    private static Payload canonicalPsuPayload(byte[] raw,String expectedId)throws Exception{
        AndroidPsuFormat.Psu psu=AndroidPsuFormat.parse(raw,expectedId);
        return canonicalPayload(psu.gameId,psu.files);
    }
    public String importPsu(Uri sourceFile,String slot,String expectedId)throws Exception{
        synchronized(LOCK){
            // URI supplied by persisted, exactly scoped savegame tree listing.
            validateSaf(sourceFile,false);
            String child=DocumentsContract.getDocumentId(sourceFile).substring(SAVE_ID.length()+1);
            require(child.length()<=255 && child.indexOf('\\')<0 && child.indexOf(':')<0,
                    "ACCESS_SCOPE: invalid PSU document name");
            for(int i=0;i<child.length();i++)require(child.charAt(i)>=32 && child.charAt(i)!=127,
                    "ACCESS_SCOPE: invalid PSU document character");
            // Validate bytes, never trust filename extension or MIME. Re-read
            // the bounded source before creating/publishing any generation.
            byte[] raw=bounded(resolver.openInputStream(sourceFile),AndroidPsuFormat.MAX_CONTAINER);
            Payload converted=canonicalPsuPayload(raw,expectedId);
            require(Arrays.equals(raw,bounded(resolver.openInputStream(sourceFile),AndroidPsuFormat.MAX_CONTAINER)),
                    "SOURCE_CHANGED: PSU bytes");
            String status=publish(slot(slot),converted);
            return "Restricted PSU payload import; input never written; archive metadata not preserved. "+status;
        }
    }
    public String current(String slot)throws Exception{
        synchronized(LOCK){File s=slot(slot);Pointer p=currentPointer(s);if(p==null)return "EMPTY_SLOT";Payload v=load(s,p);
            return "folder-v1 "+p.game+" generation "+p.generation+", "+v.files.size()+" entries, manifest SHA256 "+p.digest+"; in-game verification NOT RUN.";}
    }
    public String backup(String slot)throws Exception{
        synchronized(LOCK){File s=slot(slot);return backupPointer(s,currentPointer(s));}
    }
    public String restore(String slot,String backupId)throws Exception{
        synchronized(LOCK){
            require(token(backupId),"INVALID_BACKUP");File s=slot(slot);
            Pointer next=pointer(readLocal(new File(new File(s,"backups"),backupId+".json"),4096));load(s,next);
            Pointer prior=currentPointer(s);
            String newBackup="none";
            if(prior!=null){require(prior.game.equals(next.game),"REGION_MISMATCH: slot game ID");newBackup=backupPointer(s,prior);}
            commitPointer(s,next,prior);
            return "Restored validated generation "+next.generation+"; prior backup "+newBackup;
        }
    }
    private Uri create(Uri parent,String mime,String name)throws Exception{
        Uri out=DocumentsContract.createDocument(resolver,parent,mime,name);
        require(out!=null,"STORAGE_ERROR: createDocument failed");
        require(DocumentsContract.getDocumentId(out).equals(DocumentsContract.getDocumentId(parent)+"/"+name),
                "STORAGE_ERROR: provider changed output name; partial output retained");
        return DocumentsContract.buildDocumentUriUsingTree(parent,DocumentsContract.getDocumentId(out));
    }
    private Uri output(Uri parent,String name,byte[] bytes)throws Exception{
        Uri out=create(parent,"application/octet-stream",name);
        OutputStream stream=resolver.openOutputStream(out,"w");
        require(stream!=null,"STORAGE_ERROR: no output stream");
        try(OutputStream target=stream){target.write(bytes);target.flush();}
        require(Arrays.equals(bytes,bounded(resolver.openInputStream(out),bytes.length)),"HASH_MISMATCH: SAF output readback");
        return out;
    }
    public String exportSave(String slot,Uri savegameDir)throws Exception{
        synchronized(LOCK){
            validateSaf(savegameDir,true);File s=slot(slot);Payload p=load(s,currentPointer(s));
            String name="PS2Kit-"+slotName(slot)+"-"+uuid();
            Uri dir=create(savegameDir,DIRECTORY,name);
            // Manifest is last, so incomplete copies cannot look accepted before successful write.
            try {
                for(Map.Entry<String,byte[]> e:p.files.entrySet())output(dir,e.getKey(),e.getValue());
                output(dir,MANIFEST,p.m.raw);
                Payload roundtrip=readSaf(dir,p.m.game);
                require(Arrays.equals(p.m.raw,roundtrip.m.raw),"HASH_MISMATCH: export manifest");
                for(String key:p.files.keySet())require(Arrays.equals(p.files.get(key),roundtrip.files.get(key)),"HASH_MISMATCH: export payload");
            }catch(Exception e){throw new IOException("EXPORT_INCOMPLETE: new folder "+ name +" retained; source unchanged. "+e.getMessage(),e);}
            return "Exported folder-v1 "+name+", payload readback verified; in-game verification NOT RUN.";
        }
    }
    public String exportPsu(String slot,Uri savegameDir,String rootName)throws Exception{
        synchronized(LOCK){
            validateSaf(savegameDir,true); File s=slot(slot); Payload p=load(s,currentPointer(s));
            // Explicit root name is mandatory; do not reconstruct original
            // archive metadata or infer game-specific suffixes.
            byte[] raw=AndroidPsuFormat.encode(rootName,p.files,p.m.game);
            String name="PS2Kit-"+slotName(slot)+"-"+uuid()+".psu";
            try{
                Uri out=output(savegameDir,name,raw);
                AndroidPsuFormat.Psu readback=AndroidPsuFormat.parse(
                        bounded(resolver.openInputStream(out),AndroidPsuFormat.MAX_CONTAINER),p.m.game);
                require(readback.root.equals(rootName) && AndroidPsuFormat.samePayload(p.files,readback.files),
                        "HASH_MISMATCH: PSU exported payload");
            }catch(Exception e){
                throw new IOException("EXPORT_INCOMPLETE: new target "+name+
                        " may be incomplete; original source and slot unchanged. "+e.getMessage(),e);
            }
            return "Exported "+name+"; restricted PSU payload readback verified, archive metadata normalized; in-game verification NOT RUN.";
        }
    }
    private static Payload canonicalPayload(String game,Map<String,byte[]> content)throws Exception{
        require(validId(game),"INVALID_ID");
        require(content!=null && content.size()<=MAX_ENTRIES,"OVERSIZE: payload entries");
        Set<String> aliases=new HashSet<>();
        int total=0;
        for(Map.Entry<String,byte[]> e:content.entrySet()){
            require(filename(e.getKey()),"UNSAFE_NAME: payload");
            require(aliases.add(e.getKey().toLowerCase(Locale.ROOT)),"CORRUPT: case colliding payload");
            require(e.getValue()!=null && e.getValue().length<=MAX_TOTAL-total,"OVERSIZE: payload limit");
            total+=e.getValue().length;
        }
        Map<String,byte[]> ordered=new TreeMap<>(content);
        JSONArray entries=new JSONArray();
        for(Map.Entry<String,byte[]> e:ordered.entrySet())entries.put(new JSONObject().put("name",e.getKey()).put("size",e.getValue().length).put("sha256",sha(e.getValue())));
        byte[] raw=bytes(new JSONObject().put("format","folder-v1").put("game_id",game).put("entries",entries).toString()+"\n");
        require(raw.length<=MAX_MANIFEST,"OVERSIZE: generated manifest");
        return new Payload(manifest(raw,game),ordered);
    }
    private static Payload fixture(int variant)throws Exception{
        Map<String,byte[]> content=new LinkedHashMap<>();
        content.put("DATA.BIN",new byte[]{0,(byte)255,13,10,(byte)variant});
        content.put("META.DAT",bytes("synthetic fixture "+variant+(char)0));
        return canonicalPayload("TEST-00001",content);
    }
    public String createFixture(String slot)throws Exception{
        synchronized(LOCK){
            require("fixture".equals(slotName(slot)),"TEST_SCOPE: use named fixture slot");
            return publish(slot(slot),fixture(65));
        }
    }
    public String selfTest()throws Exception{
        synchronized(LOCK){
            AndroidSaveStore test=new AndroidSaveStore(context,new File(folder(new File(context.getFilesDir(),"save-selftest-v1")),uuid()));
            File s=test.slot("fixture");
            Payload a=fixture(65),b=fixture(66);
            publish(s,a);String backup=test.backup("fixture");publish(s,b);
            require(Arrays.equals(load(s,currentPointer(s)).files.get("DATA.BIN"),b.files.get("DATA.BIN")),"TEST_FAIL: new generation");
            test.restore("fixture",backup);
            require(Arrays.equals(load(s,currentPointer(s)).files.get("DATA.BIN"),a.files.get("DATA.BIN")),"TEST_FAIL: restore");
            try{manifest(a.m.raw,"SCUS-97328");throw new IllegalStateException("TEST_FAIL: wrong region accepted");}catch(IOException expected){require(expected.getMessage().contains("REGION"),"TEST_FAIL: wrong rejection");}
            int codecCases=AndroidPsuFormat.selfTest();
            File ps=test.slot("psu-fixture");
            byte[] psuA=AndroidPsuFormat.encode("TEST-00001",a.files,"TEST-00001");
            byte[] psuB=AndroidPsuFormat.encode("TEST-00001",b.files,"TEST-00001");
            publish(ps,canonicalPsuPayload(psuA,"TEST-00001"));
            String psuBackup=test.backup("psu-fixture");
            publish(ps,canonicalPsuPayload(psuB,"TEST-00001"));
            require(AndroidPsuFormat.samePayload(load(ps,currentPointer(ps)).files,b.files),"TEST_FAIL: PSU import generation");
            test.restore("psu-fixture",psuBackup);
            Payload restored=load(ps,currentPointer(ps));
            require(AndroidPsuFormat.samePayload(restored.files,a.files),"TEST_FAIL: PSU restore");
            byte[] restoredPsu=AndroidPsuFormat.encode("TEST-00001",restored.files,"TEST-00001");
            require(Arrays.equals(psuA,restoredPsu),"TEST_FAIL: normalized PSU re-export");
            Pointer beforeBad=currentPointer(ps);
            try{
                publish(ps,canonicalPsuPayload(Arrays.copyOf(psuA,psuA.length-1),"TEST-00001"));
                throw new IllegalStateException("TEST_FAIL: truncated PSU accepted");
            }catch(IOException expected){require(expected.getMessage().startsWith("CORRUPT:"),"TEST_FAIL: bad PSU rejection");}
            require(currentPointer(ps).generation.equals(beforeBad.generation),"TEST_FAIL: malformed PSU changed generation");
            return "PASS: internal synthetic generation/backup/restore/region rejection; PSU codec "+
                    codecCases+" cases, transactional import/restore/normalized re-export + malformed rejection; "+
                    "SAF export/import, genuine saves and game compatibility NOT RUN.";
        }
    }
}
