# Ginharu Vulkan Player (V12)

Builds a signed `arm64-v8a` Android release APK of the full Rust SiglusEngine runtime (`xmoezzz/siglus_rs`) via GitHub Actions and publishes it directly to the **Releases** tab.

## What's New in V12
- **Per-Game Screen Orientation Picker**: Long-press any game icon in the library -> **Orientation** to choose **Landscape**, **Portrait (Vertical)**, or **Auto (Follow Device)**. Your choice is saved per game and applied immediately when launching.
- Keeps persistent signing (`app/debug.keystore`) and monotonically increasing `versionCode` (`1200+`) for seamless in-place APK upgrades.
- Includes Android `wgpu` mobile limits fix and detailed startup error dialog.
