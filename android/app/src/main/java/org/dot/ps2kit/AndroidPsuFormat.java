package org.dot.ps2kit;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.HashSet;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Restricted flat EMS/PSU payload codec. Original Java implementation of the
 * independently tested desktop layout in tools/psu_format.py (see W3_PSU.md).
 * No retail game decoding, save modification, or in-game compatibility claim.
 */
final class AndroidPsuFormat {
    static final int RECORD = 512, CLUSTER = 1024;
    static final int MAX_PAYLOAD = 8 * 1024 * 1024, MAX_ENTRIES = 1024;
    static final int MAX_CONTAINER = MAX_PAYLOAD + MAX_ENTRIES * (RECORD + CLUSTER - 1) + 3 * RECORD;
    private static final int EXISTS = 0x8000, FILE = 0x10, DIRECTORY = 0x20;
    private static final int TYPE_MASK = EXISTS | FILE | DIRECTORY;
    private static final int ALLOWED_FLAGS = TYPE_MASK | 0x0007 | 0x0400;
    private static final int DIR_MODE = EXISTS | DIRECTORY | 0x0407, FILE_MODE = EXISTS | FILE | 0x0407;
    private static final byte[] TIMESTAMP = {0,0,0,0,1,1,(byte)0xe4,0x07}; // 2020-01-01 JST, normalized
    private static final Pattern ROOT_NAME = Pattern.compile("BA(SCUS|SLUS)-([0-9]{5})(?:[A-Z0-9_-]*)");

    static final class Psu {
        final String root, gameId;
        final Map<String, byte[]> files;
        Psu(String root, String gameId, Map<String, byte[]> files) {
            this.root = root; this.gameId = gameId; this.files = files;
        }
    }
    private static final class RecordEntry {
        final long length; final String name;
        RecordEntry(long length, String name) { this.length = length; this.name = name; }
    }
    private static void require(boolean ok, String code, String detail) throws IOException {
        if (!ok) throw new IOException(code + ": " + detail);
    }
    private static boolean validId(String id) { return id != null && id.matches("[A-Z]{4}-[0-9]{5}"); }
    private static boolean reserved(String name) {
        String head = name.split("[.]",2)[0].toUpperCase(Locale.ROOT);
        return head.matches("CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]");
    }
    private static String nameKey(String name) throws IOException {
        require(name != null && name.length() >= 1 && name.length() <= 32, "UNSAFE_NAME","invalid PSU name length");
        require(!name.equals(".") && !name.equals("..") && !name.endsWith(".") && !name.endsWith(" ") &&
                !reserved(name) && !name.equalsIgnoreCase("save-manifest.json"), "UNSAFE_NAME","unsafe PSU name");
        for (int i=0; i<name.length(); i++) {
            char ch=name.charAt(i);
            require(ch>=32 && ch<127 && "/\\:<>\"|?*".indexOf(ch)<0,"UNSAFE_NAME","invalid name character");
        }
        return name.toLowerCase(Locale.ROOT);
    }
    private static String gameId(String root) throws IOException {
        nameKey(root);
        if ("TEST-00001".equals(root)) return root;
        Matcher m=ROOT_NAME.matcher(root);
        require(m.matches(),"REGION_UNKNOWN","unrecognized PSU root name");
        return m.group(1)+"-"+m.group(2);
    }
    private static int unsigned16(byte[] data, int off) {
        return (data[off]&255) | ((data[off+1]&255)<<8);
    }
    private static long unsigned32(byte[] data,int off) {
        return (data[off]&255L) | ((data[off+1]&255L)<<8) |
                ((data[off+2]&255L)<<16) | ((data[off+3]&255L)<<24);
    }
    private static boolean zero(byte[] data,int from,int to) {
        for (int i=from; i<to; i++) if(data[i]!=0) return false;
        return true;
    }
    private static RecordEntry readRecord(byte[] data,int off,int kind,String dot) throws IOException {
        require(off>=0 && off<=data.length-RECORD, "CORRUPT","truncated PSU directory record");
        int mode=unsigned16(data,off); long len=unsigned32(data,off+4);
        require((mode&TYPE_MASK)==(EXISTS|kind),"CORRUPT","unexpected PSU entry type or unavailable entry");
        require((mode&~ALLOWED_FLAGS)==0,"UNSUPPORTED","unsupported PS2 entry mode flags");
        int start=off+0x40, limit=off+0x60, end=start;
        while(end<limit && data[end]!=0) {
            require((data[end]&0x80)==0,"UNSAFE_NAME","unsupported PSU name encoding");
            end++;
        }
        require(zero(data,end,limit),"CORRUPT","nonzero padding after PSU name terminator");
        require(zero(data,off+0x60,off+RECORD),"UNSUPPORTED","extended PSU entry area not supported");
        require(zero(data,off+0x24,off+0x40),"UNSUPPORTED","reserved PSU entry bytes not supported");
        String name=new String(data,start,end-start,StandardCharsets.US_ASCII);
        if(dot!=null) {
            require(dot.equals(name)&&len==0,"CORRUPT","invalid PSU dot record");
        } else nameKey(name);
        return new RecordEntry(len,name);
    }

