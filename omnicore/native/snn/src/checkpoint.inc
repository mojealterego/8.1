/* Included once in fabric.c, which owns the private Fabric representation. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#define CK_FILE "snn.checkpoint"
#define CK_TEMP ".snn.checkpoint.tmp"
static const unsigned char ck_magic[8]={'O','C','R','S','N','0','0','1'};
_Static_assert(OCR_CHECKPOINT_BYTES==24+OCR_FAB_LANES*(8+68*4+68+16*4)+4,"checkpoint format");
static void ck_put(unsigned char **p,uint64_t n,unsigned bytes) {
    for(unsigned i=bytes;i>0;--i) *(*p)++=(unsigned char)(n>>((i-1)*8));
}
static uint64_t ck_get(const unsigned char **p,unsigned bytes) {
    uint64_t n=0; while(bytes--) n=(n<<8)|*(*p)++; return n;
}
static uint32_t ck_crc(const unsigned char *p,size_t n) {
    uint32_t c=~0U;
    while(n--) { c^=*p++; for(unsigned j=0;j<8;j++) c=(c>>1)^((0U-(c&1U))&0xedb88320U); }
    return ~c;
}
static int ck_idle(const ocr_fabric *f) {
    for(unsigned i=0;i<OCR_FAB_LANES;i++) if(f->lanes[i].phase!=FREE) return 0;
    return f->submitted==f->dispatched;
}
int ocr_checkpoint_export(const ocr_fabric *f,unsigned char *data,size_t size) {
    if(!f||!data||size!=OCR_CHECKPOINT_BYTES) return OCR_CK_INVALID;
    if(!ck_idle(f)) return OCR_CK_BUSY;
    unsigned char *p=data;
    memcpy(p,ck_magic,sizeof(ck_magic)); p+=sizeof(ck_magic);
    ck_put(&p,f->issued,8); ck_put(&p,f->dispatched,8);
    for(unsigned i=0;i<OCR_FAB_LANES;i++) {
        const ocr_snn_state *s=&f->lanes[i].state;
        ck_put(&p,s->tick,8);
        for(unsigned j=0;j<68;j++) ck_put(&p,(uint32_t)(s->potential[j]+10240),4);
        for(unsigned j=0;j<68;j++) *p++=s->refractory[j];
        for(unsigned j=0;j<16;j++) ck_put(&p,(uint32_t)(s->feedback[j]+4096),4);
    }
    ck_put(&p,ck_crc(data,size-4),4);
    return OCR_CK_OK;
}
int ocr_checkpoint_import(ocr_fabric *f,const unsigned char *data,size_t size) {
    if(!f||!data||size!=OCR_CHECKPOINT_BYTES) return OCR_CK_INVALID;
    if(f->issued||!ck_idle(f)) return OCR_CK_BUSY;
    const unsigned char *p=data+size-4;
    if(ck_get(&p,4)!=ck_crc(data,size-4)||memcmp(data,ck_magic,sizeof(ck_magic))) return OCR_CK_CORRUPT;
    p=data+sizeof(ck_magic);
    uint64_t issued=ck_get(&p,8),dispatched=ck_get(&p,8),remaining=dispatched;
    if(dispatched>issued) return OCR_CK_CORRUPT;
    ocr_snn_state states[OCR_FAB_LANES]={0};
    for(unsigned i=0;i<OCR_FAB_LANES;i++) {
        ocr_snn_state *s=&states[i]; s->tick=ck_get(&p,8);
        if(s->tick>remaining) return OCR_CK_CORRUPT;
        remaining-=s->tick;
        for(unsigned j=0;j<68;j++) {
            uint64_t n=ck_get(&p,4); if(n>20480) return OCR_CK_CORRUPT;
            s->potential[j]=(int32_t)n-10240;
        }
        for(unsigned j=0;j<68;j++) { if(*p>1) return OCR_CK_CORRUPT; s->refractory[j]=*p++; }
        for(unsigned j=0;j<16;j++) {
            uint64_t n=ck_get(&p,4); if(n>8192) return OCR_CK_CORRUPT;
            s->feedback[j]=(int32_t)n-4096;
        }
    }
    for(unsigned i=0;i<OCR_FAB_LANES;i++) f->lanes[i].state=states[i];
    f->issued=issued; f->submitted=f->dispatched=dispatched;
    f->virtual_time=dispatched>UINT64_MAX/OCR_PRIORITY_QUANTUM?UINT64_MAX:dispatched*OCR_PRIORITY_QUANTUM;
    f->last_clock=0;
    return OCR_CK_OK;
}
/* Open a separate file description for lock ownership, even if the caller's
 * directory FD is inherited by a child. Nonblocking advisory lock. */
