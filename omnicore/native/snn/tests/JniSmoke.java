import org.omnicore.snn.NativeFabric;
public class JniSmoke {
    private static void require(boolean condition) { if (!condition) throw new AssertionError(); }
    public static void main(String[] args) {
        NativeFabric f = new NativeFabric();
        try {
            long id = f.submit(0,new int[16],8192,1000000000L,1000,500,800);
            require(f.run(160L*1048576,43000,80,false)==3);
            require(f.run(160L*1048576,41000,80,false)==3);
            require(f.run(160L*1048576,39500,80,false)==0);
            int[] out=f.result(0,id);
            require(out.length==39 && out[0]==0);
            for(int i=3;i<39;i++) require(out[i]==0);
            f.release(0,id);
            try { f.result(0,id); throw new AssertionError(); } catch (IllegalStateException expected) { }
            try { f.submit(0,new int[15],8192,1000000L,0,0,0); throw new AssertionError(); } catch (IllegalArgumentException expected) { }
            long next=f.submit(0,new int[16],8192,1000000000L,0,0,0);
            require(next!=id && f.run(160L*1048576,39000,80,false)==0);
            require(f.result(0,next)[0]==0);
            f.release(0,next);
        } finally { f.close(); f.close(); }
        try { f.run(160L*1048576,39000,80,false); throw new AssertionError(); } catch (IllegalStateException expected) { }
        System.out.println("PASS JNI real SNN, thermal hysteresis, stale token, invalid array, close");
    }
}
