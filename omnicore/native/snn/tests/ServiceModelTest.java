package org.omnicore.snn;

import android.app.Service;
import android.content.Intent;
import android.os.BatteryManager;
import android.os.Binder;
import java.util.Arrays;

public final class ServiceModelTest {
    static void require(boolean value) { if(!value)throw new AssertionError(); }
    static void denied(Runnable call) { try { call.run(); } catch(SecurityException e) {return;} throw new AssertionError("permission not enforced"); }
    static void unavailable(Runnable call) { try {call.run();}catch(IllegalStateException e){return;}throw new AssertionError("expected state error"); }
    static Intent battery(int temp,int level,int status) {
        return new Intent().putExtra(BatteryManager.EXTRA_LEVEL,level).putExtra(BatteryManager.EXTRA_SCALE,100)
            .putExtra(BatteryManager.EXTRA_TEMPERATURE,temp).putExtra(BatteryManager.EXTRA_STATUS,status);
    }
    public static void main(String[] args) {
        OmniSnnService service=new OmniSnnService();
        IOmniSnn api=(IOmniSnn)service.onBind(new Intent());
        Binder client=new Binder();
        Binder.caller(10003);
        denied(()->api.version());denied(()->api.openSession(client));
        denied(()->api.submit(1,0,new int[16],8192,50000000,0,0,0));denied(()->api.pump(1));
        denied(()->api.result(1,0,1));denied(()->api.release(1,0,1));denied(()->api.closeSession(1));
        Service.granted.add(10001);Service.granted.add(10002);Binder.caller(10001);
        require(api.version()==1);long epoch=api.openSession(client);
        Binder.caller(10002);denied(()->api.pump(epoch));denied(()->api.closeSession(epoch));unavailable(()->api.openSession(new Binder()));
        Binder.caller(10001);
        System.out.println("PASS all seven permission checks, UID isolation and one owner");
        Service.battery=null;require(api.pump(epoch)==3&&Binder.getCallingUid()==10001);
        Service.battery=battery(430,80,BatteryManager.BATTERY_STATUS_DISCHARGING);require(api.pump(epoch)==3);
        Service.battery=battery(410,80,BatteryManager.BATTERY_STATUS_DISCHARGING);require(api.pump(epoch)==3);
        Service.battery=battery(395,80,BatteryManager.BATTERY_STATUS_DISCHARGING);Service.manager.low=true;require(api.pump(epoch)==3);
        Service.manager.low=false;Service.manager.available=159L*1048576;require(api.pump(epoch)==3);
        Service.manager.available=256L*1048576;require(api.pump(epoch)==0);
        require(Binder.getCallingUid()==10001);
        System.out.println("PASS trusted telemetry, thermal hysteresis, memory pressure and identity restoration");
        try(NativeFabric direct=new NativeFabric()) {
            for(int i=0;i<20;i++) {
                int[] input=new int[16];for(int j=0;j<16;j++)input[j]=(i*191+j*317)%8193-4096;
                long id=api.submit(epoch,0,input,8192,50000000,1000,500,700);require(api.pump(epoch)==0);
                int[] got=api.result(epoch,0,id);api.release(epoch,0,id);
                long ref=direct.submit(0,input,8192,50000000,1000,500,700);
                require(direct.run(256L*1048576,39500,80,false)==0);
                int[] expected=direct.result(0,ref);direct.release(0,ref);
                require(got.length==39&&got[0]==0&&Arrays.equals(got,expected));
            }
        }
        System.out.println("PASS 20 modeled Binder calls through real JNI, exact native frame parity");
        client.die();denied(()->api.pump(epoch));
        Binder.caller(10002);Binder next=new Binder();long nextEpoch=api.openSession(next);require(nextEpoch>epoch);
        denied(()->api.pump(epoch));
        long id=api.submit(nextEpoch,0,new int[16],8192,50000000,0,0,0);require(api.pump(nextEpoch)==0);
        int[] fresh=api.result(nextEpoch,0,id);require(fresh[0]==0);for(int j=3;j<39;j++)require(fresh[j]==0);
        api.release(nextEpoch,0,id);api.closeSession(nextEpoch);
        Binder dead=new Binder();dead.die();unavailable(()->api.openSession(dead));
        long last=api.openSession(new Binder());service.onDestroy();denied(()->api.pump(last));unavailable(()->api.openSession(new Binder()));
        System.out.println("PASS death fencing, fresh native state, dead-client rejection and service destruction");
    }
}
