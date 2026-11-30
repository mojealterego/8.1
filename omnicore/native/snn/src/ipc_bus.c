#define _GNU_SOURCE
#include "ipc_bus.h"
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
enum { EMPTY, REQUEST, RESULT };
typedef struct {
    uint32_t magic, bytes;
    _Atomic uint32_t dirty, issued;
    uint32_t phase, token, limit;
    uint64_t admitted, deadline;
    int32_t input[16];
    ocr_snn_result result;
} shared_bus;
struct ocr_ipc_bus { shared_bus *shared; int fd; pid_t owner; int active; };
#define MAGIC UINT32_C(0x4f495032)
size_t ocr_ipc_bytes(void) { return sizeof(shared_bus); }
static int fd_valid(int fd,off_t size) {
    struct stat s;
    if(fd<0||fstat(fd,&s)<0) return 0;
    int flags=fcntl(fd,F_GETFL);
    return flags>=0&&(flags&O_ACCMODE)==O_RDWR&&S_ISREG(s.st_mode)&&s.st_uid==geteuid()&&
        s.st_nlink==0&&!(s.st_mode&077)&&s.st_size==size;
}
static ocr_ipc_bus *map(int fd) {
    int owned=fcntl(fd,F_DUPFD_CLOEXEC,0); if(owned<0) return 0;
    void *p=mmap(0,sizeof(shared_bus),PROT_READ|PROT_WRITE,MAP_SHARED,owned,0);
    if(p==MAP_FAILED) { close(owned);return 0; }
    ocr_ipc_bus *b=calloc(1,sizeof(*b));
    if(!b) { munmap(p,sizeof(shared_bus));close(owned);return 0; }
    b->shared=p;b->fd=owned;b->owner=getpid();return b;
}
int ocr_ipc_init_fd(int fd,ocr_ipc_bus **out) {
    if(!out||!fd_valid(fd,0)) return OCR_IPC_INVALID;
    *out=0;
    if(ftruncate(fd,sizeof(shared_bus))<0) return OCR_IPC_SYSTEM;
    ocr_ipc_bus *b=map(fd); if(!b) return OCR_IPC_SYSTEM;
    shared_bus *m=b->shared; memset(m,0,sizeof(*m));
    atomic_init(&m->issued,0);atomic_init(&m->dirty,0);
    if(!atomic_is_lock_free(&m->issued)||!atomic_is_lock_free(&m->dirty)) { ocr_ipc_detach(b);return OCR_IPC_SYSTEM; }
    m->bytes=sizeof(*m);m->magic=MAGIC;*out=b;return OCR_IPC_OK;
}
int ocr_ipc_attach_fd(int fd,ocr_ipc_bus **out) {
    if(!out||!fd_valid(fd,sizeof(shared_bus))) return OCR_IPC_INVALID;
    *out=0;ocr_ipc_bus *b=map(fd);if(!b) return OCR_IPC_SYSTEM;
    shared_bus *m=b->shared;
    if(m->magic!=MAGIC||m->bytes!=sizeof(*m)||!atomic_is_lock_free(&m->issued)||!atomic_is_lock_free(&m->dirty)) { ocr_ipc_detach(b);return OCR_IPC_INVALID; }
    *out=b;return OCR_IPC_OK;
}
void ocr_ipc_detach(ocr_ipc_bus *b) {
    if(b&&!b->active) { (void)munmap(b->shared,sizeof(shared_bus));(void)close(b->fd);free(b); }
}
static void clear(shared_bus *b) {
    b->phase=EMPTY;b->token=0;b->limit=0;b->admitted=b->deadline=0;
    memset(b->input,0,sizeof(b->input));memset(&b->result,0,sizeof(b->result));
}
/* Record locks are process-associated and released on process exit, even
 * when another process has inherited/received the same file description. */
