#define _GNU_SOURCE
#include "ipc_bus.h"
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include <errno.h>
static uint64_t instant;
static uint64_t fixed(void *p) { (void)p; return instant; }
static int fill(int32_t *v,void *p) { int n=*(int *)p; for(unsigned i=0;i<16;i++) v[i]=(n+(int)i*97)%8193-4096; return 0; }
static int capture(const ocr_snn_result *r,void *p) { *(ocr_snn_result *)p=*r; return 0; }
static int reject_fill(int32_t *v,void *p) { (void)v;(void)p;return 1; }
static int invalid_fill(int32_t *v,void *p) { (void)p;v[0]=4097;return 0; }
static int crash_fill(int32_t *v,void *p) { (void)p;v[0]=123;_exit(70); }
static int crash_read(const ocr_snn_result *r,void *p) { (void)r;(void)p;_exit(71); }
static uint64_t crash_clock(void *p) { unsigned *n=p; if(++*n==20) _exit(72);return instant; }
static void wait_exit(pid_t p,int expected) { int status;assert(waitpid(p,&status,0)==p&&WIFEXITED(status)&&WEXITSTATUS(status)==expected); }
static int make_fd(void) { char name[]="/tmp/ocr-ipc-XXXXXX";int fd=mkstemp(name);assert(fd>=0&&unlink(name)==0);return fd; }
static ocr_ipc_bus *init(int *fd) { *fd=make_fd();ocr_ipc_bus *b=0;assert(ocr_ipc_init_fd(*fd,&b)==0&&b);return b; }
static ocr_ipc_bus *reattach(ocr_ipc_bus *b,int fd) { ocr_ipc_detach(b);ocr_ipc_bus *w=0;assert(ocr_ipc_attach_fd(fd,&w)==0);return w; }
static uint32_t submit_frame(ocr_ipc_bus *b,int n,uint64_t duration) { uint32_t id=0;assert(ocr_ipc_publish(b,fill,&n,8192,duration,fixed,0,&id)==0&&id);return id; }
static void roundtrip(void) {
    int fd;ocr_ipc_bus *b=init(&fd);int to[2],from[2];assert(pipe(to)==0&&pipe(from)==0);pid_t pid=fork();assert(pid>=0);
    if(!pid) { close(to[1]);close(from[0]);ocr_ipc_detach(b);ocr_ipc_bus *w=0;assert(ocr_ipc_attach_fd(fd,&w)==0);close(fd);
        ocr_snn_state s={0};ocr_r3mem c={0};for(unsigned i=0;i<40;i++) { uint32_t id;assert(read(to[0],&id,sizeof(id))==sizeof(id));assert(ocr_ipc_execute(w,id,&s,&c,fixed,0)==0);assert(write(from[1],&id,sizeof(id))==sizeof(id)); }
        ocr_ipc_detach(w);_exit(0); }
    close(to[0]);close(from[1]);ocr_snn_state s={0};ocr_r3mem c={0};uint32_t last=0;
    for(unsigned i=0;i<40;i++) { int value=(int)i*213;uint32_t id=submit_frame(b,value,1000000),echo=0;assert(id>last);last=id;
        assert(write(to[1],&id,sizeof(id))==sizeof(id));assert(read(from[0],&echo,sizeof(echo))==sizeof(echo)&&echo==id);
        ocr_snn_result a,r;int32_t x[16];fill(x,&value);assert(ocr_snn_step_cached(&s,&c,x,8192,1000000,fixed,0,&a)==0);
        assert(ocr_ipc_read(b,id,capture,&r)==0);assert(a.status==r.status&&a.work==r.work&&a.macs==r.macs&&!memcmp(a.outputs,r.outputs,sizeof(a.outputs))); }
    close(to[1]);close(from[0]);wait_exit(pid,0);ocr_ipc_detach(b);close(fd);puts("PASS 40 cross-process frames, exact SNN/cache parity");
}
static void fencing(void) { int fd;ocr_ipc_bus *b=init(&fd);uint32_t a=submit_frame(b,1,1000),t=0;ocr_snn_result r;int n=0;
    assert(ocr_ipc_publish(b,fill,&n,8192,1000,fixed,0,&t)==OCR_IPC_BUSY);assert(ocr_ipc_read(b,a,capture,&r)==OCR_IPC_BUSY);
    assert(ocr_ipc_discard(b,a)==0);uint32_t next=submit_frame(b,2,1000);assert(next>a);assert(ocr_ipc_discard(b,a)==OCR_IPC_STALE);
    ocr_snn_state s={0};ocr_r3mem c={0};assert(ocr_ipc_execute(b,a,&s,&c,fixed,0)==OCR_IPC_STALE);assert(s.tick==0);
    assert(ocr_ipc_execute(b,next,&s,&c,fixed,0)==0&&s.tick==1);assert(ocr_ipc_execute(b,next,&s,&c,fixed,0)==OCR_IPC_BUSY);
    assert(ocr_ipc_read(b,next,capture,&r)==0);assert(ocr_ipc_read(b,next,capture,&r)==OCR_IPC_EMPTY);ocr_ipc_detach(b);close(fd);puts("PASS phase validation, fencing, bounded admission and no duplicate execution"); }
