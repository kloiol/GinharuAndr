# Ginharu SiglusEngine Android Builder (V8)

Automated GitHub Actions workflow that builds the full open-source
[xmoezzz/siglus_rs](https://github.com/xmoezzz/siglus_rs) SiglusEngine runtime for
Android (`arm64-v8a`), signs it with a persistent keystore (`app/debug.keystore`),
and publishes the installable APK directly to the **Releases** tab.

## What You Get
- Full SiglusEngine VM (`siglus_scene_vm`): startup screen, title/main menu,
  layered `.g00` backgrounds and character sprites, message windows, choices,
  backlog, save/load, and `.owp`/`.nwa`/`.ovk` music and voice playback.
- `arm64-v8a`-only build to keep APK size compact and CI builds faster.
- Persistent signing key + monotonic `versionCode = 800 + run_number` so newer
  V8 builds install directly over older V8 builds without uninstalling.
- Google Maven Central mirror injected automatically to avoid HTTP 429 CI errors.

## Usage
1. Upload all files from `GinharuVulkanPlayer_V8.zip` to your GitHub repository
   (ensure `.github/workflows/build.yml` and `app/debug.keystore` are updated).
2. Wait for the **Build Full SiglusEngine Android APK (siglus_rs)** workflow to
   finish (~8–12 minutes on a fresh Rust build).
3. Download the signed APK from your repository's **Releases** tab and install it.
4. Point the launcher to your legally owned `Gin'iro, Haruka` game folder
   (which already contains `Gameexe.dat`, `Scene.pck`, `key.toml`, `g00/`, `bgm/`, `koe/`).
