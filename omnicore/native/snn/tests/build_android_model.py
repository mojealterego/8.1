"""Deterministic API-27 contract model for the service boundary, never shipped.
No Parcel/kernel/ART implementation; actual service and JNI engine run on JVM.
"""
from pathlib import Path
import sys

MODELS = {
    'android/os/IBinder.java': '''package android.os;
public interface IBinder {
    interface DeathRecipient { void binderDied(); }
    void linkToDeath(DeathRecipient r,int flags) throws RemoteException;
    boolean unlinkToDeath(DeathRecipient r,int flags);
}
''',
    'android/os/RemoteException.java': '''package android.os;
public class RemoteException extends Exception { private static final long serialVersionUID=1L; public RemoteException(String message) { super(message); } }
''',
    'android/os/Binder.java': '''package android.os;
import java.util.ArrayList;
import java.util.List;
public class Binder implements IBinder {
    private static final ThreadLocal<Integer> UID=ThreadLocal.withInitial(()->1000);
    private final List<DeathRecipient> deaths=new ArrayList<>();
    private boolean dead;
    public static void caller(int uid) { UID.set(uid); }
    public static int getCallingUid() { return UID.get(); }
    public static long clearCallingIdentity() { int old=UID.get();UID.set(1000);return old; }
    public static void restoreCallingIdentity(long token) { UID.set((int)token); }
    public synchronized void linkToDeath(DeathRecipient r,int flags) throws RemoteException {
        if(dead)throw new RemoteException("dead");deaths.add(r);
    }
    public synchronized boolean unlinkToDeath(DeathRecipient r,int flags) { return deaths.remove(r); }
    public void die() {
        List<DeathRecipient> pending;
        synchronized(this) { dead=true;pending=new ArrayList<>(deaths);deaths.clear(); }
        for(DeathRecipient r:pending)r.binderDied();
    }
}
''',
    'android/os/BatteryManager.java': '''package android.os;
public final class BatteryManager {
    public static final String EXTRA_LEVEL="level", EXTRA_SCALE="scale", EXTRA_TEMPERATURE="temperature", EXTRA_STATUS="status";
    public static final int BATTERY_STATUS_UNKNOWN=1,BATTERY_STATUS_CHARGING=2,BATTERY_STATUS_DISCHARGING=3,BATTERY_STATUS_NOT_CHARGING=4,BATTERY_STATUS_FULL=5;
}
''',
    'android/content/Intent.java': '''package android.content;
import java.util.HashMap;
public class Intent {
    public static final String ACTION_BATTERY_CHANGED="android.intent.action.BATTERY_CHANGED";
    private final HashMap<String,Integer> values=new HashMap<>();
    public Intent putExtra(String key,int v) { values.put(key,v);return this; }
    public int getIntExtra(String key,int fallback) { return values.getOrDefault(key,fallback); }
}
''',
    'android/content/IntentFilter.java': '''package android.content;
public class IntentFilter { public final String action;public IntentFilter(String action) {this.action=action;} }
''',
    'android/app/ActivityManager.java': '''package android.app;
import android.os.Binder;
public class ActivityManager {
    public static class MemoryInfo { public long availMem;public boolean lowMemory; }
    public long available=256L*1048576;public boolean low;
    public void getMemoryInfo(MemoryInfo info) {
        if(Binder.getCallingUid()!=1000)throw new SecurityException("wrong identity");
        info.availMem=available;info.lowMemory=low;
    }
}
''',
    'android/app/Service.java': '''package android.app;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.Binder;
import android.os.IBinder;
import java.util.HashSet;
public abstract class Service {
    public static final String ACTIVITY_SERVICE="activity";
    public static final HashSet<Integer> granted=new HashSet<>();
    public static final ActivityManager manager=new ActivityManager();
    public static Intent battery;
    public void enforceCallingPermission(String permission,String message) {
        if(!"org.omnicore.snn.permission.ACCESS".equals(permission)||!granted.contains(Binder.getCallingUid()))throw new SecurityException(message);
    }
    public Object getSystemService(String service) { return ACTIVITY_SERVICE.equals(service)?manager:null; }
    public Intent registerReceiver(Object receiver,IntentFilter filter) {
        if(Binder.getCallingUid()!=1000||!Intent.ACTION_BATTERY_CHANGED.equals(filter.action)||receiver!=null)throw new SecurityException("invalid telemetry call");
        return battery;
    }
    public abstract IBinder onBind(Intent intent);
    public void onDestroy() { }
}
''',
    'org/omnicore/snn/IOmniSnn.java': '''package org.omnicore.snn;
import android.os.Binder;
import android.os.IBinder;
public interface IOmniSnn {
    int version();
    long openSession(IBinder lifetime);
    long submit(long epoch,int lane,int[] input,int workLimit,long budgetNs,int warmth,int speedup,int criticality);
    int pump(long epoch);
    int[] result(long epoch,int lane,long token);
    void release(long epoch,int lane,long token);
    void closeSession(long epoch);
    abstract class Stub extends Binder implements IOmniSnn { }
}
''',
}

if __name__ == '__main__':
    root = Path(sys.argv[1])
    for name, data in MODELS.items():
        dest = root/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(data, encoding='utf-8')