static void crashes(void) { int fd;ocr_ipc_bus *b=init(&fd);uint32_t id=0;pid_t p=fork();assert(p>=0);if(!p){b=reattach(b,fd);(void)ocr_ipc_publish(b,crash_fill,0,8192,1000,fixed,0,&id);_exit(99);}wait_exit(p,70);
    int n=0;assert(ocr_ipc_publish(b,fill,&n,8192,1000,fixed,0,&id)==OCR_IPC_RECOVERED);id=submit_frame(b,5,1000);assert(id>1);
    p=fork();assert(p>=0);if(!p){b=reattach(b,fd);ocr_snn_state s={0};ocr_r3mem c={0};unsigned calls=0;(void)ocr_ipc_execute(b,id,&s,&c,crash_clock,&calls);_exit(99);}wait_exit(p,72);
    assert(ocr_ipc_discard(b,id)==OCR_IPC_RECOVERED);assert(ocr_ipc_discard(b,id)==OCR_IPC_EMPTY);uint32_t next=submit_frame(b,5,1000);assert(next>id);
    ocr_snn_state s={0};ocr_r3mem c={0};assert(ocr_ipc_execute(b,next,&s,&c,fixed,0)==0);p=fork();assert(p>=0);if(!p){b=reattach(b,fd);(void)ocr_ipc_read(b,next,crash_read,0);_exit(99);}wait_exit(p,71);
    ocr_snn_result r;assert(ocr_ipc_read(b,next,capture,&r)==OCR_IPC_RECOVERED);assert(ocr_ipc_read(b,next,capture,&r)==OCR_IPC_EMPTY);assert(submit_frame(b,0,1000)>next);ocr_ipc_detach(b);close(fd);puts("PASS actual producer/worker/reader death, recovery and fencing"); }
static void deadlines(void) { int fd;ocr_ipc_bus *b=init(&fd);ocr_snn_state s={0};ocr_r3mem c={0};ocr_snn_result r;uint32_t id;
    instant=100;id=submit_frame(b,5,10);instant=110;assert(ocr_ipc_execute(b,id,&s,&c,fixed,0)==0);assert(ocr_ipc_read(b,id,capture,&r)==0&&r.status==OCR_SNN_TIME&&s.tick==0);
    instant=200;id=submit_frame(b,5,1000);instant=199;assert(ocr_ipc_execute(b,id,&s,&c,fixed,0)==0);assert(ocr_ipc_read(b,id,capture,&r)==0&&r.status==OCR_SNN_TIME&&s.tick==0);instant=0;
    ocr_ipc_detach(b);close(fd);puts("PASS queue deadline and clock regression rollback"); }
static void invalid(void) { int fd;ocr_ipc_bus *b=init(&fd),*other=0;uint32_t id=0;int n=0;
    assert(ocr_ipc_init_fd(fd,&other)==OCR_IPC_INVALID);assert(ocr_ipc_publish(b,invalid_fill,0,8192,1000,fixed,0,&id)==OCR_IPC_INVALID);
    assert(ocr_ipc_publish(b,reject_fill,0,8192,1000,fixed,0,&id)==OCR_IPC_CALLBACK);
    assert(ocr_ipc_publish(b,fill,&n,0,1000,fixed,0,&id)==OCR_IPC_INVALID);assert(ocr_ipc_publish(b,fill,&n,8192,0,fixed,0,&id)==OCR_IPC_INVALID);
    int bad=make_fd();assert(ocr_ipc_attach_fd(bad,&other)==OCR_IPC_INVALID);close(bad);
    assert(fchmod(fd,0644)==0);assert(ocr_ipc_attach_fd(fd,&other)==OCR_IPC_INVALID);assert(fchmod(fd,0600)==0);assert(ocr_ipc_attach_fd(fd,&other)==0);ocr_ipc_detach(other);
    id=submit_frame(b,0,1000);assert(ocr_ipc_discard(b,id)==0);ocr_ipc_detach(b);close(fd);puts("PASS descriptor validation, rejected writes and recovery"); }
