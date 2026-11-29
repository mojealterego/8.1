package org.omnicore.snn;

/** Single-owner JNI bridge. Inputs are Q12; run returns a native fabric status. */
public final class NativeFabric implements AutoCloseable {
    static { System.loadLibrary("ocr_fabric_jni"); }
    private long handle;
    public NativeFabric() { handle = create(); if (handle == 0) throw new IllegalStateException("allocation_failed"); }
    private long open() { if (handle == 0) throw new IllegalStateException("fabric_closed"); return handle; }
    public synchronized long submit(int lane, int[] input, int limit, long budgetNs, int warmth, int speedup, int criticality) {
        return enqueue(open(), lane, input, limit, budgetNs, warmth, speedup, criticality);
    }
    public synchronized int run(long availableBytes, int temperatureMc, int battery, boolean charging) {
        return execute(open(), availableBytes, temperatureMc, battery, charging);
    }
    /** [status, work, macs, 36 Q12 outputs]; check status before using outputs. */
    public synchronized int[] result(int lane, long token) { return read(open(), lane, token); }
    public synchronized void release(int lane, long token) { discard(open(), lane, token); }
    @Override public synchronized void close() { if (handle != 0) { destroy(handle); handle = 0; } }
    private static native long create();
    private static native void destroy(long handle);
    private static native long enqueue(long handle, int lane, int[] input, int limit, long budgetNs, int warmth, int speedup, int criticality);
    private static native int execute(long handle, long available, int temperature, int battery, boolean charging);
    private static native int[] read(long handle, int lane, long token);
    private static native void discard(long handle, int lane, long token);
}
