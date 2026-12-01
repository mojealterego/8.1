package org.omnicore.snn;

import android.app.ActivityManager;
import android.app.Service;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.BatteryManager;
import android.os.Binder;
import android.os.IBinder;
import android.os.RemoteException;
import java.util.NoSuchElementException;

/** Signature-gated system-image bound service, running outside system_server. */
public final class OmniSnnService extends Service {
    public static final String PERMISSION="org.omnicore.snn.permission.ACCESS";
    private final SessionController sessions=new SessionController(NativeBackend::new,this::sample);
    private int authorizedUid() {
        enforceCallingPermission(PERMISSION,"OmniCore SNN access denied");
        return Binder.getCallingUid();
    }
    private static final class ClientLifetime implements SessionController.Lifetime {
        final IBinder binder;
        IBinder.DeathRecipient recipient;
        ClientLifetime(IBinder binder) { this.binder=binder; }
        public void link(Runnable death) {
            recipient=death::run;
            try { binder.linkToDeath(recipient,0); }
            catch(RemoteException e) { throw new IllegalStateException("client_dead",e); }
        }
        public void unlink() {
            IBinder.DeathRecipient r=recipient;recipient=null;
            if(r!=null)try { binder.unlinkToDeath(r,0); } catch(NoSuchElementException ignored) { /* Already dead/unlinked. */ }
        }
    }
    private final IOmniSnn.Stub api=new IOmniSnn.Stub() {
        @Override public int version() { authorizedUid();return 1; }
        @Override public long openSession(IBinder lifetime) {
            int uid=authorizedUid();
            if(lifetime==null)throw new IllegalArgumentException("missing_lifetime");
            return sessions.open(uid,new ClientLifetime(lifetime));
        }
        @Override public long submit(long epoch,int lane,int[] input,int workLimit,long budgetNs,int warmth,int speedup,int criticality) {
            return sessions.submit(authorizedUid(),epoch,lane,input,workLimit,budgetNs,warmth,speedup,criticality);
        }
        @Override public int pump(long epoch) { return sessions.pump(authorizedUid(),epoch); }
        @Override public int[] result(long epoch,int lane,long token) { return sessions.result(authorizedUid(),epoch,lane,token); }
        @Override public void release(long epoch,int lane,long token) { sessions.release(authorizedUid(),epoch,lane,token); }
        @Override public void closeSession(long epoch) { sessions.closeSession(authorizedUid(),epoch); }
    };
    @Override public IBinder onBind(Intent intent) { return api; }
    @Override public void onDestroy() { try { sessions.destroy(); } finally { super.onDestroy(); } }

    /** Read OS-owned memory and battery telemetry, never caller-provided values.
     * Battery temperature is a conservative proxy, not a CPU junction measurement. */
    private SessionController.Sample sample() {
        long identity=Binder.clearCallingIdentity();
        try {
            ActivityManager am=(ActivityManager)getSystemService(ACTIVITY_SERVICE);
            if(am==null)return null;
            ActivityManager.MemoryInfo mem=new ActivityManager.MemoryInfo();am.getMemoryInfo(mem);
            Intent b=registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if(b==null)return null;
            int level=b.getIntExtra(BatteryManager.EXTRA_LEVEL,-1),scale=b.getIntExtra(BatteryManager.EXTRA_SCALE,-1);
            int temp=b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE,Integer.MIN_VALUE);
            int status=b.getIntExtra(BatteryManager.EXTRA_STATUS,BatteryManager.BATTERY_STATUS_UNKNOWN);
            if(level<0||scale<=0||level>scale||temp< -200||temp>1200||mem.availMem<0||
               (status!=BatteryManager.BATTERY_STATUS_CHARGING&&status!=BatteryManager.BATTERY_STATUS_FULL&&
                status!=BatteryManager.BATTERY_STATUS_DISCHARGING&&status!=BatteryManager.BATTERY_STATUS_NOT_CHARGING))return null;
            boolean charging=status==BatteryManager.BATTERY_STATUS_CHARGING||status==BatteryManager.BATTERY_STATUS_FULL;
            return new SessionController.Sample(mem.lowMemory?0:mem.availMem,temp*100,(int)(100L*level/scale),charging);
        } catch(RuntimeException denied) { return null; }
        finally { Binder.restoreCallingIdentity(identity); }
    }
}
