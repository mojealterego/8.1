#ifndef OCR_FABRIC_H
#define OCR_FABRIC_H
#include "r3mem.h"
#include <stddef.h>
#define OCR_MIB UINT64_C(1048576)
#define OCR_FAB_LANES 28U
typedef struct ocr_fabric ocr_fabric;
enum { OCR_FAB_OK=0, OCR_FAB_INVALID=1, OCR_FAB_BUSY=2, OCR_FAB_PRESSURE=3, OCR_FAB_SYSTEM=4 };
/* Single external owner, no concurrent API calls. Internal workers use disjoint lanes.
 * Leased pointers are valid only until submit (input) or release (result).
 * No calls with outstanding pointers except their documented lifecycle operations. */
ocr_fabric *ocr_fabric_create(void);
void ocr_fabric_destroy(ocr_fabric *f);
size_t ocr_fabric_bytes(void);
int ocr_fabric_acquire(ocr_fabric *f,uint32_t lane,uint64_t *token,int32_t **input);
int ocr_fabric_submit(ocr_fabric *f,uint32_t lane,uint64_t token,uint32_t limit,uint64_t budget_ns);
/* Advisory trusted MemAvailable snapshot, not reservation. At most two OS workers.
 * Runs all queued lanes in lane order per worker, not virtual-deadline priority. */
int ocr_fabric_run(ocr_fabric *f,uint64_t available_bytes,uint32_t workers);
int ocr_fabric_result(ocr_fabric *f,uint32_t lane,uint64_t token,const ocr_snn_result **result);
int ocr_fabric_release(ocr_fabric *f,uint32_t lane,uint64_t token);
#endif