static int unlock(ocr_ipc_bus *b,int rc) {
    atomic_store_explicit(&b->shared->dirty,0,memory_order_seq_cst);
    struct flock f={.l_type=F_UNLCK,.l_whence=SEEK_SET};
    int r;do { r=fcntl(b->fd,F_SETLK,&f); } while(r<0&&errno==EINTR);
    b->active=0;return r==0?rc:OCR_IPC_SYSTEM;
}
static int lock(ocr_ipc_bus *b) {
    if(!b||b->owner!=getpid()) return OCR_IPC_INVALID;
    if(b->active) return OCR_IPC_BUSY;
    struct flock f={.l_type=F_WRLCK,.l_whence=SEEK_SET};
    int r;do { r=fcntl(b->fd,F_SETLK,&f); } while(r<0&&errno==EINTR);
    if(r<0) return errno==EACCES||errno==EAGAIN?OCR_IPC_BUSY:OCR_IPC_SYSTEM;
    b->active=1;
    if(atomic_exchange_explicit(&b->shared->dirty,1,memory_order_seq_cst)) {
        clear(b->shared); /* never reset the lock-free atomic token counter */
        return unlock(b,OCR_IPC_RECOVERED);
    }
    return OCR_IPC_OK;
}
static int match(shared_bus *b,uint32_t token) {
    if(b->phase==EMPTY) return OCR_IPC_EMPTY;
    return b->token==token?OCR_IPC_OK:OCR_IPC_STALE;
}
int ocr_ipc_publish(ocr_ipc_bus *b,ocr_ipc_writer writer,void *context,
    uint32_t limit,uint64_t duration,ocr_snn_clock clock,void *clock_context,uint32_t *token) {
    if(!writer||!clock||!token||!limit||limit>100000||!duration||duration>1000000000ULL) return OCR_IPC_INVALID;
    int rc=lock(b);if(rc) return rc;
    shared_bus *m=b->shared;
    if(m->phase!=EMPTY) return unlock(b,OCR_IPC_BUSY);
    uint32_t prev=atomic_load_explicit(&m->issued,memory_order_relaxed);
    if(prev==UINT32_MAX) return unlock(b,OCR_IPC_EXHAUSTED);
    uint64_t start=clock(clock_context);
    if(start==UINT64_MAX||duration>UINT64_MAX-start) return unlock(b,OCR_IPC_INVALID);
    atomic_store_explicit(&m->issued,prev+1,memory_order_relaxed);
    clear(m);
    if(writer(m->input,context)) { clear(m);return unlock(b,OCR_IPC_CALLBACK); }
    for(unsigned i=0;i<16;i++) if(m->input[i]<-4096||m->input[i]>4096) { clear(m);return unlock(b,OCR_IPC_INVALID); }
    m->token=prev+1;m->limit=limit;m->admitted=start;m->deadline=start+duration;m->phase=REQUEST;
    *token=m->token;return unlock(b,OCR_IPC_OK);
}
typedef struct { ocr_snn_clock clock;void *context;uint64_t last;int first,bad; } guard;
static uint64_t guarded(void *p) {
    guard *g=p;if(g->first) { g->first=0;return g->last; }
    uint64_t t=g->clock(g->context);
    if(t==UINT64_MAX||t<g->last) g->bad=1;else g->last=t;
    return g->bad?UINT64_MAX:t;
}
int ocr_ipc_execute(ocr_ipc_bus *b,uint32_t token,ocr_snn_state *state,ocr_r3mem *cache,
    ocr_snn_clock clock,void *context) {
    if(!token||!state||!cache||!clock) return OCR_IPC_INVALID;
    int rc=lock(b);if(rc) return rc;
    shared_bus *m=b->shared;
    if((rc=match(m,token))) return unlock(b,rc);
    if(m->phase!=REQUEST) return unlock(b,OCR_IPC_BUSY);
    uint64_t t=clock(context);m->result=(ocr_snn_result){.status=OCR_SNN_TIME};
    if(t>=m->admitted&&t<m->deadline) {
        ocr_snn_state staged=*state;ocr_r3mem cached=*cache;
        guard g={.clock=clock,.context=context,.last=t,.first=1};
        rc=ocr_snn_step_cached(&staged,&cached,m->input,m->limit,m->deadline-t,guarded,&g,&m->result);
        uint64_t end=guarded(&g);
        if(g.bad||end>=m->deadline) m->result=(ocr_snn_result){.status=OCR_SNN_TIME};
        else if(rc==OCR_SNN_OK) { *state=staged;*cache=cached; }
    }
    m->phase=RESULT;return unlock(b,OCR_IPC_OK);
}
int ocr_ipc_read(ocr_ipc_bus *b,uint32_t token,ocr_ipc_reader reader,void *context) {
    if(!token||!reader) return OCR_IPC_INVALID;
    int rc=lock(b);if(rc) return rc;
    shared_bus *m=b->shared;
    if((rc=match(m,token))) return unlock(b,rc);
    if(m->phase!=RESULT) return unlock(b,OCR_IPC_BUSY);
    if(reader(&m->result,context)) return unlock(b,OCR_IPC_CALLBACK);
    clear(m);return unlock(b,OCR_IPC_OK);
}
int ocr_ipc_discard(ocr_ipc_bus *b,uint32_t token) {
    if(!token) return OCR_IPC_INVALID;
    int rc=lock(b);if(rc) return rc;
    shared_bus *m=b->shared;
    if((rc=match(m,token))) return unlock(b,rc);
    clear(m);return unlock(b,OCR_IPC_OK);
}
