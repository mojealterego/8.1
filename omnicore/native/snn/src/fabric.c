#define _POSIX_C_SOURCE 200809L
#include "fabric.h"
#include "priority.h"
#include <pthread.h>
#include <stdlib.h>
#include <time.h>
enum { FREE, LEASED, QUEUED, DONE };
typedef struct {
    ocr_snn_state state; ocr_r3mem cache; ocr_snn_result result;
    int32_t input[16]; uint64_t token,deadline,admitted,virtual_deadline,rank; uint32_t limit,phase;
} lane_slot;
struct ocr_fabric { lane_slot lanes[OCR_FAB_LANES]; uint64_t issued,submitted,dispatched,virtual_time,last_clock; ocr_snn_clock clock; void *context; };
static uint64_t now(void *unused) {
    (void)unused; struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)!=0) return UINT64_MAX;
    return (uint64_t)t.tv_sec*1000000000ULL+(uint64_t)t.tv_nsec;
}
ocr_fabric *ocr_fabric_create_clock(ocr_snn_clock clock,void *context) {
    if(!clock) return 0;
    ocr_fabric *f=calloc(1,sizeof(*f));
    if(f) { f->clock=clock; f->context=context; }
    return f;
}
ocr_fabric *ocr_fabric_create(void) { return ocr_fabric_create_clock(now,0); }
void ocr_fabric_destroy(ocr_fabric *f) { free(f); }
size_t ocr_fabric_bytes(void) { return sizeof(ocr_fabric); }
static lane_slot *owned(ocr_fabric *f,uint32_t lane,uint64_t token) {
    if(!f||lane>=OCR_FAB_LANES||!token||f->lanes[lane].token!=token||f->lanes[lane].phase==FREE) return 0;
    return &f->lanes[lane];
}
int ocr_fabric_acquire(ocr_fabric *f,uint32_t lane,uint64_t *token,int32_t **input) {
    if(!f||lane>=OCR_FAB_LANES||!token||!input||f->issued==UINT64_MAX) return OCR_FAB_INVALID;
    lane_slot *s=&f->lanes[lane]; if(s->phase!=FREE) return OCR_FAB_BUSY;
    for(unsigned j=0;j<16;++j) s->input[j]=0;
    s->token=++f->issued; s->phase=LEASED; *token=s->token; *input=s->input; return OCR_FAB_OK;
}
int ocr_fabric_submit(ocr_fabric *f,uint32_t lane,uint64_t token,uint32_t limit,uint64_t budget_ns) {
    return ocr_fabric_submit_priority(f,lane,token,limit,budget_ns,0,0,0);
}
int ocr_fabric_submit_priority(ocr_fabric *f,uint32_t lane,uint64_t token,uint32_t limit,uint64_t budget_ns,
    uint32_t warmth,uint32_t speedup,uint32_t criticality) {
    lane_slot *s=owned(f,lane,token);
    if(warmth>1000||speedup>1000||criticality>1000) return OCR_FAB_INVALID;
    if(!s||!limit||limit>100000||!budget_ns||budget_ns>1000000000ULL) return OCR_FAB_INVALID;
    if(s->phase!=LEASED) return OCR_FAB_BUSY;
    for(unsigned j=0;j<16;++j) if(s->input[j]<-4096||s->input[j]>4096) return OCR_FAB_INVALID;
    uint64_t t=f->clock(f->context);
    if(t==UINT64_MAX||t<f->last_clock||budget_ns>UINT64_MAX-t||f->submitted==UINT64_MAX) return OCR_FAB_SYSTEM;
    f->last_clock=t; ++f->submitted;
    s->deadline=t+budget_ns; s->limit=limit; s->phase=QUEUED;
    s->admitted=f->dispatched; s->virtual_deadline=ocr_priority_deadline(f->virtual_time,warmth,speedup,criticality);
    s->rank=0; return OCR_FAB_OK;
}
typedef struct { ocr_fabric *f; unsigned lane; uint64_t lower,last; int first,bad; } wave;
static uint64_t guarded_clock(void *arg) {
    wave *w=arg;
    if(w->first) { w->first=0; return w->last; }
    uint64_t t=w->f->clock(w->f->context);
    if(t==UINT64_MAX||t<w->last) w->bad=1;
    else w->last=t;
    return w->bad?UINT64_MAX:t;
}
static void *execute(void *arg) {
    wave *w=arg; lane_slot *s=&w->f->lanes[w->lane];
    w->last=w->lower;
    uint64_t t=guarded_clock(w);
    s->result=(ocr_snn_result){.status=OCR_SNN_TIME};
    if(t<s->deadline&&!w->bad) {
        ocr_snn_state staged=s->state; ocr_r3mem cache=s->cache;
        w->first=1;
        int rc=ocr_snn_step_cached(&staged,&cache,s->input,s->limit,s->deadline-t,guarded_clock,w,&s->result);
        uint64_t end=guarded_clock(w);
        if(w->bad||end>=s->deadline) s->result=(ocr_snn_result){.status=OCR_SNN_TIME};
        else if(rc==OCR_SNN_OK) { s->state=staged; s->cache=cache; }
    }
    s->phase=DONE; return 0;
}
static unsigned select_lane(ocr_fabric *f,uint64_t t,unsigned excluded,uint64_t count) {
    unsigned best=OCR_FAB_LANES;
    for(unsigned i=0;i<OCR_FAB_LANES;i++) {
        lane_slot *a=&f->lanes[i];
        if(i==excluded||a->phase!=QUEUED) continue;
        if(best==OCR_FAB_LANES) { best=i; continue; }
        lane_slot *b=&f->lanes[best];
        if(ocr_priority_before(a->token,a->admitted,a->deadline,a->virtual_deadline,
            b->token,b->admitted,b->deadline,b->virtual_deadline,t,count)) best=i;
    }
    return best;
}
static void completed(ocr_fabric *f,wave *w) {
    f->lanes[w->lane].rank=++f->dispatched;
    f->virtual_time=ocr_priority_advance(f->virtual_time,OCR_PRIORITY_QUANTUM);
    if(w->last>f->last_clock) f->last_clock=w->last;
}
int ocr_fabric_run_slice(ocr_fabric *f,uint64_t available_bytes,uint32_t workers,uint32_t max_frames) {
    if(!f||workers<1||workers>2||!max_frames||max_frames>OCR_FAB_LANES) return OCR_FAB_INVALID;
    if(available_bytes<160*OCR_MIB) return OCR_FAB_PRESSURE;
    for(unsigned n=0;n<max_frames;) {
        uint64_t t=f->clock(f->context);
        if(t==UINT64_MAX||t<f->last_clock) return OCR_FAB_SYSTEM;
        f->last_clock=t;
        unsigned a=select_lane(f,t,OCR_FAB_LANES,f->dispatched);
        if(a==OCR_FAB_LANES) break;
        unsigned b=workers==2&&n+1<max_frames?select_lane(f,t,a,f->dispatched+1):OCR_FAB_LANES;
        wave first={.f=f,.lane=a,.lower=t},second={.f=f,.lane=b,.lower=t};
        if(b!=OCR_FAB_LANES) {
            pthread_attr_t attr; pthread_t child;
            if(pthread_attr_init(&attr)!=0) return OCR_FAB_SYSTEM;
            int rc=pthread_attr_setstacksize(&attr,256*1024);
            if(!rc) rc=pthread_create(&child,&attr,execute,&second);
            pthread_attr_destroy(&attr);
            if(rc) return OCR_FAB_SYSTEM;
            execute(&first);
            if(pthread_join(child,0)!=0) abort();
        } else execute(&first);
        completed(f,&first); ++n;
        if(b!=OCR_FAB_LANES) { completed(f,&second); ++n; }
        if(first.bad||second.bad) return OCR_FAB_SYSTEM;
    }
    return OCR_FAB_OK;
}
int ocr_fabric_run(ocr_fabric *f,uint64_t available_bytes,uint32_t workers) {
    return ocr_fabric_run_slice(f,available_bytes,workers,OCR_FAB_LANES);
}
int ocr_fabric_rank(ocr_fabric *f,uint32_t lane,uint64_t token,uint64_t *rank) {
    lane_slot *s=owned(f,lane,token);
    if(!s||!rank) return OCR_FAB_INVALID;
    if(s->phase!=DONE) return OCR_FAB_BUSY;
    *rank=s->rank; return OCR_FAB_OK;
}
int ocr_fabric_run_adaptive(ocr_fabric *f,ocr_thermal_policy *policy,uint64_t available_bytes,
    int32_t temperature_mc,uint32_t battery,uint32_t charging) {
    if(!f||!policy||policy->hot>1||temperature_mc< -20000||temperature_mc>120000||battery>100||charging>1)
        return OCR_FAB_INVALID;
    if(temperature_mc>=43000) policy->hot=1;
    else if(temperature_mc<=39500) policy->hot=0;
    if(policy->hot||available_bytes<160*OCR_MIB) return OCR_FAB_PRESSURE;
    if(!charging&&battery<=15) return ocr_fabric_run_slice(f,available_bytes,1,1);
    if(temperature_mc>=40000||available_bytes<192*OCR_MIB)
        return ocr_fabric_run_slice(f,available_bytes,1,4);
    return ocr_fabric_run_slice(f,available_bytes,2,OCR_FAB_LANES);
}
int ocr_fabric_result(ocr_fabric *f,uint32_t lane,uint64_t token,const ocr_snn_result **result) {
    lane_slot *s=owned(f,lane,token); if(!s||!result) return OCR_FAB_INVALID;
    if(s->phase!=DONE) return OCR_FAB_BUSY;
    *result=&s->result; return OCR_FAB_OK;
}
int ocr_fabric_release(ocr_fabric *f,uint32_t lane,uint64_t token) {
    lane_slot *s=owned(f,lane,token); if(!s) return OCR_FAB_INVALID;
    if(s->phase==QUEUED) return OCR_FAB_BUSY;
    s->phase=FREE; return OCR_FAB_OK;
}
#include "checkpoint.inc"
