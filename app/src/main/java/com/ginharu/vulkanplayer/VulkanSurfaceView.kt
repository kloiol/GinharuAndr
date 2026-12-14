package com.ginharu.vulkanplayer

import android.content.Context
import android.util.AttributeSet
import android.view.Choreographer
import android.view.SurfaceHolder
import android.view.SurfaceView

class VulkanSurfaceView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : SurfaceView(context, attrs), SurfaceHolder.Callback, Choreographer.FrameCallback {

    var onVulkanReady: ((Boolean, String) -> Unit)? = null

    private var renderingActive = false
    private var startTimeNanos = 0L

    init {
        holder.addCallback(this)
    }

    override fun surfaceCreated(holder: SurfaceHolder) {
        val ok = VulkanNativeBridge.nativeOnSurfaceCreated(holder.surface)
        val info = VulkanNativeBridge.nativeGetVulkanDeviceInfo()
        onVulkanReady?.invoke(ok, info)
        if (ok) {
            renderingActive = true
            startTimeNanos = System.nanoTime()
            Choreographer.getInstance().postFrameCallback(this)
        }
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
        if (renderingActive) {
            VulkanNativeBridge.nativeOnSurfaceChanged(width, height)
        }
    }

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        renderingActive = false
        Choreographer.getInstance().removeFrameCallback(this)
        VulkanNativeBridge.nativeOnSurfaceDestroyed()
    }

    override fun doFrame(frameTimeNanos: Long) {
        if (!renderingActive) return
        val elapsedSec = (frameTimeNanos - startTimeNanos) / 1_000_000_000.0f
        VulkanNativeBridge.nativeRenderFrame(elapsedSec * 1.4f)
        Choreographer.getInstance().postFrameCallback(this)
    }
}
