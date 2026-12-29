package org.dot.ps2kit;

import android.content.Context;
import android.content.ContentResolver;
import android.content.UriPermission;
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
    private static final class PsuExport {
        final String name;
        final Uri uri;
        final byte[] archive;
        PsuExport(String name, Uri uri, byte[] archive) {
            this.name=name; this.uri=uri; this.archive=archive;
        }
    }
    private PsuExport exportPsuArtifact(String slot,Uri savegameDir,String rootName,String name)throws Exception{
        validateSaf(savegameDir,true); File s=slot(slot); Payload p=load(s,currentPointer(s));
        // Explicit root name is mandatory. Both ordinary export and synthetic
        // roundtrip share this actual provider write/parse/readback path.
        byte[] raw=AndroidPsuFormat.encode(rootName,p.files,p.m.game);
        try{
            Uri out=output(savegameDir,name,raw);
            byte[] observed=bounded(resolver.openInputStream(out),AndroidPsuFormat.MAX_CONTAINER);
            AndroidPsuFormat.Psu readback=AndroidPsuFormat.parse(observed,p.m.game);
            require(Arrays.equals(raw,observed) && readback.root.equals(rootName) &&
                    AndroidPsuFormat.samePayload(p.files,readback.files),
                    "HASH_MISMATCH: PSU exported payload or bytes");
            return new PsuExport(name,out,observed);
        }catch(Exception e){
            throw new IOException("EXPORT_INCOMPLETE: new target "+name+
                    " may be incomplete; original source and slot unchanged. "+e.getMessage(),e);
        }
    }
    public String exportPsu(String slot,Uri savegameDir,String rootName)throws Exception{
        synchronized(LOCK){
            String name="PS2Kit-"+slotName(slot)+"-"+uuid()+".psu";
            PsuExport artifact=exportPsuArtifact(slot,savegameDir,rootName,name);
            return "Exported "+artifact.name+"; restricted PSU payload readback verified, archive metadata normalized; in-game verification NOT RUN.";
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
    // External QA owns only a fresh, bounded app-private run and a single
    // UUID-named synthetic file in the exact granted savegame directory.
    // No ordinary slot, user file, game directory, or prior test is opened.
    private static final int MAX_EXTERNAL_QA_RUNS=32;
    private static final int MAX_EXTERNAL_QA_CHILDREN=10000;
    private void validateExternalQaGrant(Uri savegameDir)throws Exception{
        validateSaf(savegameDir,true);
        Uri tree=DocumentsContract.buildTreeDocumentUri(savegameDir.getAuthority(),ROOT_ID);
        boolean readWrite=false;
        for(UriPermission grant:resolver.getPersistedUriPermissions()){
            if(tree.equals(grant.getUri()) && grant.isReadPermission() && grant.isWritePermission()){
                readWrite=true;break;
            }
        }
        require(readWrite,"ACCESS_SCOPE: persisted read/write grant to gt4-native required");
        try(Cursor c=resolver.query(savegameDir,new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                        DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                        DocumentsContract.Document.COLUMN_MIME_TYPE},null,null,null)){
            require(c!=null && c.moveToFirst(),"ACCESS_ERROR: savegame directory unavailable");
            require(SAVE_ID.equals(c.getString(0)) && "savegame".equals(c.getString(1)) &&
                    DIRECTORY.equals(c.getString(2)) && !c.moveToNext(),
                    "ACCESS_SCOPE: expected exact savegame directory identity");
        }
    }
    private void requireNewQaName(Uri savegameDir,String name)throws Exception{
        // Read only names/IDs of direct children to rule out a pre-existing
        // destination; never open their content. UUID plus createDocument's
        // create-new semantics and the exact returned ID guard the target.
        validateSaf(savegameDir,true);
        Uri children=DocumentsContract.buildChildDocumentsUriUsingTree(savegameDir,SAVE_ID);
        try(Cursor c=resolver.query(children,new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                        DocumentsContract.Document.COLUMN_DISPLAY_NAME},null,null,null)){
            require(c!=null,"ACCESS_ERROR: cannot preflight synthetic export name");
            int count=0;
            while(c.moveToNext()){
                require(count++<MAX_EXTERNAL_QA_CHILDREN,"OVERSIZE: savegame child listing limit");
                String id=c.getString(0), existing=c.getString(1);
                require(id!=null && existing!=null && id.equals(SAVE_ID+"/"+existing),
                        "ACCESS_SCOPE: malformed child document identity");
                require(!name.equalsIgnoreCase(existing) && !(SAVE_ID+"/"+name).equalsIgnoreCase(id),
                        "TEST_SCOPE: generated synthetic export name already exists");
            }
        }
    }
    private static void samePointer(Pointer expected,Pointer observed,String label)throws IOException{
        require(expected!=null && observed!=null && expected.generation.equals(observed.generation) &&
                expected.digest.equals(observed.digest) && expected.game.equals(observed.game),
                "TEST_FAIL: "+label+" pointer differs");
    }
    private static void requirePayload(Payload payload,Map<String,byte[]> expected,String label)throws IOException{
        require(payload!=null && "TEST-00001".equals(payload.m.game) &&
                AndroidPsuFormat.samePayload(payload.files,expected),
                "TEST_FAIL: "+label+" payload differs");
    }
    private static byte[] pointerBytes(File slot)throws Exception{
        return bounded(new AtomicFile(pointerFile(slot)).openRead(),4096);
    }
    public String externalSyntheticRoundtrip(Uri savegameDir)throws IOException{
        synchronized(LOCK){
            final String runId=uuid();
            final String archiveName="PS2Kit-SELFTEST-"+runId+".psu";
            final String sourceSlot="src-"+runId.substring(0,16);
            final String targetSlot="dst-"+runId.substring(0,16);
            final String testId="TEST-00001";
            StringBuilder receipt=new StringBuilder("EXTERNAL SYNTHETIC PSU QA\nRun "+runId+
                    "\nSource "+sourceSlot+", target "+targetSlot+"\n");
            String step="scope/grant";
            File run=null;
            boolean exportAttempted=false;
            try{
                validateExternalQaGrant(savegameDir);
                requireNewQaName(savegameDir,archiveName);
                receipt.append("PASS: exact persisted SAF grant and unused synthetic destination\n");

                step="isolated source generation";
                File base=folder(new File(context.getFilesDir(),"save-saf-selftest-v1"));
                String[] priorRuns=base.list();
                require(priorRuns!=null && priorRuns.length<MAX_EXTERNAL_QA_RUNS,
                        "TEST_LIMIT: isolated QA run retention limit reached (no automatic deletion)");
                run=new File(base,runId);
                require(run.mkdir(),"TEST_SCOPE: new isolated run directory already exists or unavailable");
                require(run.getCanonicalFile().equals(new File(base.getCanonicalFile(),runId)),
                        "TEST_SCOPE: unexpected run directory link");
                AndroidSaveStore test=new AndroidSaveStore(context,run);
                File source=test.slot(sourceSlot), target=test.slot(targetSlot);
                require(currentPointer(source)==null && currentPointer(target)==null,
                        "TEST_SCOPE: synthetic slots must be empty");
                Map<String,byte[]> expected=ExternalSaveFixtureEvidence.expected(65);
                Map<String,byte[]> changed=ExternalSaveFixtureEvidence.expected(66);
                Payload authored=fixture(65);
                requirePayload(authored,expected,"authored source");
                publish(source,authored);
                Pointer sourceBefore=currentPointer(source);
                byte[] originalPointer=pointerBytes(source);
                byte[] originalManifest=load(source,sourceBefore).m.raw.clone();
                requirePayload(load(source,sourceBefore),expected,"source generation");
                receipt.append("PASS: fresh isolated source generation ").append(sourceBefore.generation).append('\n');

                step="SAF export and independent readback";
                requireNewQaName(savegameDir,archiveName);
                exportAttempted=true;
                PsuExport exported=test.exportPsuArtifact(sourceSlot,savegameDir,testId,archiveName);
                byte[] externalBefore=bounded(resolver.openInputStream(exported.uri),AndroidPsuFormat.MAX_CONTAINER);
                require(Arrays.equals(exported.archive,externalBefore),"TEST_FAIL: external export bytes changed");
                ExternalSaveFixtureEvidence.verify(externalBefore,65);
                String archiveDigest=sha(externalBefore);
                receipt.append("PASS: new SAF PSU ").append(archiveName).append(" (")
                    .append(externalBefore.length).append(" bytes), SHA256=").append(archiveDigest)
                    .append("; independent root/record/offset/payload oracle matched\n");

                step="distinct SAF import";
                require(currentPointer(target)==null,"TEST_SCOPE: synthetic target must remain empty before import");
                test.importPsu(exported.uri,targetSlot,testId);
                Pointer imported=currentPointer(target);
                require(imported!=null && !imported.generation.equals(sourceBefore.generation),
                        "TEST_FAIL: distinct imported generation");
                requirePayload(load(target,imported),expected,"imported slot");
                receipt.append("PASS: SAF reimport to distinct slot; generation ").append(imported.generation).append('\n');

                step="backup";
                String backupId=test.backup(targetSlot);
                Pointer backedUp=pointer(readLocal(new File(new File(target,"backups"),backupId+".json"),4096));
                samePointer(imported,backedUp,"explicit backup");
                receipt.append("PASS: verified backup ").append(backupId).append('\n');

                step="changed synthetic generation";
                Payload modified=fixture(66);
                requirePayload(modified,changed,"changed fixture");
                require(!AndroidPsuFormat.samePayload(expected,changed),"TEST_FAIL: unchanged variant");
                publish(target,modified);
                Pointer modifiedPointer=currentPointer(target);
                require(modifiedPointer!=null && !modifiedPointer.generation.equals(imported.generation),
                        "TEST_FAIL: changed generation identity");
                requirePayload(load(target,modifiedPointer),changed,"changed generation");
                receipt.append("PASS: changed valid synthetic generation ").append(modifiedPointer.generation).append('\n');

                step="restore";
                test.restore(targetSlot,backupId);
                samePointer(imported,currentPointer(target),"restored target");
                requirePayload(load(target,currentPointer(target)),expected,"restored target");
                receipt.append("PASS: restored original imported generation and exact payload\n");

                step="source/archive non-mutation";
                samePointer(sourceBefore,currentPointer(source),"original source");
                require(Arrays.equals(originalPointer,pointerBytes(source)),"TEST_FAIL: source pointer bytes changed");
                Payload sourceAfter=load(source,currentPointer(source));
                require(Arrays.equals(originalManifest,sourceAfter.m.raw),"TEST_FAIL: source manifest changed");
                requirePayload(sourceAfter,expected,"original source");
                byte[] externalAfter=bounded(resolver.openInputStream(exported.uri),AndroidPsuFormat.MAX_CONTAINER);
                require(Arrays.equals(externalBefore,externalAfter) && archiveDigest.equals(sha(externalAfter)),
                        "TEST_FAIL: original exported archive changed");
                ExternalSaveFixtureEvidence.verify(externalAfter,65);
                receipt.append("PASS: source pointer/manifest/payload and external archive bytes unchanged\n");

                step="private receipt";
                // Overall PASS is returned only after the receipt is written
                // and read back; a failed receipt must not display PASS.
                String completed=receipt.toString()+"PASS: complete external synthetic PSU roundtrip.\n"+
                        "Synthetic export retained in savegame; app-private QA run retained.\n"+
                        "Genuine saves, retail game compatibility, and in-game verification NOT RUN.";
                byte[] proof=bytes(completed);
                File proofFile=new File(run,"result.txt");
                writeNew(proofFile,proof);
                require(Arrays.equals(proof,readLocal(proofFile,8192)),"TEST_FAIL: receipt readback");
                return completed;
            }catch(Exception e){
                // Report only completed checks. Do not claim non-mutation or
                // cleanup if their verification was not reached. Leave the
                // unique artifact/run for inspection; never remove user data.
                throw new IOException(receipt.append("FAIL: ").append(step).append(" — ")
                        .append(e.getClass().getSimpleName()).append(": ").append(e.getMessage())
                        .append("\nRemaining checks NOT RUN or not verified. ")
                        .append(exportAttempted?"Synthetic output may remain: "+archiveName+". ":"No synthetic external write attempted. ")
                        .append(run!=null?"Isolated run retained if created. ":"")
                        .append("Genuine save/game compatibility NOT RUN.").toString(),e);
            }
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
