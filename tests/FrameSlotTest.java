package org.dot.ps2kit;

import java.util.Arrays;

public final class FrameSlotTest {
    private static void rejected(byte[] data) throws Exception {
        try { FrameSlot.decode(data); }
        catch(IllegalArgumentException expected){return;}
        throw new AssertionError("corrupt slot accepted");
    }
    public static void main(String[] args) throws Exception {
        for(int i=0;i<=24;i++){
            byte[] frame=new byte[2560];
            frame[i]=1;
            byte[] data=FrameSlot.encode(i,frame);
            if(FrameSlot.decode(data)!=i)throw new AssertionError("axis");
            for(int j=0;j<data.length;j++){
                data[j]^=1;
                rejected(data);
                data[j]^=1;
            }
            rejected(Arrays.copyOf(data,69));
            rejected(Arrays.copyOf(data,71));
            frame[i]=2;
            if(Arrays.equals(data,FrameSlot.encode(i,frame)))throw new AssertionError("pixel change missed");
        }
        System.out.println("PASS 25 slots and 1800 corrupted or wrong-sized inputs");
    }
}
