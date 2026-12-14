#include "vulkan_renderer.h"
#include "siglus_key_finder.h"
#include "siglus_g00_decoder.h"
#include "siglus_scene_parser.h"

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


JNIEXPORT jstring JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeLoadG00Image(
        JNIEnv* env, jobject /*thiz*/, jbyteArray g00Bytes) {
    if (!g00Bytes) {
        return env->NewStringUTF("ERR|Null .g00 buffer");
    }
    jsize len = env->GetArrayLength(g00Bytes);
    jbyte* raw = env->GetByteArrayElements(g00Bytes, nullptr);
    if (!raw || len <= 0) {
        if (raw) env->ReleaseByteArrayElements(g00Bytes, raw, JNI_ABORT);
        return env->NewStringUTF("ERR|Empty .g00 buffer");
    }

    G00Image img = SiglusG00Decoder::decode(
        reinterpret_cast<const uint8_t*>(raw), static_cast<size_t>(len));
    env->ReleaseByteArrayElements(g00Bytes, raw, JNI_ABORT);

    if (!img.ok) {
        std::string msg = "ERR|" + img.error;
        return env->NewStringUTF(msg.c_str());
    }

    bool uploaded = false;
    {
        std::lock_guard<std::mutex> lock(gRendererMutex);
        if (gRenderer && gRenderer->isInitialized()) {
            uploaded = gRenderer->uploadRgbaTexture(img.rgba.data(), img.width, img.height);
        }
    }
    if (!uploaded) {
        return env->NewStringUTF("ERR|Vulkan renderer not ready for texture upload");
    }

    std::ostringstream oss;
    oss << "OK|" << img.width << "x" << img.height << " (g00 type " << static_cast<int>(img.type) << ")";
    return env->NewStringUTF(oss.str().c_str());
}

JNIEXPORT jobjectArray JNICALL
Java_com_ginharu_vulkanplayer_VulkanNativeBridge_nativeDecodeSceneChunk(
        JNIEnv* env, jobject /*thiz*/, jbyteArray chunkBytes, jbyteArray extraKey16, jboolean useExtraKey) {
    jclass strClass = env->FindClass("java/lang/String");
    if (!chunkBytes) {
        return env->NewObjectArray(0, strClass, nullptr);
    }

    jsize len = env->GetArrayLength(chunkBytes);
    jbyte* raw = env->GetByteArrayElements(chunkBytes, nullptr);
    if (!raw || len <= 0) {
        if (raw) env->ReleaseByteArrayElements(chunkBytes, raw, JNI_ABORT);
        return env->NewObjectArray(0, strClass, nullptr);
    }

    jbyte* keyRaw = nullptr;
    jsize keyLen = 0;
    if (extraKey16) {
        keyLen = env->GetArrayLength(extraKey16);
        if (keyLen == 16) {
            keyRaw = env->GetByteArrayElements(extraKey16, nullptr);
        }
    }

    SceneDecodeResult res = SiglusSceneParser::decodeSceneChunk(
        reinterpret_cast<const uint8_t*>(raw),
        static_cast<size_t>(len),
        reinterpret_cast<const uint8_t*>(keyRaw),
        useExtraKey == JNI_TRUE && keyRaw != nullptr);

    if (keyRaw) env->ReleaseByteArrayElements(extraKey16, keyRaw, JNI_ABORT);
    env->ReleaseByteArrayElements(chunkBytes, raw, JNI_ABORT);

    if (!res.ok) {
        LOGI("Scene decode error: %s", res.error.c_str());
        return env->NewObjectArray(0, strClass, nullptr);
    }

    jobjectArray outArr = env->NewObjectArray(static_cast<jsize>(res.lines.size()), strClass, nullptr);
    for (size_t i = 0; i < res.lines.size(); ++i) {
        jstring jstr = env->NewStringUTF(res.lines[i].c_str());
        env->SetObjectArrayElement(outArr, static_cast<jsize>(i), jstr);
        env->DeleteLocalRef(jstr);
    }
    return outArr;
}

} // extern "C"
