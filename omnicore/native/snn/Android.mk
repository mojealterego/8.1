LOCAL_PATH := $(call my-dir)

include $(CLEAR_VARS)
LOCAL_MODULE := libocr_fabric_jni
LOCAL_MODULE_CLASS := SHARED_LIBRARIES
LOCAL_MODULE_TAGS := optional
LOCAL_SDK_VERSION := 27
LOCAL_CFLAGS := -std=c11 -Wall -Wextra -Werror
LOCAL_SRC_FILES := src/snn.c src/fabric.c src/fabric_jni.c
ocr_snn_weights := $(call local-generated-sources-dir,COMMON)/weights.inc
$(ocr_snn_weights): $(LOCAL_PATH)/src/generate_weights.py
	@mkdir -p $(dir $@)
	python3 -I -c 'import pathlib,runpy,sys; pathlib.Path(sys.argv[2]).write_text(runpy.run_path(sys.argv[1])["generate"](),encoding="ascii")' $< $@
LOCAL_C_INCLUDES := $(LOCAL_PATH)/src $(dir $(ocr_snn_weights))
LOCAL_ADDITIONAL_DEPENDENCIES := $(ocr_snn_weights)
include $(BUILD_SHARED_LIBRARY)

include $(CLEAR_VARS)
LOCAL_MODULE_TAGS := optional
LOCAL_PACKAGE_NAME := OmniCoreSnn
LOCAL_CERTIFICATE := platform
LOCAL_JAVA_LANGUAGE_VERSION := 1.8
LOCAL_SDK_VERSION := 27
LOCAL_MANIFEST_FILE := android/AndroidManifest.xml
LOCAL_SRC_FILES := java/org/omnicore/snn/NativeFabric.java \
    android/src/org/omnicore/snn/SessionController.java \
    android/src/org/omnicore/snn/NativeBackend.java \
    android/src/org/omnicore/snn/OmniSnnService.java \
    android/src/org/omnicore/snn/IOmniSnn.aidl
LOCAL_AIDL_INCLUDES := $(LOCAL_PATH)/android/src
LOCAL_JNI_SHARED_LIBRARIES := libocr_fabric_jni
include $(BUILD_PACKAGE)
