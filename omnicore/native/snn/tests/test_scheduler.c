#include "scheduler.h"
#include <assert.h>
#include <stdio.h>
static ocr_scheduler s;
static uint64_t now;
static uint64_t step;
static uint64_t clk(void *ctx) { (void)ctx; uint64_t v=now; now+=step; return v; }
static void reset(void) { ocr_scheduler_init(&s); now=0; step=0; }
static uint64_t submit(unsigned lane,unsigned w,unsigned sf,unsigned lc,uint64_t budget,unsigned limit) {
    int32_t x[16]={1000,-2000}; uint64_t id=0;
    assert(ocr_scheduler_submit(&s,lane,x,w,sf,lc,limit,budget,now,&id)==OCR_SCHED_OK); return id;
}
static ocr_completion dispatch(void) { ocr_completion r; assert(ocr_scheduler_dispatch(&s,clk,0,&r)==OCR_SCHED_OK); return r; }
static void priority(void) {
    reset(); submit(0,0,0,1000,1000000,8192); submit(8,0,1000,0,1000000,8192); submit(24,1000,0,0,1000000,8192);
    assert(dispatch().lane==24); assert(dispatch().lane==8); assert(dispatch().lane==0);
}
static void admission(void) {
    reset(); int32_t x[16]={0}; uint64_t id=0; ocr_completion r;
    assert(ocr_scheduler_dispatch(&s,clk,0,&r)==OCR_SCHED_EMPTY);
    for(unsigned i=0;i<OCR_LANES;i++) assert(submit(i,1,2,3,1000000,8192)==i+1);
    assert(ocr_scheduler_submit(&s,0,x,0,0,0,8192,1000000,now,&id)==OCR_SCHED_BUSY);
    assert(ocr_scheduler_submit(&s,28,x,0,0,0,8192,1000000,now,&id)==OCR_SCHED_INVALID);
    for(unsigned i=0;i<OCR_LANES;i++) { r=dispatch(); assert(r.lane==i && r.frame.status==0); }
    assert(ocr_scheduler_dispatch(&s,clk,0,&r)==OCR_SCHED_EMPTY);
}
static void starvation(void) {
    reset(); submit(0,0,0,0,1000000,8192);
    unsigned n=0;
    for(;n<20;n++) { submit(8,1000,1000,1000,1000000,8192); if(dispatch().lane==0) break; }
    assert(n<=OCR_MAX_BYPASS);
}
static void expired_flood(void) {
    reset(); submit(0,0,0,0,1000000,8192);
    unsigned n=0;
    for(;n<20;n++) { submit(8,1000,1000,1000,1,8192); ++now; if(dispatch().lane==0) break; }
    assert(n<=OCR_MAX_BYPASS);
}
static void queue_expiry(void) {
    reset(); uint64_t id=submit(0,1000,1000,1000,100,8192); now=100;
    ocr_completion r=dispatch(); assert(r.id==id && r.frame.status==OCR_SNN_TIME && s.states[0].tick==0);
    submit(0,0,0,0,1000000,8192); assert(dispatch().frame.status==0 && s.states[0].tick==1);
}
static void execution_abort(void) {
    reset(); submit(1,0,0,0,1000000,1); assert(dispatch().frame.status==OCR_SNN_WORK && s.states[1].tick==0);
    submit(1,0,0,0,100,8192); step=10; assert(dispatch().frame.status==OCR_SNN_TIME && s.states[1].tick==0);
}
static void isolation_and_parity(void) {
    reset(); ocr_snn_state expected={0}; int32_t x[16]={1000,-2000}; ocr_snn_result r;
    for(int i=0;i<40;i++) { unsigned lane=i%2?8:0; submit(lane,1,2,3,1000000,8192); ocr_completion got=dispatch();
        if(lane==0) { assert(ocr_snn_step(&expected,x,8192,1000000,clk,0,&r)==0); assert(got.frame.status==0); for(int j=0;j<36;j++) assert(r.outputs[j]==got.frame.outputs[j]); for(int j=0;j<68;j++) { assert(expected.potential[j]==s.states[0].potential[j]); assert(expected.refractory[j]==s.states[0].refractory[j]); } }
    } assert(s.states[0].tick==20 && s.states[8].tick==20 && s.states[24].tick==0);
}
static void invalid_and_clock(void) {
    reset(); int32_t x[16]={0}; uint64_t id=0; ocr_completion r;
    assert(ocr_scheduler_submit(&s,0,x,1001,0,0,1,1,0,&id)==OCR_SCHED_INVALID);
    x[0]=4097; assert(ocr_scheduler_submit(&s,0,x,0,0,0,1,1,0,&id)==OCR_SCHED_INVALID); x[0]=0;
    assert(ocr_scheduler_submit(&s,0,x,0,0,0,1,1,UINT64_MAX,&id)==OCR_SCHED_INVALID);
    now=100; submit(0,0,0,0,1000000,8192); now=99;
    assert(ocr_scheduler_dispatch(&s,clk,0,&r)==OCR_SCHED_CLOCK && s.jobs[0].pending);
    now=100; assert(dispatch().frame.status==0);
    s.issued=UINT64_MAX; assert(ocr_scheduler_submit(&s,0,x,0,0,0,1,1,now,&id)==OCR_SCHED_EXHAUSTED);
}
int main(void) {
    priority(); puts("PASS priority"); admission(); puts("PASS admission"); starvation(); puts("PASS starvation"); expired_flood(); puts("PASS expired_flood"); queue_expiry(); puts("PASS queue_expiry"); execution_abort(); puts("PASS execution_abort"); isolation_and_parity(); puts("PASS isolation_and_parity"); invalid_and_clock(); puts("PASS invalid_and_clock"); printf("scheduler bytes=%zu\n",sizeof(s)); return 0;
}
