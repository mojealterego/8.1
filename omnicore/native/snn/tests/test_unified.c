#include "fabric.h"
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
static uint64_t time_ns;
static uint64_t clock_fixed(void *ctx) { (void)ctx; return time_ns; }
static unsigned creates, fail_at;
int __real_pthread_create(pthread_t *,const pthread_attr_t *,void *(*)(void *),void *);
int __wrap_pthread_create(pthread_t *t,const pthread_attr_t *a,void *(*fn)(void *),void *p) {
    if(++creates==fail_at) return EAGAIN;
    return __real_pthread_create(t,a,fn,p);
}
static uint64_t submit(ocr_fabric *f,unsigned lane,unsigned w,unsigned sf,unsigned lc,unsigned budget) {
    uint64_t id; int32_t *p;
    assert(ocr_fabric_acquire(f,lane,&id,&p)==0); p[0]=1000; p[1]=-2000;
    assert(ocr_fabric_submit_priority(f,lane,id,8192,budget,w,sf,lc)==0); return id;
}
static uint64_t rank(ocr_fabric *f,unsigned lane,uint64_t id) {
    uint64_t r=0; assert(ocr_fabric_rank(f,lane,id,&r)==0); return r;
}
static void priority(void) {
    ocr_fabric *f=ocr_fabric_create_clock(clock_fixed,0); assert(f);
    uint64_t a=submit(f,0,0,0,1000,1000),b=submit(f,8,0,1000,0,1000),c=submit(f,24,1000,0,0,1000);
    assert(ocr_fabric_run(f,160*OCR_MIB,2)==0);
    assert(rank(f,24,c)==1 && rank(f,8,b)==2 && rank(f,0,a)==3);
    ocr_fabric_destroy(f); puts("PASS priority_two_worker_waves");
}
static void fault(void) {
    ocr_fabric *f=ocr_fabric_create_clock(clock_fixed,0); assert(f);
    uint64_t ids[4]; for(unsigned i=0;i<4;i++) ids[i]=submit(f,i,0,0,0,1000);
    creates=0; fail_at=2; assert(ocr_fabric_run(f,160*OCR_MIB,2)==OCR_FAB_SYSTEM);
    const ocr_snn_result *p; assert(rank(f,0,ids[0])==1 && rank(f,1,ids[1])==2);
    assert(ocr_fabric_result(f,2,ids[2],&p)==OCR_FAB_BUSY && ocr_fabric_result(f,3,ids[3],&p)==OCR_FAB_BUSY);
    fail_at=0; assert(ocr_fabric_run(f,160*OCR_MIB,2)==0);
    assert(rank(f,2,ids[2])==3 && rank(f,3,ids[3])==4);
    ocr_fabric_destroy(f); puts("PASS thread_creation_fault_and_recovery");
}
static void aging(void) {
    ocr_fabric *f=ocr_fabric_create_clock(clock_fixed,0); assert(f); time_ns=0;
    uint64_t old=submit(f,0,0,0,0,1000000); uint64_t rank_old=0;
    for(unsigned i=0;i<12;i++) {
        uint64_t id=submit(f,8,1000,1000,1000,1); ++time_ns;
        assert(ocr_fabric_run_slice(f,160*OCR_MIB,1,1)==0);
        if(ocr_fabric_rank(f,0,old,&rank_old)==0) break;
        assert(ocr_fabric_release(f,8,id)==0);
    }
    assert(rank_old==9); ocr_fabric_destroy(f); puts("PASS aging_under_expired_flood");
}
static void clock_and_thermal(void) {
    ocr_fabric *f=ocr_fabric_create_clock(clock_fixed,0); assert(f); time_ns=100;
    uint64_t a=submit(f,0,0,0,0,1000),b=submit(f,1,0,0,0,1000); const ocr_snn_result *p;
    time_ns=99; assert(ocr_fabric_run(f,160*OCR_MIB,2)==OCR_FAB_SYSTEM);
    time_ns=100; ocr_thermal_policy policy={0};
    assert(ocr_fabric_run_adaptive(f,&policy,160*OCR_MIB,43000,80,0)==OCR_FAB_PRESSURE);
    assert(ocr_fabric_run_adaptive(f,&policy,160*OCR_MIB,41000,80,0)==OCR_FAB_PRESSURE);
    assert(ocr_fabric_run_adaptive(f,&policy,160*OCR_MIB,39500,10,0)==0);
    assert(rank(f,0,a)==1 && ocr_fabric_result(f,1,b,&p)==OCR_FAB_BUSY);
    assert(ocr_fabric_run_adaptive(f,&policy,160*OCR_MIB,39000,80,0)==0);
    assert(rank(f,1,b)==2); ocr_fabric_destroy(f); puts("PASS clock_thermal_hysteresis_and_duty_cap");
}
static unsigned calls, fail_clock;
static uint64_t clock_fault(void *ctx) {
    (void)ctx; ++calls;
    return fail_clock && calls>=20 ? 99 : 100;
}
static void midframe_clock_rollback(void) {
    calls=0; fail_clock=1;
    ocr_fabric *f=ocr_fabric_create_clock(clock_fault,0); assert(f);
    uint64_t id=submit(f,0,0,0,0,1000); const ocr_snn_result *r;
    assert(ocr_fabric_run_slice(f,160*OCR_MIB,1,1)==OCR_FAB_SYSTEM);
    assert(ocr_fabric_result(f,0,id,&r)==0 && r->status==OCR_SNN_TIME);
    assert(ocr_fabric_release(f,0,id)==0);
    fail_clock=0; id=submit(f,0,0,0,0,1000);
    assert(ocr_fabric_run_slice(f,160*OCR_MIB,1,1)==0);
    ocr_snn_state direct={0}; ocr_r3mem cache={0}; ocr_snn_result expected;
    int32_t input[16]={1000,-2000};
    assert(ocr_snn_step_cached(&direct,&cache,input,8192,1000,clock_fault,0,&expected)==0);
    assert(ocr_fabric_result(f,0,id,&r)==0 && r->status==0 && r->work==expected.work && r->macs==expected.macs);
    assert(!memcmp(r->outputs,expected.outputs,sizeof(expected.outputs)));
    ocr_fabric_destroy(f); puts("PASS midframe_clock_fault_and_state_rollback");
}
int main(void) { priority(); fault(); aging(); clock_and_thermal(); midframe_clock_rollback(); }
