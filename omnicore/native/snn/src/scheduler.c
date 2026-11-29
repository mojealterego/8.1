#include "scheduler.h"
#include "priority.h"
_Static_assert(OCR_MAX_BYPASS==OCR_PRIORITY_MAX_BYPASS,"aging contract");
void ocr_scheduler_init(ocr_scheduler *s) { if(s) *s=(ocr_scheduler){0}; }
static int valid_clock(const ocr_scheduler *s,uint64_t now) { return !s->clock_seen || now>=s->last_clock; }
int ocr_scheduler_submit(ocr_scheduler *s,uint32_t lane,const int32_t input[16],
    uint32_t warmth,uint32_t speedup,uint32_t criticality,uint32_t work_limit,
    uint64_t budget_ns,uint64_t now,uint64_t *id) {
    if(!s||!input||!id||lane>=OCR_LANES||warmth>1000||speedup>1000||criticality>1000||
       !work_limit||work_limit>100000||!budget_ns||budget_ns>1000000000ULL||budget_ns>UINT64_MAX-now) return OCR_SCHED_INVALID;
    for(unsigned i=0;i<16;i++) if(input[i]<-4096||input[i]>4096) return OCR_SCHED_INVALID;
    if(!valid_clock(s,now)) return OCR_SCHED_CLOCK;
    if(s->jobs[lane].pending) return OCR_SCHED_BUSY;
    if(s->issued==UINT64_MAX) return OCR_SCHED_EXHAUSTED;
    ocr_job job={.id=s->issued+1,.admitted=s->dispatched,.deadline=now+budget_ns,
        .virtual_deadline=ocr_priority_deadline(s->virtual_time,warmth,speedup,criticality),.work_limit=work_limit,.pending=1};
    for(unsigned i=0;i<16;i++) job.input[i]=input[i];
    s->jobs[lane]=job; s->issued=job.id; s->clock_seen=1; s->last_clock=now; *id=job.id;
    return OCR_SCHED_OK;
}
/* Aged work FIFO first, then expired work FIFO, then virtual deadline. */
static int better(const ocr_job *a,const ocr_job *b,uint64_t now,uint64_t count) {
    return ocr_priority_before(a->id,a->admitted,a->deadline,a->virtual_deadline,
        b->id,b->admitted,b->deadline,b->virtual_deadline,now,count);
}
typedef struct { ocr_snn_clock real; void *ctx; uint64_t start,last; int first,bad; } clock_guard;
/* The SNN measures the entire dispatch budget from the captured first instant. */
static uint64_t guarded_clock(void *opaque) {
    clock_guard *g=opaque;
    if(g->first) { g->first=0; return g->start; }
    uint64_t now=g->real(g->ctx);
    if(now<g->last) g->bad=1;
    else g->last=now;
    return g->bad?UINT64_MAX:now;
}
int ocr_scheduler_dispatch(ocr_scheduler *s,ocr_snn_clock clock,void *context,ocr_completion *out) {
    if(!s||!clock||!out) return OCR_SCHED_INVALID;
    *out=(ocr_completion){0};
    uint64_t now=clock(context);
    if(!valid_clock(s,now)) return OCR_SCHED_CLOCK;
    s->clock_seen=1; s->last_clock=now;
    unsigned lane=OCR_LANES;
    for(unsigned i=0;i<OCR_LANES;i++) if(s->jobs[i].pending &&
       (lane==OCR_LANES||better(&s->jobs[i],&s->jobs[lane],now,s->dispatched))) lane=i;
    if(lane==OCR_LANES) return OCR_SCHED_EMPTY;
    ocr_job *job=&s->jobs[lane];
    out->id=job->id; out->lane=lane;
    if(now>=job->deadline) out->frame.status=OCR_SNN_TIME;
    else {
        ocr_snn_state staged=s->states[lane];
        clock_guard guard={.real=clock,.ctx=context,.start=now,.last=now,.first=1};
        int status=ocr_snn_step(&staged,job->input,job->work_limit,job->deadline-now,guarded_clock,&guard,&out->frame);
        uint64_t end=clock(context);
        if(guard.bad||end<guard.last||end>=job->deadline) {
            out->frame.status=OCR_SNN_TIME;
            for(unsigned i=0;i<36;i++) out->frame.outputs[i]=0;
        } else if(status==OCR_SNN_OK) s->states[lane]=staged;
        s->last_clock=end<guard.last?guard.last:end;
    }
    job->pending=0;
    ++s->dispatched; /* <= issued; issued never wraps */
    s->virtual_time=ocr_priority_advance(s->virtual_time,OCR_PRIORITY_QUANTUM);
    return OCR_SCHED_OK;
}
