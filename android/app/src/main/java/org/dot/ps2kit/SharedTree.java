package org.dot.ps2kit;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.UUID;
import android.content.UriPermission;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/** Scoped access to one user-selected gt4-native root. No direct filesystem access. */
final class SharedTree {
    private static final String AUTH="com.android.externalstorage.documents";
    static final String ROOT_ID="primary:gt4-native";
    private final ContentResolver resolver;
    private final Uri selected,root,game,savegame;

    static Uri hint(){
        return DocumentsContract.buildDocumentUri(AUTH,ROOT_ID);
    }

    static boolean isExpected(Uri tree){
        try{return tree!=null&&"content".equals(tree.getScheme())&&AUTH.equals(tree.getAuthority())&&
            DocumentsContract.isTreeUri(tree)&&ROOT_ID.equals(DocumentsContract.getTreeDocumentId(tree));}
        catch(IllegalArgumentException e){return false;}
    }

    SharedTree(Context context,Uri tree) throws IOException {
        if(!isExpected(tree))throw new IOException("Select the gt4-native folder in internal shared storage, not its parent");
        resolver=context.getContentResolver();
        selected=tree;
        root=DocumentsContract.buildDocumentUriUsingTree(selected,ROOT_ID);
        requireDirectory(root,"gt4-native");
        game=ensureDirectory(root,"game");
        savegame=ensureDirectory(root,"savegame");
    }
    Uri game(){return game;}
    Uri savegame(){return savegame;}
    Uri tree(){return selected;}

    private void requireDirectory(Uri uri,String expected) throws IOException{
        try(Cursor c=resolver.query(uri,new String[]{Document.COLUMN_DISPLAY_NAME,Document.COLUMN_MIME_TYPE},null,null,null)){
            if(c==null||!c.moveToFirst()||!expected.equals(c.getString(0))||
                !Document.MIME_TYPE_DIR.equals(c.getString(1)))throw new IOException("Directory unavailable or renamed: "+expected);
        }
    }

    private Uri ensureDirectory(Uri parent,String name) throws IOException {
        Uri found=null;
        for(Entry entry:list(parent)){
            if(!name.equalsIgnoreCase(entry.name))continue;
            if(found!=null||!name.equals(entry.name)||!Document.MIME_TYPE_DIR.equals(entry.mime))
                throw new IOException("Ambiguous directory or conflicting file: "+name);
            found=entry.uri;
        }
        if(found==null){
            Uri created=DocumentsContract.createDocument(resolver,parent,Document.MIME_TYPE_DIR,name);
            if(created==null)throw new IOException("Provider did not create "+name);
            for(Entry entry:list(parent)){
                if(name.equalsIgnoreCase(entry.name)){
                    if(found!=null||!name.equals(entry.name)||!Document.MIME_TYPE_DIR.equals(entry.mime))
                        throw new IOException("Provider returned conflicting directory: "+name);
                    found=entry.uri;
                }
            }
            if(found==null)throw new IOException("Created directory not found: "+name);
        }
        requireDirectory(found,name);
        return found;
    }

    /** Explicit export of privately saved synthetic JSON, new UUID only, exact readback. */
    String exportFixtureReport(byte[] raw,int limit) throws IOException {
        if(raw==null||raw.length==0||limit<=0||raw.length>limit)throw new IOException("Invalid export size");
        boolean granted=false;
        for(UriPermission permission:resolver.getPersistedUriPermissions()){
            if(selected.equals(permission.getUri())&&permission.isReadPermission()&&permission.isWritePermission()){granted=true;break;}
        }
        if(!granted)throw new IOException("Persisted read/write gt4-native tree grant required");
        requireDirectory(savegame,"savegame");
        if(!AUTH.equals(savegame.getAuthority())||!(ROOT_ID+"/savegame").equals(DocumentsContract.getDocumentId(savegame)))
            throw new IOException("Unexpected savegame identity");
        String name="PS2Kit-fixture-report-"+UUID.randomUUID()+".json";
        for(Entry e:list(savegame))if(name.equalsIgnoreCase(e.name))throw new IOException("Export name already exists");
        Uri created=DocumentsContract.createDocument(resolver,savegame,"application/json",name);
        String expected=ROOT_ID+"/savegame/"+name;
        if(created==null||!AUTH.equals(created.getAuthority())||!expected.equals(DocumentsContract.getDocumentId(created)))
            throw new IOException("Provider did not create exactly requested report; no bytes written");
        Uri output=null;
        for(Entry e:list(savegame)){
            if(!name.equalsIgnoreCase(e.name))continue;
            if(output!=null||!name.equals(e.name)||Document.MIME_TYPE_DIR.equals(e.mime)||
                !expected.equals(DocumentsContract.getDocumentId(e.uri)))throw new IOException("Unexpected report document identity");
            output=e.uri;
        }
        if(output==null)throw new IOException("Created report not listed");
        try(OutputStream stream=resolver.openOutputStream(output,"w")){
            if(stream==null)throw new IOException("Report output unavailable");
            stream.write(raw);
        }
        byte[] buffer=new byte[4096];int offset=0;
        try(InputStream in=resolver.openInputStream(output)){
            if(in==null)throw new IOException("Report readback unavailable");
            int n;
            while((n=in.read(buffer))!=-1){
                if(n>raw.length-offset)throw new IOException("Export readback longer than original");
                for(int i=0;i<n;i++)if(buffer[i]!=raw[offset+i])throw new IOException("Export readback differs");
                offset+=n;
            }
        }
        if(offset!=raw.length)throw new IOException("Export readback shorter than original");
        return name;
    }

    static final class Entry {
        final Uri uri; final String name,mime; final long size;
        Entry(Uri u,String n,String m,long s){uri=u;name=n;mime=m;size=s;}
        @Override public String toString(){return name+(Document.MIME_TYPE_DIR.equals(mime)?" [folder]":"");}
    }

    List<Entry> list(Uri dir) throws IOException{
        if(!AUTH.equals(dir.getAuthority()))throw new IOException("Wrong document provider");
        String documentId=DocumentsContract.getDocumentId(dir);
        if(!(ROOT_ID.equals(documentId)||documentId.startsWith(ROOT_ID+"/")))
            throw new IOException("Document outside selected tree");
        Uri children=DocumentsContract.buildChildDocumentsUriUsingTree(selected,documentId);
        ArrayList<Entry> out=new ArrayList<>();
        try(Cursor c=resolver.query(children,new String[]{Document.COLUMN_DOCUMENT_ID,Document.COLUMN_DISPLAY_NAME,
                Document.COLUMN_MIME_TYPE,Document.COLUMN_SIZE},null,null,null)){
            if(c==null)throw new IOException("Unable to list selected folder");
            while(c.moveToNext()){
                if(out.size()>=10000)throw new IOException("Too many entries in selected folder (limit 10000)");
                String id=c.getString(0),name=c.getString(1),mime=c.getString(2);
                if(id==null||name==null||mime==null||name.isEmpty()||".".equals(name)||"..".equals(name)||
                    name.indexOf('/')>=0||name.indexOf('\\')>=0||!id.equals(documentId+"/"+name))
                    throw new IOException("Malformed child document identity");
                out.add(new Entry(DocumentsContract.buildDocumentUriUsingTree(selected,id),name,mime,c.isNull(3)?-1L:c.getLong(3)));
            }
        }
        out.sort(Comparator.comparing((Entry e)->e.name,String.CASE_INSENSITIVE_ORDER).thenComparing(e->e.name));
        return Collections.unmodifiableList(out);
    }
}