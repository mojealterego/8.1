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
/* Trusted clock must be monotonic, nonblocking and thread-safe. Context lives
 * until destroy. Use default create for production CLOCK_MONOTONIC. */
ocr_fabric *ocr_fabric_create_clock(ocr_snn_clock clock,void *context);
void ocr_fabric_destroy(ocr_fabric *f);
size_t ocr_fabric_bytes(void);
int ocr_fabric_acquire(ocr_fabric *f,uint32_t lane,uint64_t *token,int32_t **input);
int ocr_fabric_submit(ocr_fabric *f,uint32_t lane,uint64_t token,uint32_t limit,uint64_t budget_ns);
int ocr_fabric_submit_priority(ocr_fabric *f,uint32_t lane,uint64_t token,uint32_t limit,uint64_t budget_ns,
    uint32_t warmth,uint32_t speedup,uint32_t criticality);
/* Advisory trusted MemAvailable snapshot, not reservation. At most two OS workers.
 * Select ranked waves; rank is dispatch order, not OS completion order.
 * On SYSTEM earlier waves may be complete, unstarted waves remain queued. */
int ocr_fabric_run(ocr_fabric *f,uint64_t available_bytes,uint32_t workers);
int ocr_fabric_run_slice(ocr_fabric *f,uint64_t available_bytes,uint32_t workers,uint32_t max_frames);
int ocr_fabric_rank(ocr_fabric *f,uint32_t lane,uint64_t token,uint64_t *rank);
/* Initialize policy to zero. Trusted sample: milli-Celsius, battery 0..100,
 * charging 0 or 1. Hysteresis 43/39.5 C; low battery limits one frame per call.
 * This is an admission policy, not measured joules or OS thermal control. */
typedef struct { uint32_t hot; } ocr_thermal_policy;
int ocr_fabric_run_adaptive(ocr_fabric *f,ocr_thermal_policy *policy,uint64_t available_bytes,
    int32_t temperature_mc,uint32_t battery,uint32_t charging);
int ocr_fabric_result(ocr_fabric *f,uint32_t lane,uint64_t token,const ocr_snn_result **result);
int ocr_fabric_release(ocr_fabric *f,uint32_t lane,uint64_t token);
/* Version 1: canonical big-endian, 28 lanes, CRC32 (not authentication).
 * All leases must be released. Import only into a fresh fabric. Cache is cold
 * after restore; deadlines and old results are not persisted. */
#define OCR_CHECKPOINT_BYTES 11564U
enum { OCR_CK_OK=0, OCR_CK_INVALID=1, OCR_CK_BUSY=2, OCR_CK_IO=4,
       OCR_CK_CORRUPT=5, OCR_CK_UNCERTAIN=6 };
int ocr_checkpoint_export(const ocr_fabric *f,unsigned char *data,size_t size);
int ocr_checkpoint_import(ocr_fabric *f,const unsigned char *data,size_t size);
/* dirfd is an owned, private directory (0700 or stricter), dedicated names
 * snn.checkpoint and .snn.checkpoint.tmp. Cooperating processes use flock.
 * UNCERTAIN means rename succeeded but directory fsync failed. */
int ocr_checkpoint_save(const ocr_fabric *f,int dirfd);
int ocr_checkpoint_load(ocr_fabric *f,int dirfd);
#endif