    static Psu parse(byte[] data,String expectedId)throws IOException {
        require(data!=null,"CORRUPT","missing PSU bytes");
        require(data.length<=MAX_CONTAINER,"OVERSIZE","PSU container limit");
        require(data.length>=RECORD && (unsigned16(data,0)&TYPE_MASK)==(EXISTS|DIRECTORY) &&
                unsigned32(data,4)>=2,"UNSUPPORTED","no supported PSU structural header");
        RecordEntry root=readRecord(data,0,DIRECTORY,null);
        String declared=gameId(root.name);
        require(validId(expectedId),"INVALID_ID","expected ID must match AAAA-00000");
        require(declared.equals(expectedId),"REGION_MISMATCH","PSU root ID differs from expected ID");
        long count=root.length-2;
        require(count<=MAX_ENTRIES,"OVERSIZE","PSU entry count");
        readRecord(data,RECORD,DIRECTORY,".");
        readRecord(data,2*RECORD,DIRECTORY,"..");
        int off=3*RECORD,total=0;
        Map<String,byte[]> files=new LinkedHashMap<>();
        Set<String> names=new HashSet<>();
        for(int i=0;i<(int)count;i++) {
            RecordEntry item=readRecord(data,off,FILE,null);
            require(names.add(nameKey(item.name)),"DUPLICATE_NAME","duplicate/case colliding PSU file");
            off+=RECORD;
            require(item.length<=MAX_PAYLOAD-total,"OVERSIZE","PSU payload limit");
            int length=(int)item.length;
            total+=length;
            long padded=(long)off+((length+CLUSTER-1L)/CLUSTER)*CLUSTER;
            require(padded<=data.length,"CORRUPT","truncated PSU file payload or padding");
            int end=off+length;
            require(zero(data,end,(int)padded),"UNSUPPORTED","nonzero PSU payload padding");
            files.put(item.name,Arrays.copyOfRange(data,off,end));
            off=(int)padded;
        }
        require(off==data.length,"CORRUPT","trailing bytes after PSU entries");
        return new Psu(root.name,declared,files);
    }

