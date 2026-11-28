#ifndef OCR_SCHEDULER_H
#define OCR_SCHEDULER_H
#include "snn.h"
#define OCR_LANES 28U
#define OCR_MAX_BYPASS 8U
/* 0..7 P, 8..23 E, 24..27 sparse. One queued frame and independent SNN state per lane.
 * Caller serializes operations and owns initialized storage. No concurrent calls,
 * no recursive clock callbacks, no mutation of fields outside the API. */
typedef struct {
    uint64_t id, admitted, deadline, virtual_deadline;
    uint32_t work_limit, pending;
    int32_t input[16];
} ocr_job;
typedef struct {
    ocr_snn_state states[OCR_LANES];
    ocr_job jobs[OCR_LANES];
    uint64_t issued, dispatched, virtual_time, last_clock;
    uint32_t clock_seen;
} ocr_scheduler;
typedef struct {
    uint64_t id;
    uint32_t lane;
    ocr_snn_result frame;
} ocr_completion;
enum { OCR_SCHED_OK=0, OCR_SCHED_EMPTY=1, OCR_SCHED_BUSY=2,
       OCR_SCHED_INVALID=3, OCR_SCHED_CLOCK=4, OCR_SCHED_EXHAUSTED=5 };
void ocr_scheduler_init(ocr_scheduler *s);
/* Scores normalized to 0..1000, speedup 1000 means >=4x. Budget includes queue time.
 * On success returns a unique ID. On failure leaves queue unchanged. */
int ocr_scheduler_submit(ocr_scheduler *s, uint32_t lane, const int32_t input[16],
    uint32_t warmth, uint32_t speedup, uint32_t criticality, uint32_t work_limit,
    uint64_t budget_ns, uint64_t now, uint64_t *id);
/* Dispatches one frame or emits an expired completion; no implicit retry.
 * OCR_SCHED_OK means a completion, not necessarily a committed SNN frame. */
int ocr_scheduler_dispatch(ocr_scheduler *s, ocr_snn_clock clock, void *context, ocr_completion *out);
#endif
