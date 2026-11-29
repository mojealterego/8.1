#ifndef OCR_PRIORITY_H
#define OCR_PRIORITY_H
#include <stdint.h>
#define OCR_PRIORITY_QUANTUM UINT64_C(500000)
#define OCR_PRIORITY_MAX_BYPASS UINT64_C(8)
static inline uint64_t ocr_priority_advance(uint64_t a,uint64_t b) {
    return b>UINT64_MAX-a?UINT64_MAX:a+b;
}
static inline uint64_t ocr_priority_deadline(uint64_t virtual_time,uint32_t w,uint32_t sf,uint32_t lc) {
    uint32_t score=(45*w+35*sf+20*lc)/100;
    if(score<50) score=50;
    return ocr_priority_advance(virtual_time,OCR_PRIORITY_QUANTUM*1000/score);
}
static inline int ocr_priority_before(uint64_t id,uint64_t admitted,uint64_t deadline,uint64_t vd,
    uint64_t other_id,uint64_t other_admitted,uint64_t other_deadline,uint64_t other_vd,uint64_t now,uint64_t count) {
    int a=count-admitted>=OCR_PRIORITY_MAX_BYPASS,b=count-other_admitted>=OCR_PRIORITY_MAX_BYPASS;
    if(a!=b) return a;
    if(a) return id<other_id;
    a=now>=deadline; b=now>=other_deadline;
    if(a!=b) return a;
    if(a) return id<other_id;
    return vd<other_vd||(vd==other_vd&&id<other_id);
}
#endif
