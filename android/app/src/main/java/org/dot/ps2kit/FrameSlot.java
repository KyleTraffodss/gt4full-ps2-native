package org.dot.ps2kit;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;

/** App-private v1 demo slot. A checksum detects accidental corruption only. */
final class FrameSlot {
    static final int SIZE=70;
    static byte[] encode(int x,byte[] rgba) throws NoSuchAlgorithmException {
        if(x<0||x>24||rgba==null||rgba.length!=2560)throw new IllegalArgumentException("Invalid frame");
        byte[] data=new byte[SIZE];
        data[0]='A';data[1]='O';data[2]='T';data[3]='F';data[4]=1;data[5]=(byte)x;
        MessageDigest sha=MessageDigest.getInstance("SHA-256");
        System.arraycopy(sha.digest(rgba),0,data,6,32);
        sha.update(data,0,38);
        System.arraycopy(sha.digest(),0,data,38,32);
        return data;
    }
    static int decode(byte[] data) throws NoSuchAlgorithmException {
        if(data==null||data.length!=SIZE||data[0]!='A'||data[1]!='O'||data[2]!='T'||data[3]!='F'
                ||data[4]!=1||data[5]<0||data[5]>24)
            throw new IllegalArgumentException("Invalid demo slot");
        byte[] checksum=MessageDigest.getInstance("SHA-256").digest(Arrays.copyOf(data,38));
        if(!MessageDigest.isEqual(checksum,Arrays.copyOfRange(data,38,SIZE)))
            throw new IllegalArgumentException("Corrupt demo slot");
        return data[5];
    }
}
