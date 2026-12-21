# Ginharu Vulkan Player (V19)

Builds a signed `arm64-v8a` Android release APK of the full Rust SiglusEngine runtime (`xmoezzz/siglus_rs`) via GitHub Actions and publishes it directly to the **Releases** tab.

## What's New in V19
- **Background & Lockscreen Pause/Resume**: Automatically halts the game loop, BGM, and all audio output when you leave the app or lock your phone, and resumes cleanly from the exact spot when you return.
- **Blurred VN Background Backdrop**: Replaces the solid black letterbox bars in vertical/portrait (and ultrawide) mode with a smoothly blurred, subtly dimmed full-screen version of the current VN background behind the crisp 16:9 game viewport.
- **Per-Game Orientation Picker**: Long-press any game icon -> **Orientation** to pick Landscape, Portrait (Vertical), or Auto.
- Persistent signing (`app/debug.keystore`) and `versionCode` (`1400+`) for seamless in-place APK upgrades.
