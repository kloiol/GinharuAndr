# Ginharu Vulkan Player (V21)

Builds a signed `arm64-v8a` Android release APK of the full Rust SiglusEngine runtime (`xmoezzz/siglus_rs`) via GitHub Actions and publishes it directly to the **Releases** tab.

## What's New in V21
- **Background & Lockscreen Pause/Resume**: Automatically halts the game loop, BGM, and all audio output when you leave the app or lock your phone, and resumes cleanly from the exact spot when you return.
- **Blurred VN Background Backdrop**: Replaces the solid black letterbox bars in vertical/portrait (and ultrawide) mode with a smoothly blurred, subtly dimmed full-screen version of the current VN background behind the crisp 16:9 game viewport.
- **Per-Game Orientation Picker**: Long-press any game icon -> **Orientation** to pick Landscape, Portrait (Vertical), or Auto.
- Persistent signing (`app/debug.keystore`) and `versionCode` (`1400+`) for seamless in-place APK upgrades.

### V21 Changes
- Fixed in-game mobile phone camera capture & gallery saving in *Gin'iro, Haruka* (`SAVE_CAPTURE_BUFFER_TO_FILE`, `LOAD_FLAG_FROM_CAPTURE_FILE`, `CAPTURE_AND_SAVE_BUFFER_TO_PNG`, `OBJECT.CREATE_FROM_CAPTURE_FILE`): saves captures into `savedata/` matching Windows SiglusEngine, encodes JPEG/BMP/PNG properly, normalizes Windows `\` paths on Android, parses `(disp, x, y)`, and invalidates the image cache.
