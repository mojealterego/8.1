#include "r3mem.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
extern int32_t ocr_snn_step_reference(ocr_snn_state *,const int32_t[16],uint32_t,uint64_t,ocr_snn_clock,void *,ocr_snn_result *);
static uint64_t clock_zero(void *p) { (void)p; return 0; }
static void state_equal(const ocr_snn_state *a,const ocr_snn_state *b) {
    assert(a->tick==b->tick && !memcmp(a->potential,b->potential,sizeof(a->potential)) && !memcmp(a->refractory,b->refractory,sizeof(a->refractory)) && !memcmp(a->feedback,b->feedback,sizeof(a->feedback)));
}
int main(void) {
    ocr_snn_state original={0},uncached={0},cached={0}; ocr_r3mem cache={0};
    ocr_snn_result a,b,c; uint32_t seed=81;
    for(unsigned i=0;i<200;i++) {
        int32_t input[16]={0};
        if(i>=4 && i%5) for(unsigned j=0;j<16;j++) { seed=1664525U*seed+1013904223U; input[j]=(int32_t)(seed%8193)-4096; }
        assert(ocr_snn_step_reference(&original,input,8192,1000,clock_zero,0,&a)==0);
        assert(ocr_snn_step(&uncached,input,8192,1000,clock_zero,0,&b)==0);
        assert(ocr_snn_step_cached(&cached,&cache,input,8192,1000,clock_zero,0,&c)==0);
        assert(a.work==b.work && a.macs==b.macs);
        assert(!memcmp(a.outputs,b.outputs,sizeof(a.outputs)) && !memcmp(a.outputs,c.outputs,sizeof(a.outputs)));
        state_equal(&original,&uncached); state_equal(&original,&cached);
    }
    puts("PASS 200 frames, original/uncached/cached parity, seed=81");
}
