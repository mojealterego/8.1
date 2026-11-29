#include "fabric.h"
#include <jni.h>
#include <stdlib.h>
#include <stdint.h>
_Static_assert(sizeof(jint)==sizeof(int32_t),"JNI jint ABI");
_Static_assert(sizeof(uintptr_t)<=sizeof(jlong),"JNI handle ABI");
typedef struct { ocr_fabric *fabric; ocr_thermal_policy thermal; } bridge;
static bridge *ptr(jlong handle) { return (bridge *)(uintptr_t)handle; }
static void fail(JNIEnv *env,const char *type,const char *reason) {
    jclass cls=(*env)->FindClass(env,type);
    if(cls) { (*env)->ThrowNew(env,cls,reason); (*env)->DeleteLocalRef(env,cls); }
}
static void state_error(JNIEnv *env) { fail(env,"java/lang/IllegalStateException","fabric_operation_failed"); }
static void input_error(JNIEnv *env) { fail(env,"java/lang/IllegalArgumentException","invalid_fabric_argument"); }
JNIEXPORT jlong JNICALL Java_org_omnicore_snn_NativeFabric_create(JNIEnv *env,jclass cls) {
    (void)env; (void)cls;
    bridge *b=calloc(1,sizeof(*b)); if(!b) return 0;
    b->fabric=ocr_fabric_create(); if(!b->fabric) { free(b); return 0; }
    return (jlong)(uintptr_t)b;
}
JNIEXPORT void JNICALL Java_org_omnicore_snn_NativeFabric_destroy(JNIEnv *env,jclass cls,jlong handle) {
    (void)env; (void)cls; bridge *b=ptr(handle); if(b) { ocr_fabric_destroy(b->fabric); free(b); }
}
JNIEXPORT jlong JNICALL Java_org_omnicore_snn_NativeFabric_enqueue(JNIEnv *env,jclass cls,jlong handle,jint lane,
    jintArray array,jint limit,jlong duration,jint warmth,jint speedup,jint criticality) {
    (void)cls; bridge *b=ptr(handle);
    if(!b) { state_error(env); return 0; }
    if(!array||(*env)->GetArrayLength(env,array)!=16||lane<0||lane>=28||limit<1||limit>100000||duration<1||duration>1000000000||
        warmth<0||warmth>1000||speedup<0||speedup>1000||criticality<0||criticality>1000) { input_error(env); return 0; }
    jint input[16]; (*env)->GetIntArrayRegion(env,array,0,16,input);
    if((*env)->ExceptionCheck(env)) return 0;
    for(unsigned i=0;i<16;i++) if(input[i]<-4096||input[i]>4096) { input_error(env); return 0; }
    uint64_t token; int32_t *buffer;
    if(ocr_fabric_acquire(b->fabric,(uint32_t)lane,&token,&buffer)) { state_error(env); return 0; }
    for(unsigned i=0;i<16;i++) buffer[i]=input[i];
    if(token>INT64_MAX||ocr_fabric_submit_priority(b->fabric,(uint32_t)lane,token,(uint32_t)limit,(uint64_t)duration,
        (uint32_t)warmth,(uint32_t)speedup,(uint32_t)criticality)) {
        (void)ocr_fabric_release(b->fabric,(uint32_t)lane,token); state_error(env); return 0;
    }
    return (jlong)token;
}
JNIEXPORT jint JNICALL Java_org_omnicore_snn_NativeFabric_execute(JNIEnv *env,jclass cls,jlong handle,
    jlong available,jint temperature,jint battery,jboolean charging) {
    (void)cls; bridge *b=ptr(handle);
    if(!b) { state_error(env); return OCR_FAB_INVALID; }
    if(available<0||battery<0||battery>100||temperature< -20000||temperature>120000) { input_error(env); return OCR_FAB_INVALID; }
    return ocr_fabric_run_adaptive(b->fabric,&b->thermal,(uint64_t)available,temperature,(uint32_t)battery,charging?1U:0U);
}
JNIEXPORT jintArray JNICALL Java_org_omnicore_snn_NativeFabric_read(JNIEnv *env,jclass cls,jlong handle,jint lane,jlong token) {
    (void)cls; bridge *b=ptr(handle); const ocr_snn_result *r;
    if(!b||lane<0||lane>=28||token<=0||ocr_fabric_result(b->fabric,(uint32_t)lane,(uint64_t)token,&r)) { state_error(env); return 0; }
    jint result[39]={r->status,(jint)r->work,(jint)r->macs};
    for(unsigned i=0;i<36;i++) result[i+3]=r->outputs[i];
    jintArray out=(*env)->NewIntArray(env,39);
    if(out) (*env)->SetIntArrayRegion(env,out,0,39,result);
    return out;
}
JNIEXPORT void JNICALL Java_org_omnicore_snn_NativeFabric_discard(JNIEnv *env,jclass cls,jlong handle,jint lane,jlong token) {
    (void)cls; bridge *b=ptr(handle);
    if(!b||lane<0||lane>=28||token<=0||ocr_fabric_release(b->fabric,(uint32_t)lane,(uint64_t)token)) state_error(env);
}
