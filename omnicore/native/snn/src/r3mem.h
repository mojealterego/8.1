#ifndef OCR_R3MEM_H
#define OCR_R3MEM_H
#include "snn.h"
/* Caller initializes to zero and never modifies fields except via the API.
 * Per context, six partitions, two exact entries per layer, FIFO eviction. */
typedef struct { int32_t key[36], dots[16]; uint32_t valid; } ocr_r3entry;
typedef struct { ocr_r3entry entries[6][2]; uint32_t next[6]; uint64_t hits, misses; } ocr_r3mem;
int32_t ocr_snn_step_cached(ocr_snn_state *state, ocr_r3mem *cache, const int32_t input[16],
    uint32_t limit, uint64_t duration_ns, ocr_snn_clock clock, void *context, ocr_snn_result *out);
#endif
