package org.omnicore.snn;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

public final class SessionTest {
    private static void require(boolean v) { if (!v) throw new AssertionError(); }
    private static void expect(Class<? extends Throwable> type, Runnable task) {
        try { task.run(); } catch (Throwable t) { if (type.isInstance(t)) return; throw new AssertionError(t); }
        throw new AssertionError("missing " + type.getName());
    }
    static final class Life implements SessionController.Lifetime {
        Runnable death; boolean fail, immediate; int unlinks;
        public void link(Runnable d) { if (fail) throw new IllegalStateException("dead"); death=d; if(immediate)d.run(); }
        public void unlink() { unlinks++; }
    }
    static final class Backend implements SessionController.Engine {
        final long[] ids = new long[28]; final boolean[] done = new boolean[28];
        long issued; int closes, pumps; boolean failure;
        CountDownLatch entered, unblock;
        public long submit(int lane,int[] input,int limit,long budget,int w,int sf,int lc) {
            if(ids[lane]!=0)throw new IllegalStateException("busy"); return ids[lane]=++issued;
        }
        public int run(SessionController.Sample s) {
            pumps++;
            if(entered!=null) { entered.countDown(); try { if(!unblock.await(3,TimeUnit.SECONDS))throw new AssertionError(); } catch(InterruptedException e){throw new AssertionError(e);} }
            if(failure)throw new IllegalStateException("backend fault");
            if(s.available<160L*1048576)return 3;
            for(int i=0;i<28;i++) if(ids[i]!=0) done[i]=true;
            return 0;
        }
        private void check(int lane,long id) { if(ids[lane]!=id||!done[lane])throw new IllegalStateException("not ready"); }
        public int[] result(int lane,long id) { check(lane,id); return new int[39]; }
        public void release(int lane,long id) { check(lane,id); ids[lane]=0;done[lane]=false; }
        public void close() { closes++; }
    }
    static SessionController.Sample sample(long mib) { return new SessionController.Sample(mib*1048576,39000,80,false); }
    public static void main(String[] args) throws Exception {
        final Backend[] current={null}; final SessionController.Sample[] samples={sample(256)};
        SessionController c=new SessionController(()->current[0]=new Backend(),()->samples[0]);
        Life l=new Life(); long e=c.open(10001,l); Backend first=current[0];
        expect(SecurityException.class,()->c.submit(10002,e,0,new int[16],8192,10000000,0,0,0));
        expect(IllegalStateException.class,()->c.open(10002,new Life()));
        expect(SecurityException.class,()->c.pump(10001,e+1));
        expect(IllegalArgumentException.class,()->c.submit(10001,e,28,new int[16],8192,10000000,0,0,0));
        expect(IllegalArgumentException.class,()->c.submit(10001,e,0,new int[17],8192,10000000,0,0,0));
        int[] invalid=new int[16]; invalid[4]=4097;
        expect(IllegalArgumentException.class,()->c.submit(10001,e,0,invalid,8192,10000000,0,0,0));
        expect(IllegalArgumentException.class,()->c.submit(10001,e,0,new int[16],8193,10000000,0,0,0));
        expect(IllegalArgumentException.class,()->c.submit(10001,e,0,new int[16],8192,50000001,0,0,0));
        long id=c.submit(10001,e,0,new int[16],8192,50000000,0,0,0);
        expect(IllegalStateException.class,()->c.submit(10001,e,0,new int[16],8192,10000000,0,0,0));
        samples[0]=null; require(c.pump(10001,e)==3&&first.pumps==0);
        samples[0]=sample(159); require(c.pump(10001,e)==3&&first.pumps==1);
        samples[0]=sample(256); require(c.pump(10001,e)==0);
        require(c.result(10001,e,0,id).length==39); c.release(10001,e,0,id);
        expect(IllegalStateException.class,()->c.result(10001,e,0,id));
        System.out.println("PASS authorization, admission, telemetry failure, bounds and result lifecycle");
        l.death.run(); require(first.closes==1&&l.unlinks==1);
        expect(SecurityException.class,()->c.pump(10001,e));
        Life l2=new Life(); long e2=c.open(10002,l2); require(e2>e); Backend second=current[0];
        l.death.run(); require(second.closes==0);
        expect(SecurityException.class,()->c.closeSession(10001,e2));
        c.closeSession(10002,e2); require(second.closes==1);
        System.out.println("PASS death, owner reset, stale generation and stale death callback");
        Life fail=new Life();fail.fail=true; expect(IllegalStateException.class,()->c.open(10001,fail)); require(current[0].closes==1);
        Life immediate=new Life();immediate.immediate=true;expect(IllegalStateException.class,()->c.open(10001,immediate));require(current[0].closes==1);
        Life l3=new Life();long e3=c.open(10001,l3);Backend third=current[0];third.failure=true;
        expect(IllegalStateException.class,()->c.pump(10001,e3)); require(third.closes==1);
        System.out.println("PASS link-to-death failure, immediate death and backend failure cleanup");
        Life l4=new Life();long e4=c.open(10001,l4);Backend fourth=current[0]; fourth.entered=new CountDownLatch(1);fourth.unblock=new CountDownLatch(1);
        AtomicReference<Throwable> error=new AtomicReference<>();Thread t=new Thread(()->{try{c.pump(10001,e4);}catch(Throwable x){error.set(x);}}); t.start();require(fourth.entered.await(2,TimeUnit.SECONDS));
        expect(IllegalStateException.class,()->c.pump(10001,e4));
        Thread dead=new Thread(l4.death);dead.start();fourth.unblock.countDown();t.join(2000);dead.join(2000);require(!t.isAlive()&&!dead.isAlive()&&error.get()==null&&fourth.closes==1);
        c.destroy(); expect(IllegalStateException.class,()->c.open(10001,new Life()));
        System.out.println("PASS deterministic contention, death during active run and terminal destruction");
    }
}
