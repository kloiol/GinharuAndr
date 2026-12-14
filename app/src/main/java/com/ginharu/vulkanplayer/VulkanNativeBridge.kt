package com.ginharu.vulkanplayer

import android.view.Surface

object VulkanNativeBridge {
    init {
        System.loadLibrary("ginharu_vulkan")
    }

    external fun nativeOnSurfaceCreated(surface: Surface): Boolean
    external fun nativeOnSurfaceChanged(width: Int, height: Int)
    external fun nativeRenderFrame(phase: Float): Boolean
    external fun nativeOnSurfaceDestroyed()
    external fun nativeGetVulkanDeviceInfo(): String
    external fun nativeNotifyGameConfig(
        gameTitle: String,
        hasKeyToml: Boolean,
        encryptionMode: String
    ): String
    external fun nativeBruteForceGameexeKey(
        gameexeBytes: ByteArray,
        exeBytes: ByteArray?
    ): String
    external fun nativeLoadG00Image(g00Bytes: ByteArray): String
    external fun nativeDecodeSceneChunk(
        chunkBytes: ByteArray,
        extraKey16: ByteArray?,
        useExtraKey: Boolean
    ): Array<String>
}
