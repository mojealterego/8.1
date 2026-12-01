package org.omnicore.snn;

import java.util.Objects;
import java.util.concurrent.locks.ReentrantLock;
import java.util.function.Supplier;

/** Android-independent Binder session policy. One bounded native engine per live owner. */
final class SessionController {
    interface Lifetime { void link(Runnable death); void unlink(); }
    interface Engine extends AutoCloseable {
        long submit(int lane,int[] input,int limit,long budget,int warmth,int speedup,int criticality);
        int run(Sample sample);
        int[] result(int lane,long token);
        void release(int lane,long token);
        @Override void close();
    }
    static final class Sample {
        final long available;
        final int temperatureMc,battery;
        final boolean charging;
        Sample(long available,int temperatureMc,int battery,boolean charging) {
            if(available<0||temperatureMc< -20000||temperatureMc>120000||battery<0||battery>100)
                throw new IllegalArgumentException("invalid_telemetry");
            this.available=available;this.temperatureMc=temperatureMc;this.battery=battery;this.charging=charging;
        }
    }
    private static final int PRESSURE=3;
    private final ReentrantLock lock=new ReentrantLock();
    private final Supplier<Engine> factory;
    private final Supplier<Sample> telemetry;
    private long issued;
    private boolean destroyed;
    private Session active;
    private static final class Session {
        final int uid;
        final long epoch;
        final Lifetime lifetime;
        final Engine engine;
        Session(int uid,long epoch,Lifetime lifetime,Engine engine) {
            this.uid=uid;this.epoch=epoch;this.lifetime=lifetime;this.engine=engine;
        }
    }
    SessionController(Supplier<Engine> factory,Supplier<Sample> telemetry) {
        this.factory=Objects.requireNonNull(factory);this.telemetry=Objects.requireNonNull(telemetry);
    }
    private void enter() {
        if(!lock.tryLock())throw new IllegalStateException("session_busy");
    }
    private Session owner(int uid,long epoch) {
        Session s=active;
        if(s==null||s.uid!=uid||s.epoch!=epoch)throw new SecurityException("session_denied");
        return s;
    }
    long open(int uid,Lifetime lifetime) {
        if(uid<0||lifetime==null)throw new IllegalArgumentException("invalid_client");
        enter();
        try {
            if(destroyed||active!=null||issued==Long.MAX_VALUE)throw new IllegalStateException("session_unavailable");
            final long epoch=++issued;
            Session s=new Session(uid,epoch,lifetime,Objects.requireNonNull(factory.get()));
            active=s;
            try {
                lifetime.link(()->abandon(epoch));
                if(active!=s)throw new IllegalStateException("client_died");
                return epoch;
            } catch(RuntimeException|Error failure) {
                if(active==s) {
                    try { clear(s); } catch(RuntimeException|Error cleanup) { failure.addSuppressed(cleanup); }
                }
                throw failure;
            }
        } finally { lock.unlock(); }
    }
    private static void lane(int lane,long token) {
        if(lane<0||lane>=28||token<=0)throw new IllegalArgumentException("invalid_lane_token");
    }
    private static boolean score(int x) { return x>=0&&x<=1000; }
    long submit(int uid,long epoch,int lane,int[] input,int limit,long budget,int w,int sf,int lc) {
        enter();
        try {
            Session s=owner(uid,epoch);
            lane(lane,1);
            if(input==null||input.length!=16||limit<1||limit>8192||budget<1||budget>50000000||!score(w)||!score(sf)||!score(lc))
                throw new IllegalArgumentException("invalid_frame");
            int[] values=input.clone();
            for(int x:values)if(x< -4096||x>4096)throw new IllegalArgumentException("invalid_q12");
            return s.engine.submit(lane,values,limit,budget,w,sf,lc);
        } finally { lock.unlock(); }
    }
    int pump(int uid,long epoch) {
        enter();
        try {
            Session s=owner(uid,epoch);
            Sample sample=telemetry.get();
            if(sample==null)return PRESSURE;
            try { return s.engine.run(sample); }
            catch(RuntimeException|Error failure) {
                try { clear(s); } catch(RuntimeException|Error cleanup) { failure.addSuppressed(cleanup); }
                throw failure;
            }
        } finally { lock.unlock(); }
    }
    int[] result(int uid,long epoch,int lane,long token) {
        enter();
        try { Session s=owner(uid,epoch);lane(lane,token);return s.engine.result(lane,token); }
        finally { lock.unlock(); }
    }
    void release(int uid,long epoch,int lane,long token) {
        enter();
        try { Session s=owner(uid,epoch);lane(lane,token);s.engine.release(lane,token); }
        finally { lock.unlock(); }
    }
    private void clear(Session s) {
        active=null;
        try { s.lifetime.unlink(); } finally { s.engine.close(); }
    }
    void closeSession(int uid,long epoch) {
        enter();
        try { clear(owner(uid,epoch)); } finally { lock.unlock(); }
    }
    void abandon(long epoch) {
        lock.lock();
        try { if(active!=null&&active.epoch==epoch)clear(active); } finally { lock.unlock(); }
    }
    void destroy() {
        lock.lock();
        try { destroyed=true;if(active!=null)clear(active); } finally { lock.unlock(); }
    }
}