static int ck_lock(int dirfd,int *locked) {
    if(dirfd<0) return OCR_CK_INVALID;
    int fd=openat(dirfd,".",O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);
    if(fd<0) return OCR_CK_IO;
    struct stat st;
    if(fstat(fd,&st)<0) { close(fd); return OCR_CK_IO; }
    if(!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&077)) { close(fd); return OCR_CK_INVALID; }
    if(flock(fd,LOCK_EX|LOCK_NB)<0) { int e=errno; close(fd); return e==EWOULDBLOCK?OCR_CK_BUSY:OCR_CK_IO; }
    *locked=fd; return OCR_CK_OK;
}
static int ck_write(int fd,const unsigned char *p,size_t n) {
    while(n) { ssize_t r=write(fd,p,n); if(r<0&&errno==EINTR) continue; if(r<=0) return OCR_CK_IO; p+=r; n-=(size_t)r; }
    return OCR_CK_OK;
}
static int ck_read(int fd,unsigned char *p,size_t n) {
    while(n) { ssize_t r=read(fd,p,n); if(r<0&&errno==EINTR) continue; if(r<0) return OCR_CK_IO; if(!r) return OCR_CK_CORRUPT; p+=r; n-=(size_t)r; }
    unsigned char extra; ssize_t r;
    do { r=read(fd,&extra,1); } while(r<0&&errno==EINTR);
    return r<0?OCR_CK_IO:r?OCR_CK_CORRUPT:OCR_CK_OK;
}
int ocr_checkpoint_save(const ocr_fabric *f,int dirfd) {
    unsigned char data[OCR_CHECKPOINT_BYTES];
    int rc=ocr_checkpoint_export(f,data,sizeof(data)); if(rc) return rc;
    int dir; rc=ck_lock(dirfd,&dir); if(rc) return rc;
    if(unlinkat(dir,CK_TEMP,0)<0&&errno!=ENOENT) { close(dir); return OCR_CK_IO; }
    int fd=openat(dir,CK_TEMP,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);
    if(fd<0) { close(dir); return OCR_CK_IO; }
    rc=fchmod(fd,0600)<0?OCR_CK_IO:ck_write(fd,data,sizeof(data));
    if(!rc&&fsync(fd)<0) rc=OCR_CK_IO;
    if(close(fd)<0&&!rc) rc=OCR_CK_IO;
    if(!rc&&renameat(dir,CK_TEMP,dir,CK_FILE)<0) rc=OCR_CK_IO;
    if(rc) (void)unlinkat(dir,CK_TEMP,0);
    else if(fsync(dir)<0) rc=OCR_CK_UNCERTAIN;
    close(dir); return rc;
}
int ocr_checkpoint_load(ocr_fabric *f,int dirfd) {
    if(!f) return OCR_CK_INVALID;
    if(f->issued||!ck_idle(f)) return OCR_CK_BUSY;
    int dir; int rc=ck_lock(dirfd,&dir); if(rc) return rc;
    int fd=openat(dir,CK_FILE,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) { close(dir); return OCR_CK_IO; }
    struct stat st;
    if(fstat(fd,&st)<0) rc=OCR_CK_IO;
    else if(!S_ISREG(st.st_mode)||st.st_uid!=geteuid()||st.st_nlink!=1||(st.st_mode&077)||st.st_size!=OCR_CHECKPOINT_BYTES) rc=OCR_CK_CORRUPT;
    unsigned char data[OCR_CHECKPOINT_BYTES];
    if(!rc) rc=ck_read(fd,data,sizeof(data));
    if(close(fd)<0&&!rc) rc=OCR_CK_IO;
    if(!rc) rc=ocr_checkpoint_import(f,data,sizeof(data));
    close(dir); return rc;
}
