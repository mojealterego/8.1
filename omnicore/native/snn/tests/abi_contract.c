#include "fabric.h"
#include <stddef.h>
_Static_assert(sizeof(int32_t)==4 && sizeof(uint64_t)==8,"fixed widths");
_Static_assert(offsetof(ocr_snn_result,status)==0 && offsetof(ocr_snn_result,work)==4 && offsetof(ocr_snn_result,macs)==8 && offsetof(ocr_snn_result,outputs)==12,"result field offsets");
_Static_assert(sizeof(ocr_snn_result)==156,"Rust Frame ABI size");
_Static_assert(_Alignof(ocr_snn_result)==4,"Rust Frame ABI alignment");
_Static_assert(sizeof(ocr_thermal_policy)==4,"thermal policy ABI");
