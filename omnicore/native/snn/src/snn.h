#ifndef OCR_SNN_H
#define OCR_SNN_H
#include <stdint.h>
/* Caller owns and serializes each state, initially zero. All pointers refer to
 * valid nonoverlapping objects; clock is monotonic ns, trusted and nonblocking.
 * No allocation. A failed frame never mutates state; output is zero on failure. */
typedef struct { uint64_t tick; int32_t potential[68]; uint8_t refractory[68]; int32_t feedback[16]; } ocr_snn_state;
typedef struct { int32_t status; uint32_t work, macs; int32_t outputs[36]; } ocr_snn_result;
typedef uint64_t (*ocr_snn_clock)(void *);
enum { OCR_SNN_OK=0, OCR_SNN_WORK=1, OCR_SNN_TIME=2, OCR_SNN_INVALID=3 };
int32_t ocr_snn_step(ocr_snn_state *state, const int32_t input[16], uint32_t limit,
                     uint64_t duration_ns, ocr_snn_clock clock, void *context, ocr_snn_result *out);
#endif
