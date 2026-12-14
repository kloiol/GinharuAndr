# Gin'iro, Haruka — Native Android Vulkan Player Scaffold (V1)

Native Android application scaffold targeting **Vulkan 1.1** (via Android NDK C++17 + JNI) for running a legally owned copy of *Gin'iro, Haruka* (SiglusEngine) on Android.

## What Is Included

- **Native Vulkan 1.1 Renderer (`app/src/main/cpp/`)**: Initializes `VkInstance` (`VK_KHR_android_surface`), selects the GPU, creates a `VkSwapchainKHR`, `VkRenderPass`, framebuffers, and renders frames directly to an Android `SurfaceView` via `ANativeWindow`.
- **SiglusEngine Directory & `key.toml` Validator (`app/src/main/java/com/ginharu/vulkanplayer/`)**: Uses Android Storage Access Framework to pick your installed *Gin'iro, Haruka* game folder, checks for `Gameexe.dat`, `Scene.pck`, asset directories, and parses `key.toml` (16-byte secondary key + `override_string_encryption`).
- **GitHub Actions Cloud Build (`.github/workflows/build.yml`)**: Compiles the APK with Gradle 8.7, JDK 17, NDK 26.3, and CMake 3.22.1, signs it with a committed `app/debug.keystore` for in-place updates, and publishes the APK directly to the **Releases** tab when `publish_release` is enabled (default: `true`).

## How to Build on GitHub

1. Extract this archive and upload all files (preserving the `.github/workflows/build.yml` path) to a new GitHub repository.
2. Push to `main` (or trigger **Actions -> Build Android Vulkan APK -> Run workflow** with `publish_release` checked).
3. Download the compiled APK directly from your repository's **Releases** tab.

## Next Step: Integrating Full SiglusEngine Runtime

The native bridge (`jni_bridge.cpp` / `VulkanNativeBridge.kt`) exposes `nativeLoadGameDirectory(...)` and `nativeRenderFrame(...)` hooks where you can link `siglus_rs` (Rust `wgpu`/Vulkan static library) or custom `.pck`/`.g00` decoders.
