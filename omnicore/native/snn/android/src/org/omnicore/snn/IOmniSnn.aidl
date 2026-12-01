package org.omnicore.snn;
import android.os.IBinder;

/** Version 1, synchronous calls; perform from a background client thread. */
interface IOmniSnn {
    int version();
    long openSession(in IBinder lifetime);
    long submit(long epoch, int lane, in int[] input, int workLimit, long budgetNs,
                int warmth, int speedup, int criticality);
    int pump(long epoch);
    int[] result(long epoch, int lane, long token);
    void release(long epoch, int lane, long token);
    void closeSession(long epoch);
}
