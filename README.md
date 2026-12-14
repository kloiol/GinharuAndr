# Gin'iro, Haruka — Native Android Vulkan Player (V3)

Native Android application targeting **Vulkan 1.1+** (NDK C++17 + JNI) for running a legally owned copy of *Gin'iro, Haruka* (SiglusEngine) on Android.

## What's New in V3

- **True Edge-to-Edge Fullscreen (No Camera Cutout Bar)**: Configures `LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS` (API 30+) / `shortEdges` (API 28+) and immersive sticky system bar hiding so the Vulkan canvas fills the entire display behind the punch-hole camera.
- **Native SiglusEngine 16-Byte Key Brute-Forcer + `key.toml` Writer**: Reads `Gameexe.dat` from your selected game folder, runs native C++ key recovery + Siglus LZSS decompression verification, and saves `key.toml` directly into the game directory.
- **Seamless In-Place APK Upgrades**: Uses the same `applicationId` (`com.ginharu.vulkanplayer`), preserves the exact `app/debug.keystore` from V1/V2, and guarantees monotonically increasing `versionCode` (`300 + GITHUB_RUN_NUMBER`).
- **Direct GitHub Releases Publishing**: `.github/workflows/build.yml` publishes the built APK directly to your repository's **Releases** tab (controlled by `publish_release`, default `true`).