    private static void put16(byte[] data,int off,int v) { data[off]=(byte)v;data[off+1]=(byte)(v>>>8); }
    private static void put32(byte[] data,int off,int v) {
        for(int i=0;i<4;i++)data[off+i]=(byte)(v>>>(i*8));
    }
    private static byte[] record(int mode,int size,String name) {
        byte[] data=new byte[RECORD];
        put16(data,0,mode);put32(data,4,size);
        System.arraycopy(TIMESTAMP,0,data,8,TIMESTAMP.length);
        System.arraycopy(TIMESTAMP,0,data,0x18,TIMESTAMP.length);
        byte[] encoded=name.getBytes(StandardCharsets.US_ASCII);
        System.arraycopy(encoded,0,data,0x40,encoded.length);
        return data;
    }
    private static void append(ByteArrayOutputStream out,byte[] data) {
        out.write(data,0,data.length);
    }
    static byte[] encode(String root,Map<String,byte[]> files,String expectedId)throws IOException {
        String id=gameId(root);
        require(validId(expectedId),"INVALID_ID","expected ID must match AAAA-00000");
        require(id.equals(expectedId),"REGION_MISMATCH","requested PSU root differs from slot ID");
        require(files!=null && files.size()<=MAX_ENTRIES,"OVERSIZE","invalid or oversized payload map");
        int total=0,length=3*RECORD;
        Set<String> names=new HashSet<>();
        for(Map.Entry<String,byte[]> item:files.entrySet()) {
            require(names.add(nameKey(item.getKey())),"DUPLICATE_NAME","duplicate/case colliding PSU file");
            byte[] value=item.getValue();
            require(value!=null,"CORRUPT","null payload");
            require(value.length<=MAX_PAYLOAD-total,"OVERSIZE","PSU payload limit");
            total+=value.length;
            length+=RECORD+((value.length+CLUSTER-1)/CLUSTER)*CLUSTER;
        }
        require(length<=MAX_CONTAINER,"OVERSIZE","PSU container limit");
        ByteArrayOutputStream out=new ByteArrayOutputStream(length);
        append(out,record(DIR_MODE,files.size()+2,root));
        append(out,record(DIR_MODE,0,"."));
        append(out,record(DIR_MODE,0,".."));
        for(Map.Entry<String,byte[]> item:new TreeMap<>(files).entrySet()) {
            byte[] value=item.getValue();
            append(out,record(FILE_MODE,value.length,item.getKey()));
            append(out,value);
            append(out,new byte[(CLUSTER-value.length%CLUSTER)%CLUSTER]);
        }
        return out.toByteArray();
    }
    static boolean samePayload(Map<String,byte[]> a,Map<String,byte[]> b) {
        if(!a.keySet().equals(b.keySet()))return false;
        for(String key:a.keySet()) if(!Arrays.equals(a.get(key),b.get(key)))return false;
        return true;
    }

