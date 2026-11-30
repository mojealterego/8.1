#define _POSIX_C_SOURCE 200809L
#include "fabric.h"
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/file.h>
#include <sys/wait.h>
#include <unistd.h>
static uint64_t fixed(void *p) { (void)p; return 0; }
static unsigned mode, syncs;
int __real_renameat(int,const char *,int,const char *);
int __wrap_renameat(int a,const char *b,int c,const char *d) {
    if(mode==1) { errno=EIO; return -1; }
    if(mode==2) _exit(77);
    return __real_renameat(a,b,c,d);
}
int __real_fsync(int);
int __wrap_fsync(int fd) {
    if(mode==3 && ++syncs==2) { errno=EIO; return -1; }
    return __real_fsync(fd);
}
static uint64_t frame(ocr_fabric *f,unsigned lane,int value,int32_t out[36]) {
    uint64_t id; int32_t *in; const ocr_snn_result *r;
    assert(ocr_fabric_acquire(f,lane,&id,&in)==0);
    for(unsigned i=0;i<16;i++) in[i]=(value+(int)i*173)%8193-4096;
    assert(ocr_fabric_submit(f,lane,id,8192,1000000)==0);
    assert(ocr_fabric_run(f,160*OCR_MIB,1)==0);
    assert(ocr_fabric_result(f,lane,id,&r)==0 && r->status==0);
    if(out) memcpy(out,r->outputs,36*sizeof(int32_t));
    assert(ocr_fabric_release(f,lane,id)==0); return id;
}
static void equivalent(void) {
    ocr_fabric *a=ocr_fabric_create_clock(fixed,0),*b=ocr_fabric_create_clock(fixed,0); assert(a&&b);
    unsigned char data[OCR_CHECKPOINT_BYTES], copy[OCR_CHECKPOINT_BYTES];
    uint64_t last=0;
    for(unsigned j=0;j<84;j++) last=frame(a,j%28,(int)(j*67),0);
    assert(ocr_checkpoint_export(a,data,sizeof(data))==0);
    assert(ocr_checkpoint_import(b,data,sizeof(data))==0);
    assert(ocr_checkpoint_export(b,copy,sizeof(copy))==0 && !memcmp(data,copy,sizeof(data)));
    for(unsigned j=0;j<140;j++) {
        int32_t x[36],y[36]; uint64_t n=frame(a,j%28,(int)(j*191),x),m=frame(b,j%28,(int)(j*191),y);
        assert(n==m && m>last && !memcmp(x,y,sizeof(x)));
    }
    assert(ocr_checkpoint_export(a,data,sizeof(data))==0 && ocr_checkpoint_export(b,copy,sizeof(copy))==0 && !memcmp(data,copy,sizeof(data)));
    assert(ocr_checkpoint_import(b,data,sizeof(data))==OCR_CK_BUSY);
    ocr_fabric_destroy(a); ocr_fabric_destroy(b); puts("PASS 28 lanes, 140 restored frames and token continuity");
}
static uint32_t crc(const unsigned char *p,size_t n) {
    uint32_t c=~0U; while(n--) { c^=*p++; for(unsigned j=0;j<8;j++) c=(c>>1)^((0U-(c&1U))&0xedb88320U); } return ~c;
}
static void resign(unsigned char *p) {
    uint32_t c=crc(p,OCR_CHECKPOINT_BYTES-4);
    for(unsigned j=0;j<4;j++) p[OCR_CHECKPOINT_BYTES-4+j]=(unsigned char)(c>>(24-j*8));
}
static void corrupt(void) {
    ocr_fabric *a=ocr_fabric_create_clock(fixed,0),*b=ocr_fabric_create_clock(fixed,0); assert(a&&b);
    unsigned char good[OCR_CHECKPOINT_BYTES], bad[OCR_CHECKPOINT_BYTES], empty[OCR_CHECKPOINT_BYTES], after[OCR_CHECKPOINT_BYTES];
    frame(a,0,100,0); assert(ocr_checkpoint_export(a,good,sizeof(good))==0); assert(ocr_checkpoint_export(b,empty,sizeof(empty))==0);
    assert(ocr_checkpoint_import(b,good,sizeof(good)-1)==OCR_CK_INVALID);
    for(size_t i=0;i<sizeof(good);i+=113) {
        memcpy(bad,good,sizeof(bad)); bad[i]^=1;
        assert(ocr_checkpoint_import(b,bad,sizeof(bad))==OCR_CK_CORRUPT);
    }
    /* Valid CRC, invalid state: first potential encoding exceeds 20480. */
    memcpy(bad,good,sizeof(bad)); memset(bad+32,255,4); resign(bad);
    assert(ocr_checkpoint_import(b,bad,sizeof(bad))==OCR_CK_CORRUPT);
    /* Valid CRC, dispatch counter above issued. */
    memcpy(bad,good,sizeof(bad)); memset(bad+16,255,8); resign(bad);
    assert(ocr_checkpoint_import(b,bad,sizeof(bad))==OCR_CK_CORRUPT);
    assert(ocr_checkpoint_export(b,after,sizeof(after))==0 && !memcmp(empty,after,sizeof(empty)));
    assert(ocr_checkpoint_import(b,good,sizeof(good))==0);
    ocr_fabric_destroy(a); ocr_fabric_destroy(b); puts("PASS corruption, bounds, transactional import");
}
static void active(void) {
    ocr_fabric *f=ocr_fabric_create_clock(fixed,0); assert(f); unsigned char data[OCR_CHECKPOINT_BYTES]; uint64_t id; int32_t *in;
    assert(ocr_fabric_acquire(f,0,&id,&in)==0);
    assert(ocr_checkpoint_export(f,data,sizeof(data))==OCR_CK_BUSY);
    assert(ocr_fabric_submit(f,0,id,8192,1000000)==0);
    assert(ocr_checkpoint_export(f,data,sizeof(data))==OCR_CK_BUSY);
    assert(ocr_fabric_run(f,160*OCR_MIB,1)==0);
    assert(ocr_checkpoint_export(f,data,sizeof(data))==OCR_CK_BUSY);
    assert(ocr_fabric_release(f,0,id)==0);
    assert(ocr_checkpoint_export(f,data,sizeof(data))==0);
    ocr_fabric_destroy(f); puts("PASS active leases, pending and unconsumed results rejected");
}
static void equal_disk(int dir,ocr_fabric *f) {
    ocr_fabric *r=ocr_fabric_create_clock(fixed,0); assert(r);
    unsigned char a[OCR_CHECKPOINT_BYTES],b[OCR_CHECKPOINT_BYTES];
    assert(ocr_checkpoint_load(r,dir)==0);
    assert(ocr_checkpoint_export(f,a,sizeof(a))==0 && ocr_checkpoint_export(r,b,sizeof(b))==0 && !memcmp(a,b,sizeof(a)));
    ocr_fabric_destroy(r);
}
static void lock_and_file_validation(void) {
    char path[]="/tmp/ocr-ck-lock-XXXXXX"; assert(mkdtemp(path));
    int dir=open(path,O_RDONLY|O_DIRECTORY); assert(dir>=0);
    ocr_fabric *a=ocr_fabric_create_clock(fixed,0),*b=ocr_fabric_create_clock(fixed,0); assert(a&&b);
    assert(ocr_checkpoint_save(a,AT_FDCWD)==OCR_CK_INVALID);
    assert(ocr_checkpoint_load(b,AT_FDCWD)==OCR_CK_INVALID);
    assert(flock(dir,LOCK_EX|LOCK_NB)==0);
    assert(ocr_checkpoint_save(a,dir)==OCR_CK_BUSY && ocr_checkpoint_load(b,dir)==OCR_CK_BUSY);
    assert(flock(dir,LOCK_UN)==0);
    mode_t old=umask(0777);
    assert(ocr_checkpoint_save(a,dir)==0); umask(old);
    struct stat st; assert(fstatat(dir,"snn.checkpoint",&st,0)==0 && (st.st_mode&0777)==0600);
    assert(linkat(dir,"snn.checkpoint",dir,"second",0)==0);
    assert(ocr_checkpoint_load(b,dir)==OCR_CK_CORRUPT);
    assert(unlinkat(dir,"second",0)==0);
    int fd=openat(dir,"snn.checkpoint",O_WRONLY|O_APPEND); assert(fd>=0);
    assert(write(fd,"x",1)==1 && close(fd)==0);
    assert(ocr_checkpoint_load(b,dir)==OCR_CK_CORRUPT);
    assert(ocr_checkpoint_save(a,dir)==0); equal_disk(dir,a);
    assert(unlinkat(dir,"snn.checkpoint",0)==0 && close(dir)==0 && rmdir(path)==0);
    ocr_fabric_destroy(a); ocr_fabric_destroy(b);
    puts("PASS exclusive lock, explicit directory FD, restrictive umask, hardlink and oversized file");
}
static void disk(void) {
    char path[]="/tmp/ocr-ck-XXXXXX"; assert(mkdtemp(path));
    int dir=open(path,O_RDONLY|O_DIRECTORY); assert(dir>=0);
    ocr_fabric *a=ocr_fabric_create_clock(fixed,0),*b=ocr_fabric_create_clock(fixed,0); assert(a&&b);
    frame(a,0,200,0); frame(b,0,200,0); assert(ocr_checkpoint_save(a,dir)==0); equal_disk(dir,b);
    frame(a,0,500,0); mode=1; assert(ocr_checkpoint_save(a,dir)==OCR_CK_IO); mode=0; equal_disk(dir,b);
    pid_t child=fork(); assert(child>=0);
    if(child==0) { mode=2; (void)ocr_checkpoint_save(a,dir); _exit(78); }
    int status; assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==77);
    equal_disk(dir,b); assert(ocr_checkpoint_save(a,dir)==0); equal_disk(dir,a);
    frame(a,0,1000,0); mode=3; syncs=0; assert(ocr_checkpoint_save(a,dir)==OCR_CK_UNCERTAIN); mode=0; equal_disk(dir,a);
    assert(fchmod(dir,0755)==0); assert(ocr_checkpoint_save(a,dir)==OCR_CK_INVALID); assert(fchmod(dir,0700)==0);
    assert(unlinkat(dir,"snn.checkpoint",0)==0);
    assert(symlinkat("/etc/passwd",dir,"snn.checkpoint")==0);
    ocr_fabric *fresh=ocr_fabric_create_clock(fixed,0); assert(fresh);
    assert(ocr_checkpoint_load(fresh,dir)==OCR_CK_IO);
    ocr_fabric_destroy(fresh); assert(unlinkat(dir,"snn.checkpoint",0)==0);
    close(dir); assert(rmdir(path)==0); ocr_fabric_destroy(a); ocr_fabric_destroy(b);
    puts("PASS atomic file replacement, process crash, uncertain fsync, private directory and symlink rejection");
}
int main(void) { equivalent(); corrupt(); active(); disk(); lock_and_file_validation(); return 0; }
