#include "fabric.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static uint64_t frozen(void *p) { (void)p; return 0; }
static void cache_test(void) {
    ocr_snn_state a={0},b={0}; ocr_r3mem cache={0}; ocr_snn_result x,y; int32_t in[16]={0};
    for(unsigned i=0;i<100;i++) {
        if(i>=4) for(unsigned j=0;j<16;j++) in[j]=(int32_t)((i*137+j*97)%8193)-4096;
        assert(ocr_snn_step(&a,in,8192,1000,frozen,0,&x)==0);
        assert(ocr_snn_step_cached(&b,&cache,in,8192,1000,frozen,0,&y)==0);
        assert(!memcmp(x.outputs,y.outputs,sizeof(x.outputs)));
        assert(a.tick==b.tick && !memcmp(a.potential,b.potential,sizeof(a.potential)) && !memcmp(a.refractory,b.refractory,sizeof(a.refractory)) && !memcmp(a.feedback,b.feedback,sizeof(a.feedback)));
    }
    assert(cache.hits>=18); ocr_r3mem saved=cache; ocr_snn_state prior=b;
    assert(ocr_snn_step_cached(&b,&cache,in,1,1000,frozen,0,&y)==OCR_SNN_WORK);
    assert(!memcmp(&cache,&saved,sizeof(cache)) && !memcmp(&b,&prior,sizeof(b)));
}
static void batch_test(void) {
    ocr_fabric *f=ocr_fabric_create(); assert(f); uint64_t t[28]; int32_t *p;
    for(unsigned i=0;i<28;i++) { assert(ocr_fabric_acquire(f,i,&t[i],&p)==0); p[0]=(int32_t)i*100; assert(ocr_fabric_submit(f,i,t[i],8192,1000000000)==0); }
    assert(ocr_fabric_run(f,159*OCR_MIB,2)==OCR_FAB_PRESSURE);
    assert(ocr_fabric_run(f,160*OCR_MIB,3)==OCR_FAB_INVALID);
    assert(ocr_fabric_run(f,160*OCR_MIB,2)==0);
    for(unsigned i=0;i<28;i++) {
        const ocr_snn_result *r=0; ocr_snn_state direct={0}; ocr_snn_result expected; int32_t in[16]={0}; in[0]=(int32_t)i*100;
        assert(ocr_snn_step(&direct,in,8192,1000,frozen,0,&expected)==0);
        assert(ocr_fabric_result(f,i,t[i],&r)==0 && r->status==0 && !memcmp(r->outputs,expected.outputs,sizeof(r->outputs)));
        assert(ocr_fabric_release(f,i,t[i])==0);
    }
    uint64_t next; assert(ocr_fabric_acquire(f,0,&next,&p)==0 && next!=t[0]);
    assert(ocr_fabric_release(f,0,t[0])==OCR_FAB_INVALID);
    assert(ocr_fabric_release(f,0,next)==0); ocr_fabric_destroy(f);
}
static void bus_test(void) {
    ocr_fabric *f=ocr_fabric_create(); uint64_t t,u; int32_t *p,*q; const ocr_snn_result *r;
    assert(f && ocr_fabric_acquire(f,4,&t,&p)==0);
    assert(ocr_fabric_acquire(f,4,&u,&q)==OCR_FAB_BUSY);
    assert(ocr_fabric_result(f,4,t,&r)==OCR_FAB_BUSY);
    p[0]=4097; assert(ocr_fabric_submit(f,4,t,8192,1000000000)==OCR_FAB_INVALID);
    p[0]=0; assert(ocr_fabric_submit(f,4,t,1,1000000000)==0);
    assert(ocr_fabric_release(f,4,t)==OCR_FAB_BUSY);
    assert(ocr_fabric_run(f,160*OCR_MIB,1)==0);
    assert(ocr_fabric_result(f,4,t,&r)==0 && r->status==OCR_SNN_WORK);
    assert(ocr_fabric_release(f,4,t)==0); assert(ocr_fabric_acquire(f,4,&u,&q)==0 && p==q && q[0]==0);
    assert(ocr_fabric_release(f,4,u)==0); ocr_fabric_destroy(f);
}
static void expired_and_partition_test(void) {
    ocr_fabric *f=ocr_fabric_create(); uint64_t id; int32_t *p; const ocr_snn_result *r;
    assert(f && ocr_fabric_acquire(f,27,&id,&p)==0);
    assert(ocr_fabric_submit(f,27,id,8192,1)==0);
    assert(ocr_fabric_run(f,160*OCR_MIB,2)==0);
    assert(ocr_fabric_result(f,27,id,&r)==0 && r->status==OCR_SNN_TIME);
    assert(ocr_fabric_release(f,27,id)==0); ocr_fabric_destroy(f);
    ocr_snn_state s={0}; ocr_r3mem cache={0}; ocr_snn_result out;
    int32_t in[16]={0};
    for(unsigned i=0;i<8;i++) { in[0]=(int32_t)i*1000-3500; assert(ocr_snn_step_cached(&s,&cache,in,8192,1000,frozen,0,&out)==0); }
    for(unsigned i=0;i<6;i++) { assert(cache.next[i]<=1); assert(cache.entries[i][0].valid==1); }
    assert(cache.entries[0][0].key[0]!=cache.entries[0][1].key[0]);
}
int main(void) { expired_and_partition_test(); puts("PASS expiry_and_partitions"); cache_test(); puts("PASS cache_parity_and_rollback"); batch_test(); puts("PASS parallel_batch_and_nano_admission"); bus_test(); puts("PASS bus_leases_and_recovery"); printf("fabric bytes=%zu\n",ocr_fabric_bytes()); }