    // Independent authored fixture: literal record offsets/mode constants and
    // deterministic payloads, not generated by the production encoder.
    private static byte[] manualRecord(int mode,int count,String name) {
        byte[] data=new byte[512];
        data[0]=(byte)mode;data[1]=(byte)(mode/256);
        data[4]=(byte)count;data[5]=(byte)(count/256);
        data[6]=(byte)(count/65536);data[7]=(byte)(count/16777216);
        byte[] ascii=name.getBytes(StandardCharsets.US_ASCII);
        System.arraycopy(ascii,0,data,64,ascii.length);
        return data;
    }
    private static Map<String,byte[]> boundaryPayload() {
        Map<String,byte[]> result=new LinkedHashMap<>();
        int[] sizes={0,1,1023,1024,1025};
        for(int i=0;i<sizes.length;i++) {
            byte[] value=new byte[sizes[i]];
            for(int j=0;j<value.length;j++)value[j]=(byte)((j*37+i*11)&255);
            result.put("F"+i+".BIN",value);
        }
        return result;
    }
    private static byte[] independentFixture(String root) {
        Map<String,byte[]> content=boundaryPayload();
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        append(out,manualRecord(0x8427,7,root));
        append(out,manualRecord(0x8427,0,"."));
        append(out,manualRecord(0x8427,0,".."));
        for(Map.Entry<String,byte[]> e:content.entrySet()) {
            byte[] value=e.getValue();
            append(out,manualRecord(0x8417,value.length,e.getKey()));
            append(out,value);
            int remaining=value.length%1024;
            if(remaining!=0)append(out,new byte[1024-remaining]);
        }
        return out.toByteArray();
    }
    private interface Check { void run()throws IOException; }
    private static void rejected(String code,Check action)throws IOException {
        try { action.run(); }
        catch(IOException e) {
            require(e.getMessage().startsWith(code+":"),"TEST_FAIL","expected "+code+" but got "+e.getMessage());
            return;
        }
        throw new IOException("TEST_FAIL: expected "+code+" rejection");
    }
    static int selfTest()throws IOException {
        int pass=0;
        final byte[] input=independentFixture("TEST-00001");
        final Map<String,byte[]> expected=boundaryPayload();
        Psu decoded=parse(input,"TEST-00001");
        require(decoded.root.equals("TEST-00001") && samePayload(expected,decoded.files),"TEST_FAIL","boundary fixture");
        pass++;
        byte[] encoded=encode(decoded.root,decoded.files,decoded.gameId);
        Psu roundtrip=parse(encoded,"TEST-00001");
        require(samePayload(expected,roundtrip.files) && !Arrays.equals(input,encoded),"TEST_FAIL","normalized payload roundtrip");
        pass++;
        Map<String,byte[]> reversed=new LinkedHashMap<>();
        java.util.ArrayList<String> keys=new java.util.ArrayList<>(expected.keySet());
        java.util.Collections.reverse(keys);
        for(String key:keys)reversed.put(key,expected.get(key));
        require(Arrays.equals(encoded,encode("TEST-00001",reversed,"TEST-00001")),"TEST_FAIL","deterministic export order");
        pass++;
        final byte[] candidate=independentFixture("BASCUS-97328GAMEDATA");
        require(parse(candidate,"SCUS-97328").gameId.equals("SCUS-97328"),"TEST_FAIL","candidate declared ID only");
        pass++;
        rejected("REGION_MISMATCH",()->parse(candidate,"SLUS-00001"));pass++;
        rejected("REGION_UNKNOWN",()->parse(independentFixture("BESCES-00001"),"SCUS-97328"));pass++;
        rejected("UNSUPPORTED",()->parse(new byte[511],"TEST-00001"));pass++;
        final byte[] protectedFlag=input.clone(); protectedFlag[1]|=0x20;
        rejected("UNSUPPORTED",()->parse(protectedFlag,"TEST-00001"));pass++;
        final byte[] tooMany=input.clone();put32(tooMany,4,1027);
        rejected("OVERSIZE",()->parse(tooMany,"TEST-00001"));pass++;
        final byte[] tooLarge=input.clone();put32(tooLarge,3*512+4,-1);
        rejected("OVERSIZE",()->parse(tooLarge,"TEST-00001"));pass++;
        final byte[] badDot=input.clone();badDot[512+64]='x';
        rejected("CORRUPT",()->parse(badDot,"TEST-00001"));pass++;
        final byte[] reserved=input.clone();reserved[0x24]=1;
        rejected("UNSUPPORTED",()->parse(reserved,"TEST-00001"));pass++;
        final byte[] extended=input.clone();extended[0x60]=1;
        rejected("UNSUPPORTED",()->parse(extended,"TEST-00001"));pass++;
        final byte[] duplicate=input.clone();
        // F0 length zero -> F1 record starts at 4*512.
        duplicate[4*512+64]='f';duplicate[4*512+65]='0';
        rejected("DUPLICATE_NAME",()->parse(duplicate,"TEST-00001"));pass++;
        final byte[] badPadding=input.clone();badPadding[5*512+1]=1;
        rejected("UNSUPPORTED",()->parse(badPadding,"TEST-00001"));pass++;
        final byte[] unsafe=input.clone();unsafe[3*512+64]='/';
        rejected("UNSAFE_NAME",()->parse(unsafe,"TEST-00001"));pass++;
        rejected("CORRUPT",()->parse(Arrays.copyOf(input,input.length-1),"TEST-00001"));pass++;
        rejected("CORRUPT",()->parse(Arrays.copyOf(input,input.length+1),"TEST-00001"));pass++;
        rejected("REGION_MISMATCH",()->encode("BASCUS-97328GAMEDATA",expected,"TEST-00001"));pass++;
        return pass;
    }
}