static void transfer_fd(int socket,int fd) {
    char data='F';struct iovec io={.iov_base=&data,.iov_len=1};
    union { struct cmsghdr align;unsigned char bytes[CMSG_SPACE(sizeof(int))]; } ctrl={0};
    struct msghdr msg={.msg_iov=&io,.msg_iovlen=1,.msg_control=ctrl.bytes,.msg_controllen=sizeof(ctrl.bytes)};
    struct cmsghdr *h=CMSG_FIRSTHDR(&msg);h->cmsg_level=SOL_SOCKET;h->cmsg_type=SCM_RIGHTS;h->cmsg_len=CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(h),&fd,sizeof(fd));assert(sendmsg(socket,&msg,0)==1);
}
static int receive_fd(int socket) {
    char data=0;struct iovec io={.iov_base=&data,.iov_len=1};
    union { struct cmsghdr align;unsigned char bytes[CMSG_SPACE(sizeof(int))]; } ctrl={0};
    struct msghdr msg={.msg_iov=&io,.msg_iovlen=1,.msg_control=ctrl.bytes,.msg_controllen=sizeof(ctrl.bytes)};
    assert(recvmsg(socket,&msg,MSG_CMSG_CLOEXEC)==1&&data=='F'&&!(msg.msg_flags&MSG_CTRUNC));
    struct cmsghdr *h=CMSG_FIRSTHDR(&msg);assert(h&&h->cmsg_level==SOL_SOCKET&&h->cmsg_type==SCM_RIGHTS&&h->cmsg_len==CMSG_LEN(sizeof(int)));
    int fd;memcpy(&fd,CMSG_DATA(h),sizeof(fd));return fd;
}
static int pause_writer(int32_t *v,void *p) {
    int socket=*(int *)p;v[0]=2048;char c='W';assert(write(socket,&c,1)==1&&read(socket,&c,1)==1&&c=='G');return 0;
}
static void fd_transfer_and_contention(void) {
    int sockets[2];assert(socketpair(AF_UNIX,SOCK_STREAM,0,sockets)==0);pid_t pid=fork();assert(pid>=0);
    if(!pid) { close(sockets[0]);int fd=receive_fd(sockets[1]);ocr_ipc_bus *b=0;assert(ocr_ipc_attach_fd(fd,&b)==0);close(fd);
        uint32_t id=0;assert(ocr_ipc_publish(b,pause_writer,&sockets[1],8192,1000,fixed,0,&id)==0);
        assert(write(sockets[1],&id,sizeof(id))==sizeof(id));ocr_ipc_detach(b);close(sockets[1]);_exit(0); }
    close(sockets[1]);int fd;ocr_ipc_bus *b=init(&fd);transfer_fd(sockets[0],fd);
    char c;assert(read(sockets[0],&c,1)==1&&c=='W');uint32_t id=0;int n=0;
    assert(ocr_ipc_publish(b,fill,&n,8192,1000,fixed,0,&id)==OCR_IPC_BUSY);
    assert(write(sockets[0],"G",1)==1&&read(sockets[0],&id,sizeof(id))==sizeof(id)&&id);
    wait_exit(pid,0);ocr_snn_state s={0};ocr_r3mem cache={0};ocr_snn_result r;
    assert(ocr_ipc_execute(b,id,&s,&cache,fixed,0)==0&&s.tick==1);assert(ocr_ipc_read(b,id,capture,&r)==0&&r.status==0);
    close(sockets[0]);ocr_ipc_detach(b);close(fd);puts("PASS SCM_RIGHTS without inherited data FD, live lock contention and clean producer exit");
}
static unsigned calls;
static uint64_t regress(void *p) { (void)p;return ++calls<20?100:99; }
static int reject_read(const ocr_snn_result *r,void *p) { (void)r;(void)p;return 1; }
static void rollback_and_reader_retry(void) {
    int fd;ocr_ipc_bus *b=init(&fd);ocr_snn_state s={0};ocr_r3mem c={0};ocr_snn_result r;
    instant=100;uint32_t id=submit_frame(b,5000,1000);assert(ocr_ipc_execute(b,id,&s,&c,fixed,0)==0&&s.tick==1);
    assert(ocr_ipc_read(b,id,reject_read,0)==OCR_IPC_CALLBACK);assert(ocr_ipc_read(b,id,capture,&r)==0&&r.status==0);
    ocr_snn_state before=s;ocr_r3mem prior=c;id=submit_frame(b,6000,1000);calls=0;
    assert(ocr_ipc_execute(b,id,&s,&c,regress,0)==0);assert(ocr_ipc_read(b,id,capture,&r)==0&&r.status==OCR_SNN_TIME);
    assert(!memcmp(&before,&s,sizeof(s))&&!memcmp(&prior,&c,sizeof(c)));for(unsigned i=0;i<36;i++) assert(!r.outputs[i]);
    id=submit_frame(b,6000,1000);assert(ocr_ipc_execute(b,id,&s,&c,fixed,0)==0&&s.tick==2);assert(ocr_ipc_read(b,id,capture,&r)==0&&r.status==0);
    instant=0;ocr_ipc_detach(b);close(fd);puts("PASS mid-frame rollback, result callback rejection and recovery");
}
int main(void) { fd_transfer_and_contention();rollback_and_reader_retry();roundtrip(); fencing(); crashes(); deadlines(); invalid(); printf("mapping bytes=%zu\n",ocr_ipc_bytes());return 0; }
