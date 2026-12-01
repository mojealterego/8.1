package org.omnicore.snn;

/** Adapter over the existing, real C11/JNI execution fabric. */
final class NativeBackend implements SessionController.Engine {
    private final NativeFabric fabric=new NativeFabric();
    public long submit(int lane,int[] input,int limit,long budget,int w,int sf,int lc) {
        return fabric.submit(lane,input,limit,budget,w,sf,lc);
    }
    public int run(SessionController.Sample s) {
        return fabric.run(s.available,s.temperatureMc,s.battery,s.charging);
    }
    public int[] result(int lane,long token) { return fabric.result(lane,token); }
    public void release(int lane,long token) { fabric.release(lane,token); }
    public void close() { fabric.close(); }
}
