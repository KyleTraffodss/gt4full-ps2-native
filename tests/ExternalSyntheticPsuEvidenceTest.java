package org.dot.ps2kit;

import java.io.IOException;
import java.util.Arrays;
import java.util.Map;

/** JDK-only oracle tests; no actual Android or SAF claims. */
public final class ExternalSyntheticPsuEvidenceTest {
    private static void check(boolean ok,String why) { if(!ok)throw new AssertionError(why); }
    private interface Rejected { void run() throws Exception; }
    private static void reject(Rejected fn) throws Exception {
        try{fn.run();}catch(IOException expected){
            check(expected.getMessage().startsWith("TEST_FAIL: independent synthetic PSU"),"explicit test oracle failure");
            return;
        }
        throw new AssertionError("expected independent oracle rejection");
    }
    public static void main(String[] args)throws Exception {
        Map<String,byte[]> a=ExternalSaveFixtureEvidence.expected(65), b=ExternalSaveFixtureEvidence.expected(66);
        check(a.get("DATA.BIN").length==5 && a.get("META.DAT").length==21,"fixture dimensions");
        check(!Arrays.equals(a.get("DATA.BIN"),b.get("DATA.BIN")),"fixture variant change");
        byte[] original=AndroidPsuFormat.encode("TEST-00001",a,"TEST-00001");
        byte[] changed=AndroidPsuFormat.encode("TEST-00001",b,"TEST-00001");
        ExternalSaveFixtureEvidence.verify(original,65);
        ExternalSaveFixtureEvidence.verify(changed,66);
        reject(()->ExternalSaveFixtureEvidence.verify(original,66));
        reject(()->ExternalSaveFixtureEvidence.verify(Arrays.copyOf(original,4597),65));
        // Corrupt separate root, mode, count, name, payload and padding.
        int[] offsets={64,0,4,1536+64,2048+4,2048+5,3584+9,4607};
        for(int off:offsets){
            byte[] corrupt=original.clone();corrupt[off]^=1;
            reject(()->ExternalSaveFixtureEvidence.verify(corrupt,65));
        }
        reject(()->ExternalSaveFixtureEvidence.verify(original,67));
        System.out.println("PASS ExternalSyntheticPsuEvidence: 2 positive normalized synthetic exports + 11 independent rejections");
    }
}
