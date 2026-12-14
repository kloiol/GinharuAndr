#include "vulkan_renderer.h"

#include <jni.h>
#include <android/log.h>
#include <android/native_window_jni.h>
#include <memory>
#include <mutex>

#define LOG_TAG "GinharuJNI"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)

namespace {
std::mutex gRendererMutex;
std::unique_ptr<VulkanRenderer> gRenderer;
ANativeWindow* gWindow = nullptr;
}

extern "C" {

JNIEXPORT jboolean JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeOnSurfaceCreated(
        JNIEnv* env, jobject /*thiz*/, jobject surface) {
    std::lock_guard<std::mutex> lock(gRendererMutex);
    if (gRenderer) {
        gRenderer->shutdown();
    }
    if (gWindow) {
        ANativeWindow_release(gWindow);
        gWindow = nullptr;
    }

    gWindow = ANativeWindow_fromSurface(env, surface);
    if (!gWindow) {
        return JNI_FALSE;
    }

    gRenderer = std::make_unique<VulkanRenderer>();
    return gRenderer->initialize(gWindow) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeOnSurfaceChanged(
        JNIEnv* /*env*/, jobject /*thiz*/, jint width, jint height) {
    std::lock_guard<std::mutex> lock(gRendererMutex);
    if (gRenderer && gRenderer->isInitialized()) {
        gRenderer->resize(width, height);
    }
}

JNIEXPORT jboolean JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeRenderFrame(
        JNIEnv* /*env*/, jobject /*thiz*/, jfloat phase) {
    std::lock_guard<std::mutex> lock(gRendererMutex);
    if (gRenderer && gRenderer->isInitialized()) {
        return gRenderer->renderFrame(phase) ? JNI_TRUE : JNI_FALSE;
    }
    return JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeOnSurfaceDestroyed(
        JNIEnv* /*env*/, jobject /*thiz*/) {
    std::lock_guard<std::mutex> lock(gRendererMutex);
    if (gRenderer) {
        gRenderer->shutdown();
        gRenderer.reset();
    }
    if (gWindow) {
        ANativeWindow_release(gWindow);
        gWindow = nullptr;
    }
}

JNIEXPORT jstring JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeGetVulkanDeviceInfo(
        JNIEnv* env, jobject /*thiz*/) {
    std::lock_guard<std::mutex> lock(gRendererMutex);
    std::string info = gRenderer ? gRenderer->getDeviceInfo() : "Vulkan surface inactive";
    return env->NewStringUTF(info.c_str());
}

JNIEXPORT jstring JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeNotifyGameConfig(
        JNIEnv* env, jobject /*thiz*/, jstring gameTitle, jboolean hasKeyToml, jstring encryptionMode) {
    const char* titleChars = env->GetStringUTFChars(gameTitle, nullptr);
    const char* modeChars = env->GetStringUTFChars(encryptionMode, nullptr);
    LOGI("SiglusEngine config staged: title=%s, key.toml=%s, string_encryption=%s",
         titleChars ? titleChars : "unknown",
         hasKeyToml ? "present" : "auto-bruteforce",
         modeChars ? modeChars : "xor");
    if (titleChars) env->ReleaseStringUTFChars(gameTitle, titleChars);
    if (modeChars) env->ReleaseStringUTFChars(encryptionMode, modeChars);
    return env->NewStringUTF("Native Vulkan host ready for SiglusEngine runtime integration");
}

} // extern "C"
