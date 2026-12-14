#include "vulkan_renderer.h"
#include "siglus_key_finder.h"

#include <jni.h>
#include <android/log.h>
#include <android/native_window_jni.h>
#include <iomanip>
#include <memory>
#include <mutex>
#include <sstream>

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
    return env->NewStringUTF("Native Vulkan host ready");
}

JNIEXPORT jstring JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeBruteForceGameexeKey(
        JNIEnv* env, jobject /*thiz*/, jbyteArray gameexeBytes, jbyteArray exeBytes) {
    if (!gameexeBytes) {
        return env->NewStringUTF("ERR||Gameexe.dat byte array is null");
    }

    jsize len = env->GetArrayLength(gameexeBytes);
    jbyte* raw = env->GetByteArrayElements(gameexeBytes, nullptr);
    if (!raw || len <= 0) {
        if (raw) env->ReleaseByteArrayElements(gameexeBytes, raw, JNI_ABORT);
        return env->NewStringUTF("ERR||Empty Gameexe.dat buffer");
    }

    jsize exeLen = exeBytes ? env->GetArrayLength(exeBytes) : 0;
    jbyte* exeRaw = (exeBytes && exeLen > 0) ? env->GetByteArrayElements(exeBytes, nullptr) : nullptr;

    KeyRecoveryResult res = SiglusKeyFinder::bruteForceGameexe(
        reinterpret_cast<const uint8_t*>(raw),
        static_cast<size_t>(len),
        reinterpret_cast<const uint8_t*>(exeRaw),
        static_cast<size_t>(exeLen));

    if (exeRaw) env->ReleaseByteArrayElements(exeBytes, exeRaw, JNI_ABORT);
    env->ReleaseByteArrayElements(gameexeBytes, raw, JNI_ABORT);

    std::ostringstream hexKey;
    hexKey << std::hex << std::uppercase << std::setfill('0');
    for (size_t i = 0; i < res.key.size(); ++i) {
        if (i > 0) hexKey << ",";
        hexKey << "0x" << std::setw(2) << static_cast<int>(res.key[i]);
    }

    std::ostringstream payload;
    payload << (res.verifiedLzss ? "OK" : "EST") << "|"
            << hexKey.str() << "|"
            << res.message;
    if (!res.previewLine.empty()) {
        payload << " | Preview: " << res.previewLine;
    }

    LOGI("Brute-force result: %s", payload.str().c_str());
    return env->NewStringUTF(payload.str().c_str());
}

} // extern "C"
