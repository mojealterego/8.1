#ifndef OCR_IPC_BUS_H
#define OCR_IPC_BUS_H
#include "r3mem.h"
#include <stddef.h>
typedef struct ocr_ipc_bus ocr_ipc_bus;
enum { OCR_IPC_OK=0, OCR_IPC_INVALID=1, OCR_IPC_BUSY=2, OCR_IPC_EMPTY=3,
       OCR_IPC_STALE=4, OCR_IPC_RECOVERED=5, OCR_IPC_SYSTEM=6,
       OCR_IPC_CALLBACK=7, OCR_IPC_EXHAUSTED=8 };
/* One mailbox per logical context. Trusted same-ABI peers only; the supervisor
 * distributes an unlinked private regular-file FD after exclusive initialization.
 * Caller retains FD ownership and must never truncate it while mapped.
 * Exactly one active handle per process and mailbox; external calls serialized.
 * POSIX record locks require no close of ANY FD to this inode during a call.
 * After fork detach inherited handle and attach using the original FD. */
int ocr_ipc_init_fd(int fd,ocr_ipc_bus **out);
int ocr_ipc_attach_fd(int fd,ocr_ipc_bus **out);
void ocr_ipc_detach(ocr_ipc_bus *bus);
size_t ocr_ipc_bytes(void);
/* Callbacks borrow mapped storage only during the call, must not reenter or
 * retain pointers, and must return normally (no cancellation/longjmp). Clock
 * is trusted, nonblocking, shared monotonic domain in both processes. */
typedef int (*ocr_ipc_writer)(int32_t input[16],void *context);
typedef int (*ocr_ipc_reader)(const ocr_snn_result *result,void *context);
int ocr_ipc_publish(ocr_ipc_bus *bus,ocr_ipc_writer writer,void *context,
    uint32_t limit,uint64_t duration,ocr_snn_clock clock,void *clock_context,uint32_t *token);
/* Worker owns the state/cache exclusively. No automatic retry after death;
 * restore the worker's last checkpoint separately. OK denotes a completion,
 * not necessarily a successful frame. */
int ocr_ipc_execute(ocr_ipc_bus *bus,uint32_t token,ocr_snn_state *state,ocr_r3mem *cache,
    ocr_snn_clock clock,void *context);
int ocr_ipc_read(ocr_ipc_bus *bus,uint32_t token,ocr_ipc_reader reader,void *context);
int ocr_ipc_discard(ocr_ipc_bus *bus,uint32_t token);
#endif
