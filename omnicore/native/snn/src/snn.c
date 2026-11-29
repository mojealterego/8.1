#include "r3mem.h"
#include "weights.inc"
#define Q 4096
static const int width[6]={16,16,28,22,30,36};
static const int count[6]={16,12,10,8,6,16};
static const int threshold[6]={2130,2212,2253,2335,2417,2458};
static const int leak[6]={3482,3523,3441,3482,3604,3359};
/* Python // floors negative quotients; C truncates them. */
static int32_t div_floor(int32_t n,int32_t d) { return n/d-(n%d<0); }
static int32_t clip(int32_t x,int32_t cap) { return x>cap?cap:x< -cap?-cap:x; }
static int32_t abs32(int32_t x) { return x<0?-x:x; }
typedef struct { uint64_t start, previous, duration; uint32_t limit; ocr_snn_clock clock; void *context; ocr_snn_result *r; } budget;
static int charge(budget *b,uint32_t n) {
    uint64_t now=b->clock(b->context);
    if(now<b->previous || now-b->start>=b->duration) return OCR_SNN_TIME;
    b->previous=now;
    if(n>b->limit-b->r->work) return OCR_SNN_WORK;
    b->r->work+=n;
    return OCR_SNN_OK;
}
static int forward(int layer,int offset,const int32_t *input,const ocr_snn_state *old,
                   ocr_snn_state *next,int32_t *output,budget *b,ocr_r3mem *cache) {
    int status=charge(b,1);
    if(status) return status;
    int32_t dots[16]={0};
    int hit=0;
    if(cache) {
        if((status=charge(b,(uint32_t)(2*width[layer]+count[layer])))) return status;
        for(int e=0;e<2&&!hit;++e) {
            ocr_r3entry *entry=&cache->entries[layer][e];
            int same=entry->valid==1;
            for(int c=0;c<width[layer]&&same;++c) same=entry->key[c]==input[c];
            if(same) {
                for(int j=0;j<count[layer];++j) dots[j]=entry->dots[j];
                hit=1;
            }
        }
        if(hit) { if(cache->hits<UINT64_MAX) ++cache->hits; }
        else if(cache->misses<UINT64_MAX) ++cache->misses;
    }
    if(!hit) for(int j=0;j<count[layer];++j) {
        const int16_t *row=weights[offset+j];
        uint32_t cost=1;
        for(int c=0;c<width[layer];++c) if(row[c]) ++cost;
        if((status=charge(b,cost))) return status;
        int32_t acc=0;
        for(int c=0;c<width[layer];++c) if(row[c] && input[c]) {
            acc+=row[c]*input[c]; ++b->r->macs;
        }
        dots[j]=div_floor(acc,Q);
    }
    if(cache&&!hit) {
        if((status=charge(b,(uint32_t)(width[layer]+count[layer])))) return status;
        ocr_r3entry *entry=&cache->entries[layer][cache->next[layer]&1U];
        for(int c=0;c<width[layer];++c) entry->key[c]=input[c];
        for(int j=0;j<count[layer];++j) entry->dots[j]=dots[j];
        entry->valid=1; cache->next[layer]^=1U;
    }
    for(int j=0;j<count[layer];++j) {
        if((status=charge(b,1))) return status;
        int idx=offset+j;
        int32_t p=old->potential[idx], spike=0;
        uint8_t refractory=old->refractory[idx];
        if(refractory) { p=div_floor(p*leak[layer],2*Q); --refractory; }
        else {
            int32_t phase=(int32_t)(((next->tick%8192)*1843+(j+1)*2531+layer*977)%8192);
            int32_t gain=2867+1229*abs32(phase-Q)/Q;
            p=clip(div_floor(p*leak[layer],Q)+div_floor(dots[j]*gain,Q),5*Q/2);
            if(abs32(p)>=threshold[layer]) { spike=clip(p,Q); p=div_floor(p,4); refractory=1; }
        }
        next->potential[idx]=p; next->refractory[idx]=refractory;
        output[j]=clip(div_floor(72*spike+28*clip(p,Q),100),Q);
    }
    return OCR_SNN_OK;
}
static int32_t step(ocr_snn_state *state,ocr_r3mem *cache,const int32_t input[16],uint32_t limit,
                     uint64_t duration_ns,ocr_snn_clock clock,void *context,ocr_snn_result *out) {
    if(!out) return OCR_SNN_INVALID;
    *out=(ocr_snn_result){.status=OCR_SNN_INVALID};
    if(!state || !input || !clock || !limit || limit>100000 || !duration_ns || duration_ns>1000000000 || state->tick==UINT64_MAX) return out->status;
    for(int j=0;j<16;++j) if(input[j]<-Q || input[j]>Q || state->feedback[j]<-Q || state->feedback[j]>Q) return out->status;
    for(int j=0;j<68;++j) if(state->potential[j]<-5*Q/2 || state->potential[j]>5*Q/2 || state->refractory[j]>1) return out->status;
    budget b={.start=clock(context),.duration=duration_ns,.limit=limit,.clock=clock,.context=context,.r=out}; b.previous=b.start;
    ocr_snn_state next=*state; ++next.tick;
    int32_t perception[16], signal[36], values[36];
    int status=charge(&b,0);
    if(status) goto abort;
    for(int j=0;j<16;++j) signal[j]=clip(input[j]+div_floor(state->feedback[j],8),Q);
    if((status=forward(0,0,signal,state,&next,perception,&b,cache))) goto abort;
    if((status=forward(1,16,perception,state,&next,values,&b,cache))) goto abort;
    for(int j=0;j<16;++j) signal[j]=perception[j];
    for(int j=0;j<12;++j) signal[16+j]=values[j];
    if((status=forward(2,28,signal,state,&next,values+12,&b,cache))) goto abort;
    if((status=forward(3,38,values,state,&next,values+22,&b,cache))) goto abort;
    if((status=forward(4,46,values,state,&next,values+30,&b,cache))) goto abort;
    if((status=forward(5,52,values,state,&next,next.feedback,&b,cache))) goto abort;
    if((status=charge(&b,0))) goto abort;
    *state=next;
    for(int j=0;j<36;++j) out->outputs[j]=values[j];
abort:
    out->status=status; return status;
}
int32_t ocr_snn_step(ocr_snn_state *state,const int32_t input[16],uint32_t limit,
                     uint64_t duration_ns,ocr_snn_clock clock,void *context,ocr_snn_result *out) {
    return step(state,0,input,limit,duration_ns,clock,context,out);
}
int32_t ocr_snn_step_cached(ocr_snn_state *state,ocr_r3mem *cache,const int32_t input[16],
    uint32_t limit,uint64_t duration_ns,ocr_snn_clock clock,void *context,ocr_snn_result *out) {
    if(!cache) { if(out) *out=(ocr_snn_result){.status=OCR_SNN_INVALID}; return OCR_SNN_INVALID; }
    ocr_r3mem staged=*cache;
    int32_t result=step(state,&staged,input,limit,duration_ns,clock,context,out);
    if(result==OCR_SNN_OK) *cache=staged;
    return result;
}
