#define _POSIX_C_SOURCE 200809L
#include "fabric.h"
#include <pthread.h>
#include <stdlib.h>
#include <time.h>
enum { FREE, LEASED, QUEUED, DONE };
typedef struct {
    ocr_snn_state state; ocr_r3mem cache; ocr_snn_result result;
    int32_t input[16]; uint64_t token,deadline; uint32_t limit,phase;
} lane_slot;
struct ocr_fabric { lane_slot lanes[OCR_FAB_LANES]; uint64_t issued; };
static uint64_t now(void *unused) {
    (void)unused; struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)!=0) return UINT64_MAX;
    return (uint64_t)t.tv_sec*1000000000ULL+(uint64_t)t.tv_nsec;
}
ocr_fabric *ocr_fabric_create(void) { return calloc(1,sizeof(ocr_fabric)); }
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
    lane_slot *s=owned(f,lane,token);
    if(!s||!limit||limit>100000||!budget_ns||budget_ns>1000000000ULL) return OCR_FAB_INVALID;
    if(s->phase!=LEASED) return OCR_FAB_BUSY;
    for(unsigned j=0;j<16;++j) if(s->input[j]<-4096||s->input[j]>4096) return OCR_FAB_INVALID;
    uint64_t t=now(0); if(t==UINT64_MAX||budget_ns>UINT64_MAX-t) return OCR_FAB_SYSTEM;
    s->deadline=t+budget_ns; s->limit=limit; s->phase=QUEUED; return OCR_FAB_OK;
}
typedef struct { ocr_fabric *f; unsigned index,stride; } wave;
static void *execute(void *arg) {
    wave *w=arg;
    for(unsigned i=w->index;i<OCR_FAB_LANES;i+=w->stride) {
        lane_slot *s=&w->f->lanes[i]; if(s->phase!=QUEUED) continue;
        uint64_t t=now(0); s->result=(ocr_snn_result){.status=OCR_SNN_TIME};
        if(t<s->deadline) {
            ocr_snn_state staged=s->state; ocr_r3mem cache=s->cache;
            int rc=ocr_snn_step_cached(&staged,&cache,s->input,s->limit,s->deadline-t,now,0,&s->result);
            uint64_t end=now(0);
            if(end<t||end>=s->deadline) s->result=(ocr_snn_result){.status=OCR_SNN_TIME};
            else if(rc==OCR_SNN_OK) { s->state=staged; s->cache=cache; }
        }
        s->phase=DONE;
    }
    return 0;
}
int ocr_fabric_run(ocr_fabric *f,uint64_t available_bytes,uint32_t workers) {
    if(!f||workers<1||workers>2) return OCR_FAB_INVALID;
    if(available_bytes<160*OCR_MIB) return OCR_FAB_PRESSURE;
    wave a={f,0,workers},b={f,1,workers};
    if(workers==1) { execute(&a); return OCR_FAB_OK; }
    pthread_attr_t attr; pthread_t child;
    if(pthread_attr_init(&attr)!=0) return OCR_FAB_SYSTEM;
    int rc=pthread_attr_setstacksize(&attr,256*1024);
    if(!rc) rc=pthread_create(&child,&attr,execute,&b);
    pthread_attr_destroy(&attr);
    if(rc) return OCR_FAB_SYSTEM;
    execute(&a);
    /* Valid joinable thread created here, never detached or cancelled. Fail-stop
     * on an unexpected join error rather than expose live stack/slot storage. */
    if(pthread_join(child,0)!=0) abort();
    return OCR_FAB_OK;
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
