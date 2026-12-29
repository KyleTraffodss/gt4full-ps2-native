package org.dot.ps2kit;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Independent fixed-layout oracle for this toolkit's two-file TEST-00001
 * authored QA fixture. Intentionally separate from production PSU codec
 * (no calls to AndroidPsuFormat). Does not accept arbitrary PSU archives.
 */
final class ExternalSaveFixtureEvidence {
    private ExternalSaveFixtureEvidence() {}

    static Map<String,byte[]> expected(int variant) throws IOException {
        require(variant == 65 || variant == 66, "invalid synthetic variant");
        Map<String,byte[]> files=new LinkedHashMap<>();
        files.put("DATA.BIN",new byte[]{0,(byte)0xff,13,10,(byte)variant});
        // Explicit independent literals, including final NUL.
        files.put("META.DAT",(variant==65?"synthetic fixture 65\0":"synthetic fixture 66\0")
                .getBytes(StandardCharsets.US_ASCII));
        return files;
    }

    private static void require(boolean condition,String message) throws IOException {
        if(!condition)throw new IOException("TEST_FAIL: independent synthetic PSU "+message);
    }
    private static int u16(byte[] b,int off) {
        return (b[off]&255)|((b[off+1]&255)<<8);
    }
    private static long u32(byte[] b,int off) {
        return (b[off]&255L)|((b[off+1]&255L)<<8)|((b[off+2]&255L)<<16)|((b[off+3]&255L)<<24);
    }
    private static void zeros(byte[] b,int start,int end,String label) throws IOException {
        for(int i=start;i<end;i++) require(b[i]==0,label+" nonzero padding");
    }
    private static void record(byte[] b,int off,int mode,long count,String name) throws IOException {
        require(u16(b,off)==mode,name+" mode");
        require(u32(b,off+4)==count,name+" length/count");
        byte[] expectedName=name.getBytes(StandardCharsets.US_ASCII);
        require(Arrays.equals(Arrays.copyOfRange(b,off+64,off+64+expectedName.length),expectedName),
                name+" record name");
        zeros(b,off+64+expectedName.length,off+96,name+" name");
    }
    private static void payload(byte[] archive,int off,int end,byte[] expected,String name)throws IOException {
        require(Arrays.equals(Arrays.copyOfRange(archive,off,off+expected.length),expected),name+" payload");
        zeros(archive,off+expected.length,end,name+" payload");
    }

    static void verify(byte[] archive,int variant) throws IOException {
        Map<String,byte[]> files=expected(variant);
        // Fixed 512-byte record and 1024-byte cluster boundaries are
        // hand-calculated for these exact 5-byte and 21-byte authored files.
        require(archive!=null && archive.length==4608,"archive size");
        record(archive,0,0x8427,4,"TEST-00001");
        record(archive,512,0x8427,0,".");
        record(archive,1024,0x8427,0,"..");
        record(archive,1536,0x8417,5,"DATA.BIN");
        payload(archive,2048,3072,files.get("DATA.BIN"),"DATA.BIN");
        record(archive,3072,0x8417,21,"META.DAT");
        payload(archive,3584,4608,files.get("META.DAT"),"META.DAT");
    }
}
