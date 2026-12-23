#!/usr/bin/env python3
"""Applies Android compatibility, diagnostic, orientation, background-pause, separable Gaussian blurred-backdrop, and mobile Reader Overlay patches to cloned xmoezzz/siglus_rs."""

import os
import re
from pathlib import Path


def _detect_preinstalled_cmake_3x() -> str | None:
    sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
    if not sdk_root:
        return None
    cmake_dir = Path(sdk_root) / "cmake"
    if not cmake_dir.is_dir():
        return None
    candidates: list[tuple[tuple[int, ...], str]] = []
    for child in cmake_dir.iterdir():
        if not child.is_dir() or not (child / "bin" / "cmake").exists() and not (child / "bin" / "cmake.exe").exists():
            continue
        parts = child.name.split(".")
        if not all(p.isdigit() for p in parts):
            continue
        ver_tuple = tuple(int(p) for p in parts)
        # Stay on CMake 3.x (>= 3.22.1) for full Android Gradle Plugin compatibility
        if (3, 22, 1) <= ver_tuple < (4, 0, 0):
            candidates.append((ver_tuple, child.name))
    if not candidates:
        return None
    candidates.sort()
    return candidates[-1][1]


def patch_gradle():
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER", "1"))
    ver_code = 2100 + run_num
    ver_name = f"21.0.{run_num}"
    ndk_ver = os.environ.get("SIGLUS_NDK_VERSION", "26.3.11579264").strip() or "26.3.11579264"

    settings = Path("siglus_rs/platform/android/settings.gradle.kts")
    if settings.exists():
        txt = settings.read_text(encoding="utf-8")
        mirror = 'maven { url = uri("https://maven-central.storage-download.googleapis.com/maven2") }'
        if mirror not in txt:
            txt = txt.replace("mavenCentral()", mirror + "\n        mavenCentral()")
            settings.write_text(txt, encoding="utf-8", newline="\n")
            print("[patch] Injected Google Maven Central mirror into settings.gradle.kts")

    app_gradle = Path("siglus_rs/platform/android/app/build.gradle.kts")
    if app_gradle.exists():
        txt = app_gradle.read_text(encoding="utf-8")
        txt = re.sub(r"versionCode\s*=\s*\d+", f"versionCode = {ver_code}", txt, count=1)
        txt = re.sub(r'versionName\s*=\s*"[^"]*"', f'versionName = "{ver_name}"', txt, count=1)
        # Align Gradle's JNI CMake NDK with cargo-ndk's NDK so CI doesn't download a second 1.6 GB NDK.
        txt, ndk_subs = re.subn(r'ndkVersion\s*=\s*"[^"]*"', f'ndkVersion = "{ndk_ver}"', txt, count=1)
        cmake_ver = _detect_preinstalled_cmake_3x()
        cmake_anchor = 'path = file("src/main/cpp/CMakeLists.txt")'
        if cmake_ver and cmake_anchor in txt and 'version = "' not in txt.split(cmake_anchor, 1)[1][:120]:
            txt = txt.replace(
                cmake_anchor,
                f'{cmake_anchor}\n            version = "{cmake_ver}"',
                1,
            )
            print(f"[patch] Configured preinstalled CMake {cmake_ver} in app/build.gradle.kts")
        if "checkReleaseBuilds" not in txt and "compileOptions {" in txt:
            txt = txt.replace(
                "    compileOptions {",
                "    lint {\n        checkReleaseBuilds = false\n        abortOnError = false\n    }\n\n    compileOptions {",
                1,
            )
            print("[patch] Disabled lintVitalRelease checks in app/build.gradle.kts")
        app_gradle.write_text(txt, encoding="utf-8", newline="\n")
        print(
            f"[patch] Patched app/build.gradle.kts -> versionCode={ver_code}, "
            f"versionName={ver_name}, ndkVersion={ndk_ver} (updated={ndk_subs})"
        )

    strings_xml = Path("siglus_rs/platform/android/res/values/strings.xml")
    if strings_xml.exists():
        stxt = strings_xml.read_text(encoding="utf-8")
        clean_ver = ver_name.lstrip("vV")
        new_stxt, s_subs = re.subn(
            r'(<string\s+name="engines_line">)(.*?)(</string>)',
            rf'\1SiglusEngine · RealLive · AVG32 · UK2 · v{clean_ver}\3',
            stxt,
            count=1,
        )
        if s_subs:
            strings_xml.write_text(new_stxt, encoding="utf-8", newline="\n")
            print(f"[patch] Updated engines_line in strings.xml -> SiglusEngine · RealLive · AVG32 · UK2 · v{clean_ver}")

    gradle_props = Path("siglus_rs/platform/android/gradle.properties")
    if gradle_props.exists():
        ptxt = gradle_props.read_text(encoding="utf-8")
        extra_props = []
        if "org.gradle.daemon=" not in ptxt:
            extra_props.append("org.gradle.daemon=false")
        if "org.gradle.parallel=" not in ptxt:
            extra_props.append("org.gradle.parallel=true")
        if "org.gradle.caching=" not in ptxt:
            extra_props.append("org.gradle.caching=true")
        if extra_props:
            ptxt = ptxt.rstrip() + "\n" + "\n".join(extra_props) + "\n"
            gradle_props.write_text(ptxt, encoding="utf-8", newline="\n")
            print(f"[patch] Enabled CI Gradle flags in gradle.properties: {', '.join(extra_props)}")


def patch_android_build_speed():
    """Parallelize workspace Rust CGUs + ThinLTO while preserving cached CGU=1 third-party deps, skip unused targets, and avoid duplicate .so packaging."""
    root_cargo = Path("siglus_rs/Cargo.toml")
    if root_cargo.exists():
        rtxt = root_cargo.read_text(encoding="utf-8")
        old_prof = "codegen-units = 1\nopt-level = 3"
        new_prof = (
            "codegen-units = 16\n"
            "opt-level = 3\n\n"
            '# Keep third-party crates at CGU=1 to preserve existing Swatinem/rust-cache artifacts\n'
            '[profile.release.package."*"]\n'
            "codegen-units = 1"
        )
        if '[profile.release.package."*"]' not in rtxt and old_prof in rtxt:
            rtxt = rtxt.replace(old_prof, new_prof, 1)
            root_cargo.write_text(rtxt, encoding="utf-8", newline="\n")
            print('[patch] Parallelized workspace release codegen-units=16 (with third-party [profile.release.package."*"] codegen-units=1)')

    for rel_manifest in [
        "siglus_rs/crates/siglus_scene_vm/Cargo.toml",
        "siglus_rs/crates/na_wmv_player/Cargo.toml",
    ]:
        p = Path(rel_manifest)
        if p.exists():
            txt = p.read_text(encoding="utf-8")
            new_txt, n = re.subn(
                r'crate-type\s*=\s*\[\s*"rlib"\s*,\s*"cdylib"\s*,\s*"staticlib"\s*\]',
                'crate-type = ["rlib"]',
                txt,
                count=1,
            )
            if n:
                p.write_text(new_txt, encoding="utf-8", newline="\n")
                print(f'[patch] Trimmed unused cdylib/staticlib targets in {rel_manifest} -> crate-type = ["rlib"]')

    launcher_toml = Path("siglus_rs/crates/game_launcher/Cargo.toml")
    if launcher_toml.exists():
        txt = launcher_toml.read_text(encoding="utf-8")
        new_txt, n = re.subn(
            r'crate-type\s*=\s*\[\s*"rlib"\s*,\s*"cdylib"\s*,\s*"staticlib"\s*\]',
            'crate-type = ["cdylib"]',
            txt,
            count=1,
        )
        if n:
            launcher_toml.write_text(new_txt, encoding="utf-8", newline="\n")
            print('[patch] Trimmed unused rlib/staticlib targets in crates/game_launcher/Cargo.toml -> crate-type = ["cdylib"]')

    pkg_sh = Path("siglus_rs/platform/scripts/package_android_apk.sh")
    if pkg_sh.exists():
        stxt = pkg_sh.read_text(encoding="utf-8")
        changed = False

        # 1. Build only the library target (--lib), skipping the desktop-only game_launcher_run binary ThinLTO pass.
        old_build = 'build ${CARGO_PROFILE_ARGS[@]+"${CARGO_PROFILE_ARGS[@]}"} -p "${LAUNCHER_CARGO_PKG}"'
        new_build = 'build ${CARGO_PROFILE_ARGS[@]+"${CARGO_PROFILE_ARGS[@]}"} --lib -p "${LAUNCHER_CARGO_PKG}"'
        if old_build in stxt:
            stxt = stxt.replace(old_build, new_build, 1)
            changed = True

        # 2. Rename (mv) libgame_launcher.so -> libsiglus.so instead of copying (cp),
        #    so the APK doesn't bundle two identical ~20 MB Rust .so files.
        old_cp = (
            '  if [[ -f "${src}" ]]; then\n'
            '    cp -f "${src}" "${dst}"\n'
            '  fi'
        )
        new_mv = (
            '  if [[ -f "${src}" && "${src}" != "${dst}" ]]; then\n'
            '    mv -f "${src}" "${dst}"\n'
            '  fi'
        )
        if old_cp in stxt:
            stxt = stxt.replace(old_cp, new_mv, 1)
            changed = True

        if changed:
            pkg_sh.write_text(stxt, encoding="utf-8", newline="\n")
            print("[patch] Optimized package_android_apk.sh (--lib only + mv instead of duplicate .so cp)")


def patch_wgpu_android_limits():
    rmod = Path("siglus_rs/crates/siglus_scene_vm/src/render/mod.rs")
    if not rmod.exists():
        print("[patch] WARNING: render/mod.rs not found")
        return
    txt = rmod.read_text(encoding="utf-8")
    old = (
        '                #[cfg(not(all(target_arch = "wasm32", target_os = "unknown")))]\n'
        "                required_limits: wgpu::Limits::default(),"
    )
    new = (
        '                #[cfg(target_os = "android")]\n'
        "                required_limits: wgpu::Limits::downlevel_defaults().using_resolution(adapter.limits()),\n"
        '                #[cfg(not(any(target_os = "android", all(target_arch = "wasm32", target_os = "unknown"))))]\n'
        "                required_limits: wgpu::Limits::default(),"
    )
    if old in txt:
        txt = txt.replace(old, new, 1)
        rmod.write_text(txt, encoding="utf-8")
        print("[patch] Applied mobile-safe wgpu::Limits on Android in render/mod.rs")
    else:
        print("[patch] NOTE: default wgpu::Limits pattern not found in render/mod.rs")


def patch_android_last_error():
    ahost = Path("siglus_rs/crates/siglus_scene_vm/src/android_host.rs")
    if ahost.exists():
        txt = ahost.read_text(encoding="utf-8")
        old_err = (
            "        Err(e) => {\n"
            '            log::error!("siglus_android_create: {e:?}");\n'
            "            std::ptr::null_mut()\n"
            "        }"
        )
        new_err = (
            "        Err(e) => {\n"
            '            let msg = format!("{e:#}");\n'
            '            log::error!("siglus_android_create: {e:?}");\n'
            "            if let Ok(mut guard) = LAST_CREATE_ERROR.lock() {\n"
            '                *guard = std::ffi::CString::new(msg.replace(\'\\0\', " ")).ok();\n'
            "            }\n"
            "            std::ptr::null_mut()\n"
            "        }"
        )
        if old_err in txt and "LAST_CREATE_ERROR" not in txt:
            helper = """
static LAST_CREATE_ERROR: std::sync::Mutex<Option<std::ffi::CString>> = std::sync::Mutex::new(None);

#[unsafe(no_mangle)]
pub extern "C" fn siglus_android_last_error() -> *const c_char {
    if let Ok(guard) = LAST_CREATE_ERROR.lock() {
        if let Some(ref cstr) = *guard {
            return cstr.as_ptr();
        }
    }
    std::ptr::null()
}
"""
            txt = txt.replace(old_err, new_err, 1) + "\n" + helper
            ahost.write_text(txt, encoding="utf-8")
            print("[patch] Added siglus_android_last_error() to android_host.rs")

    jni = Path("siglus_rs/platform/android/app/src/main/cpp/siglus_jni.cpp")
    if jni.exists():
        txt = jni.read_text(encoding="utf-8")
        if "NativeSiglus_getLastError" not in txt:
            extra_jni = r"""
extern "C" JNIEXPORT jstring JNICALL
Java_com_chino_siglus_NativeSiglus_getLastError(JNIEnv* env, jclass) {
    load_api_or_log();
    if (!g_api.create) {
        return env->NewStringUTF("libsiglus.so loaded without siglus_android_create symbol");
    }
    using last_err_fn_t = const char* (*)();
    auto fn = reinterpret_cast<last_err_fn_t>(load_symbol("siglus_android_last_error"));
    if (fn) {
        const char* msg = fn();
        if (msg && msg[0] != '\0') {
            return env->NewStringUTF(msg);
        }
    }
    return env->NewStringUTF("Unknown engine creation error (check logcat)");
}
"""
            txt = txt + "\n" + extra_jni
            jni.write_text(txt, encoding="utf-8")
            print("[patch] Added NativeSiglus.getLastError() to siglus_jni.cpp")

    ns = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/NativeSiglus.java")
    if ns.exists():
        txt = ns.read_text(encoding="utf-8")
        if "getLastError()" not in txt:
            txt = txt.replace(
                "public static native void destroy(long handle);",
                "public static native void destroy(long handle);\n    public static native String getLastError();",
                1,
            )
            ns.write_text(txt, encoding="utf-8")
            print("[patch] Declared NativeSiglus.getLastError() in NativeSiglus.java")

    act = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/SiglusGameActivity.java")
    if act.exists():
        txt = act.read_text(encoding="utf-8")
        old_toast = (
            "        if (hnd == 0) {\n"
            '            Toast.makeText(this, "Failed to create engine", Toast.LENGTH_LONG).show();\n'
            "            finish();\n"
            "            return;\n"
            "        }"
        )
        new_dialog = (
            "        if (hnd == 0) {\n"
            '            String detail = "Unknown error";\n'
            "            try {\n"
            "                String err = NativeSiglus.getLastError();\n"
            "                if (err != null && !err.isEmpty()) detail = err;\n"
            "            } catch (Throwable ignored) {}\n"
            "            new android.app.AlertDialog.Builder(this)\n"
            '                .setTitle("Engine Startup Error")\n'
            "                .setMessage(detail)\n"
            "                .setCancelable(false)\n"
            '                .setPositiveButton("OK", (dlg, which) -> finish())\n'
            "                .show();\n"
            "            return;\n"
            "        }"
        )
        if old_toast in txt:
            txt = txt.replace(old_toast, new_dialog, 1)
            act.write_text(txt, encoding="utf-8")
            print("[patch] Upgraded SiglusGameActivity.java to show exact AlertDialog error")


def patch_orientation_blur_and_reader_menu():
    manifest = Path("siglus_rs/platform/android/app/src/main/AndroidManifest.xml")
    if manifest.exists():
        txt = manifest.read_text(encoding="utf-8")
        if 'android:screenOrientation="sensorLandscape"' in txt:
            txt = txt.replace(
                'android:screenOrientation="sensorLandscape"',
                'android:screenOrientation="unspecified"',
            )
            manifest.write_text(txt, encoding="utf-8")
            print("[patch] Updated AndroidManifest.xml to allow dynamic game orientation")

    launcher = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/LauncherActivity.java")
    if launcher.exists():
        txt = launcher.read_text(encoding="utf-8")
        if "siglus_orientation_prefs" not in txt:
            old_tree_decl = (
                "    private final ActivityResultLauncher<Uri> openTreeLauncher =\n"
                "            registerForActivityResult(new ActivityResultContracts.OpenDocumentTree(), this::onImportTreeSelected);"
            )
            new_tree_decl = (
                "    private final ActivityResultLauncher<Uri> openTreeLauncher =\n"
                "            registerForActivityResult(new ActivityResultContracts.OpenDocumentTree(), this::onImportTreeSelected);\n"
                "    private String pendingFontGameId = null;\n"
                "    private final ActivityResultLauncher<String[]> openFontLauncher =\n"
                "            registerForActivityResult(new ActivityResultContracts.OpenDocument(), this::onFontFileSelected);"
            )
            assert old_tree_decl in txt, "openTreeLauncher anchor not found in LauncherActivity.java"
            txt = txt.replace(old_tree_decl, new_tree_decl, 1)

            old_siglus_launch = (
                "                LaunchConfig.write(this, e.rootPath);\n"
                "                startActivity(new Intent(this, SiglusGameActivity.class));"
            )
            new_siglus_launch = (
                "                LaunchConfig.write(this, e.rootPath);\n"
                "                Intent siglusIntent = new Intent(this, SiglusGameActivity.class);\n"
                '                siglusIntent.putExtra("screen_orientation", getOrientation(e.id));\n'
                '                siglusIntent.putExtra("backdrop_blur_strength", getBlurStrength(e.id));\n'
                '                siglusIntent.putExtra("reader_overlay_enabled", isReaderEnabled(e.id));\n'
                '                siglusIntent.putExtra("reader_overlay_color", getReaderColor(e.id));\n'
                '                siglusIntent.putExtra("reader_overlay_font", getReaderFont(e.id));\n'
                "                startActivity(siglusIntent);"
            )
            assert old_siglus_launch in txt, "Expected SiglusGameActivity launch snippet not found"
            txt = txt.replace(old_siglus_launch, new_siglus_launch, 1)

            old_fb_launch = '                it.putExtra(FramebufferGameActivity.EXTRA_TITLE, e.title);\n                startActivity(it);'
            new_fb_launch = (
                '                it.putExtra(FramebufferGameActivity.EXTRA_TITLE, e.title);\n'
                '                it.putExtra("screen_orientation", getOrientation(e.id));\n'
                "                startActivity(it);"
            )
            if old_fb_launch in txt:
                txt = txt.replace(old_fb_launch, new_fb_launch, 1)

            old_menu = (
                '        List<String> actions = new ArrayList<>();\n'
                '        actions.add("Play");\n'
                '        if (!e.nlsOptions.isEmpty()) {\n'
                '            actions.add("Text Encoding (" + e.nlsLabel() + ")");\n'
                '        }\n'
                '        actions.add("Remove from Library");\n'
                '\n'
                '        new AlertDialog.Builder(this)\n'
                '                .setTitle(e.title)\n'
                '                .setItems(actions.toArray(new String[0]), (d, which) -> {\n'
                '                    String action = actions.get(which);\n'
                '                    if (action.equals("Play")) {\n'
                '                        onGameClicked(e);\n'
                '                    } else if (action.startsWith("Text Encoding")) {\n'
                '                        chooseNls(e);\n'
                '                    } else {\n'
                '                        confirmRemove(e);\n'
                '                    }\n'
                '                })'
            )
            new_menu = (
                '        List<String> actions = new ArrayList<>();\n'
                '        actions.add("Play");\n'
                '        actions.add("Orientation (" + orientationLabel(e.id) + ")");\n'
                '        actions.add("Backdrop Blur (" + blurLabel(e.id) + ")");\n'
                '        actions.add("Reader Overlay (" + readerLabel(e.id) + ")");\n'
                '        actions.add("Reader Font (" + readerFontLabel(e.id) + ")");\n'
                '        if (!e.nlsOptions.isEmpty()) {\n'
                '            actions.add("Text Encoding (" + e.nlsLabel() + ")");\n'
                '        }\n'
                '        actions.add("Remove from Library");\n'
                '\n'
                '        new AlertDialog.Builder(this)\n'
                '                .setTitle(e.title)\n'
                '                .setItems(actions.toArray(new String[0]), (d, which) -> {\n'
                '                    String action = actions.get(which);\n'
                '                    if (action.equals("Play")) {\n'
                '                        onGameClicked(e);\n'
                '                    } else if (action.startsWith("Orientation")) {\n'
                '                        chooseOrientation(e);\n'
                '                    } else if (action.startsWith("Backdrop Blur")) {\n'
                '                        chooseBackdropBlur(e);\n'
                '                    } else if (action.startsWith("Reader Overlay")) {\n'
                '                        chooseReaderOverlay(e);\n'
                '                    } else if (action.startsWith("Reader Font")) {\n'
                '                        chooseReaderFont(e);\n'
                '                    } else if (action.startsWith("Text Encoding")) {\n'
                '                        chooseNls(e);\n'
                '                    } else {\n'
                '                        confirmRemove(e);\n'
                '                    }\n'
                '                })'
            )
            assert old_menu in txt, "Expected long-press menu snippet not found"
            txt = txt.replace(old_menu, new_menu, 1)

            helpers = """
    private String getOrientation(String gameId) {
        if (gameId == null) return "landscape";
        return getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .getString("orient_" + gameId, "landscape");
    }

    private void setOrientation(String gameId, String mode) {
        if (gameId == null) return;
        getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .edit()
                .putString("orient_" + gameId, mode)
                .apply();
    }

    private String orientationLabel(String gameId) {
        String mode = getOrientation(gameId);
        if ("portrait".equals(mode)) return "Portrait";
        if ("auto".equals(mode)) return "Auto";
        return "Landscape";
    }

    private void chooseOrientation(GameEntry e) {
        final String[] modes = new String[] { "landscape", "portrait", "auto" };
        final String[] labels = new String[] { "Landscape", "Portrait (Vertical)", "Auto (Follow Device)" };
        String current = getOrientation(e.id);
        int checked = 0;
        for (int i = 0; i < modes.length; i++) {
            if (modes[i].equals(current)) {
                checked = i;
                break;
            }
        }
        new AlertDialog.Builder(this)
                .setTitle("Screen Orientation")
                .setSingleChoiceItems(labels, checked, (dlg, which) -> {
                    dlg.dismiss();
                    setOrientation(e.id, modes[which]);
                    Toast.makeText(this, "Orientation: " + labels[which], Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private int getBlurStrength(String gameId) {
        if (gameId == null) return 50;
        int val = getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .getInt("blur_" + gameId, 50);
        if (val < 0) return 0;
        if (val > 100) return 100;
        return val;
    }

    private void setBlurStrength(String gameId, int pct) {
        if (gameId == null) return;
        int clamped = Math.max(0, Math.min(100, pct));
        getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .edit()
                .putInt("blur_" + gameId, clamped)
                .apply();
    }

    private String blurLabel(String gameId) {
        int pct = getBlurStrength(gameId);
        return pct <= 0 ? "Off" : (pct + "%");
    }

    private String describeBlurPct(int pct) {
        if (pct <= 0) return "Off (Solid Black Bars)";
        if (pct <= 30) return pct + "% (Light Gaussian)";
        if (pct <= 70) return pct + "% (Medium Gaussian)";
        return pct + "% (Strong Gaussian)";
    }

    private void chooseBackdropBlur(GameEntry e) {
        int current = getBlurStrength(e.id);
        android.widget.LinearLayout box = new android.widget.LinearLayout(this);
        box.setOrientation(android.widget.LinearLayout.VERTICAL);
        int pad = (int) (24 * getResources().getDisplayMetrics().density);
        box.setPadding(pad, pad, pad, pad / 2);

        android.widget.TextView label = new android.widget.TextView(this);
        label.setText(describeBlurPct(current));
        label.setTextSize(16f);
        label.setPadding(0, 0, 0, pad / 2);
        box.addView(label);

        android.widget.SeekBar slider = new android.widget.SeekBar(this);
        slider.setMax(100);
        slider.setProgress(current);
        slider.setOnSeekBarChangeListener(new android.widget.SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(android.widget.SeekBar sb, int progress, boolean fromUser) {
                label.setText(describeBlurPct(progress));
            }
            @Override
            public void onStartTrackingTouch(android.widget.SeekBar sb) {}
            @Override
            public void onStopTrackingTouch(android.widget.SeekBar sb) {}
        });
        box.addView(slider);

        new AlertDialog.Builder(this)
                .setTitle("Backdrop Blur Strength")
                .setView(box)
                .setPositiveButton("Save", (dlg, which) -> {
                    int chosen = slider.getProgress();
                    setBlurStrength(e.id, chosen);
                    Toast.makeText(this, "Backdrop Blur: " + describeBlurPct(chosen), Toast.LENGTH_SHORT).show();
                })
                .setNeutralButton("Default (50%)", (dlg, which) -> {
                    setBlurStrength(e.id, 50);
                    Toast.makeText(this, "Backdrop Blur: 50% (Medium Gaussian)", Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private static final String[] READER_COLOR_NAMES = new String[] {
        "Obsidian Black", "Midnight Navy", "Deep Charcoal", "Warm Sepia",
        "Dark Plum", "Forest Slate", "Crimson Dusk", "Frosted Light"
    };
    private static final int[] READER_COLOR_RGB = new int[] {
        0x000000, 0x0A1628, 0x1C1C22, 0x2B1E14,
        0x241028, 0x0E221A, 0x2B0F16, 0xDCE0EA
    };

    private boolean isReaderEnabled(String gameId) {
        if (gameId == null) return true;
        return getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .getBoolean("reader_on_" + gameId, true);
    }

    private int getReaderColor(String gameId) {
        if (gameId == null) return 0x000000;
        return getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .getInt("reader_color_" + gameId, 0x000000);
    }

    private void setReaderPrefs(String gameId, boolean enabled, int rgb) {
        if (gameId == null) return;
        getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .edit()
                .putBoolean("reader_on_" + gameId, enabled)
                .putInt("reader_color_" + gameId, rgb & 0xFFFFFF)
                .apply();
    }

    private String readerColorName(int rgb) {
        int c = rgb & 0xFFFFFF;
        for (int i = 0; i < READER_COLOR_RGB.length; i++) {
            if (READER_COLOR_RGB[i] == c) return READER_COLOR_NAMES[i];
        }
        return String.format("#%06X", c);
    }

    private String readerLabel(String gameId) {
        if (!isReaderEnabled(gameId)) return "Off";
        return "On · " + readerColorName(getReaderColor(gameId));
    }

    private void chooseReaderOverlay(GameEntry e) {
        final boolean[] enabled = new boolean[] { isReaderEnabled(e.id) };
        final int[] chosenRgb = new int[] { getReaderColor(e.id) & 0xFFFFFF };
        float dp = getResources().getDisplayMetrics().density;
        int pad = (int) (20 * dp);

        android.widget.LinearLayout root = new android.widget.LinearLayout(this);
        root.setOrientation(android.widget.LinearLayout.VERTICAL);
        root.setPadding(pad, (int) (12 * dp), pad, (int) (8 * dp));

        android.widget.Switch toggle = new android.widget.Switch(this);
        toggle.setText("Enable Translucent Reader Overlay");
        toggle.setChecked(enabled[0]);
        toggle.setPadding(0, 0, 0, (int) (12 * dp));
        toggle.setOnCheckedChangeListener((btn, isChecked) -> enabled[0] = isChecked);
        root.addView(toggle);

        android.widget.TextView hint = new android.widget.TextView(this);
        hint.setText("Overlay Tint Color (50% translucent):");
        hint.setPadding(0, 0, 0, (int) (8 * dp));
        root.addView(hint);

        android.widget.RadioGroup group = new android.widget.RadioGroup(this);
        for (int i = 0; i < READER_COLOR_NAMES.length; i++) {
            final int rgb = READER_COLOR_RGB[i];
            android.widget.RadioButton rb = new android.widget.RadioButton(this);
            rb.setId(android.view.View.generateViewId());
            rb.setText("  " + READER_COLOR_NAMES[i]);
            android.graphics.drawable.GradientDrawable swatch = new android.graphics.drawable.GradientDrawable();
            swatch.setShape(android.graphics.drawable.GradientDrawable.OVAL);
            swatch.setColor(0xFF000000 | rgb);
            swatch.setStroke((int) (1.5f * dp), 0xFF888888);
            int sz = (int) (20 * dp);
            swatch.setBounds(0, 0, sz, sz);
            rb.setCompoundDrawables(swatch, null, null, null);
            rb.setPadding((int) (4 * dp), (int) (6 * dp), (int) (4 * dp), (int) (6 * dp));
            group.addView(rb);
            if (rgb == chosenRgb[0]) {
                group.check(rb.getId());
            }
            rb.setOnClickListener(v -> chosenRgb[0] = rgb);
        }

        android.widget.ScrollView scroller = new android.widget.ScrollView(this);
        scroller.addView(group);
        root.addView(scroller);

        new AlertDialog.Builder(this)
                .setTitle("Reader Overlay Settings")
                .setView(root)
                .setPositiveButton("Save", (dlg, which) -> {
                    setReaderPrefs(e.id, enabled[0], chosenRgb[0]);
                    Toast.makeText(this, "Reader Overlay: " + readerLabel(e.id), Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private java.io.File getReaderFontsDir() {
        java.io.File dir = new java.io.File(getFilesDir(), "reader_fonts");
        if (!dir.exists()) {
            dir.mkdirs();
        }
        return dir;
    }

    private String getReaderFont(String gameId) {
        if (gameId == null) return "";
        return getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .getString("reader_font_" + gameId, "");
    }

    private void setReaderFont(String gameId, String fontSpec) {
        if (gameId == null) return;
        getSharedPreferences("siglus_orientation_prefs", MODE_PRIVATE)
                .edit()
                .putString("reader_font_" + gameId, fontSpec == null ? "" : fontSpec)
                .apply();
    }

    private String readerFontLabel(String gameId) {
        String spec = getReaderFont(gameId);
        if (spec == null || spec.isEmpty()) return "Default Sans";
        if ("serif".equals(spec)) return "Serif";
        if ("monospace".equals(spec)) return "Monospace";
        if (spec.startsWith("file:")) {
            java.io.File f = new java.io.File(spec.substring(5));
            if (f.exists()) return f.getName();
        }
        return "Default Sans";
    }

    private void chooseReaderFont(GameEntry e) {
        final List<String> labels = new ArrayList<>();
        final List<String> specs = new ArrayList<>();
        labels.add("Default Sans");
        specs.add("");
        labels.add("Serif");
        specs.add("serif");
        labels.add("Monospace");
        specs.add("monospace");

        java.io.File[] files = getReaderFontsDir().listFiles();
        if (files != null) {
            java.util.Arrays.sort(files, (a, b) -> a.getName().compareToIgnoreCase(b.getName()));
            for (java.io.File f : files) {
                if (f.isFile()) {
                    labels.add(f.getName());
                    specs.add("file:" + f.getAbsolutePath());
                }
            }
        }

        String current = getReaderFont(e.id);
        int checked = 0;
        for (int i = 0; i < specs.size(); i++) {
            if (specs.get(i).equals(current)) {
                checked = i;
                break;
            }
        }

        new AlertDialog.Builder(this)
                .setTitle("Reader Overlay Font")
                .setSingleChoiceItems(labels.toArray(new String[0]), checked, (dlg, which) -> {
                    dlg.dismiss();
                    setReaderFont(e.id, specs.get(which));
                    Toast.makeText(this, "Font: " + labels.get(which), Toast.LENGTH_SHORT).show();
                })
                .setNeutralButton("Import .ttf...", (dlg, which) -> {
                    pendingFontGameId = e.id;
                    openFontLauncher.launch(new String[] { "*/*" });
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void onFontFileSelected(@Nullable Uri uri) {
        String gameId = pendingFontGameId;
        pendingFontGameId = null;
        if (uri == null) return;
        String displayName = "imported_font.ttf";
        try (android.database.Cursor c = getContentResolver().query(
                uri, new String[] { android.provider.OpenableColumns.DISPLAY_NAME }, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                String n = c.getString(0);
                if (n != null && !n.trim().isEmpty()) {
                    displayName = n.trim();
                }
            }
        } catch (Throwable ignored) {}

        String safeName = displayName.replaceAll("[^A-Za-z0-9._-]", "_");
        if (!safeName.toLowerCase(java.util.Locale.ROOT).endsWith(".ttf")
                && !safeName.toLowerCase(java.util.Locale.ROOT).endsWith(".otf")) {
            Toast.makeText(this, "Please select a .ttf or .otf font file", Toast.LENGTH_LONG).show();
            return;
        }

        java.io.File dest = new java.io.File(getReaderFontsDir(), safeName);
        try (java.io.InputStream in = getContentResolver().openInputStream(uri);
             java.io.FileOutputStream out = new java.io.FileOutputStream(dest)) {
            if (in == null) {
                Toast.makeText(this, "Could not open selected font file", Toast.LENGTH_LONG).show();
                return;
            }
            byte[] buf = new byte[16384];
            int len;
            while ((len = in.read(buf)) > 0) {
                out.write(buf, 0, len);
            }
        } catch (Throwable t) {
            Toast.makeText(this, "Font import failed: " + t.getMessage(), Toast.LENGTH_LONG).show();
            return;
        }

        try {
            android.graphics.Typeface tf = android.graphics.Typeface.createFromFile(dest);
            if (tf == null) throw new RuntimeException("Unsupported font");
        } catch (Throwable t) {
            dest.delete();
            Toast.makeText(this, "Invalid or corrupted font file", Toast.LENGTH_LONG).show();
            return;
        }

        if (gameId != null) {
            setReaderFont(gameId, "file:" + dest.getAbsolutePath());
        }
        Toast.makeText(this, "Imported & selected: " + safeName, Toast.LENGTH_SHORT).show();
    }
"""
            idx = txt.rfind("}")
            assert idx != -1
            txt = txt[:idx] + helpers + "}\n"
            launcher.write_text(txt, encoding="utf-8")
            print("[patch] Added Orientation, Backdrop Blur & Reader Overlay controls to LauncherActivity.java")

    orient_snippet = (
        "        super.onCreate(savedInstanceState);\n"
        '        String reqOrient = getIntent() != null ? getIntent().getStringExtra("screen_orientation") : null;\n'
        '        if ("portrait".equals(reqOrient)) {\n'
        "            setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT);\n"
        '        } else if ("auto".equals(reqOrient)) {\n'
        "            setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_FULL_USER);\n"
        "        } else {\n"
        "            setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);\n"
        "        }"
    )
    for rel in [
        "siglus_rs/platform/android/app/src/main/java/com/chino/siglus/SiglusGameActivity.java",
        "siglus_rs/platform/android/app/src/main/java/com/chino/siglus/FramebufferGameActivity.java",
    ]:
        p = Path(rel)
        if p.exists():
            txt = p.read_text(encoding="utf-8")
            if "screen_orientation" not in txt:
                assert "        super.onCreate(savedInstanceState);" in txt, f"onCreate not found in {rel}"
                txt = txt.replace("        super.onCreate(savedInstanceState);", orient_snippet, 1)
                p.write_text(txt, encoding="utf-8")
                print(f"[patch] Applied dynamic orientation handling in {p.name}")


def patch_background_pause():
    # 1. AudioHub::set_host_muted in kira_hub.rs
    khub = Path("siglus_rs/crates/siglus_scene_vm/src/audio/kira_hub.rs")
    if khub.exists():
        txt = khub.read_text(encoding="utf-8")
        if "fn set_host_muted" not in txt:
            idx = txt.rfind("}")
            assert idx != -1
            addition = """
    pub fn set_host_muted(&mut self, muted: bool) {
        if let Some(manager) = self.manager.as_mut() {
            let amp = if muted { 0.0 } else { 1.0 };
            manager
                .main_track()
                .set_volume(Volume::Amplitude(amp), Tween::default());
        }
    }
"""
            txt = txt[:idx] + addition + "}\n"
            khub.write_text(txt, encoding="utf-8")
            print("[patch] Added AudioHub::set_host_muted() to kira_hub.rs")

    # 2. BgmEngine::suspend_host / resume_host in audio/engine.rs
    aeng = Path("siglus_rs/crates/siglus_scene_vm/src/audio/engine.rs")
    if aeng.exists():
        txt = aeng.read_text(encoding="utf-8")
        if "fn suspend_host" not in txt:
            anchor = "    pub fn resume(&mut self) -> Result<()> {"
            assert anchor in txt, "BgmEngine::resume anchor not found"
            addition = """    pub fn suspend_host(&mut self) {
        for slot in &mut self.players {
            if slot.paused_at.is_none() {
                if let Some(h) = &mut slot.handle {
                    h.pause(Tween::default());
                }
            }
        }
    }

    pub fn resume_host(&mut self) {
        for slot in &mut self.players {
            if slot.paused_at.is_none() && !slot.ready_only {
                if let Some(h) = &mut slot.handle {
                    h.resume(Tween::default());
                }
            }
        }
    }

"""
            txt = txt.replace(anchor, addition + anchor, 1)
            aeng.write_text(txt, encoding="utf-8")
            print("[patch] Added BgmEngine::suspend_host/resume_host to audio/engine.rs")

    # 3. SiglusHost methods in host.rs
    host_rs = Path("siglus_rs/crates/siglus_scene_vm/src/host.rs")
    if host_rs.exists():
        txt = host_rs.read_text(encoding="utf-8")
        if "fn set_host_paused" not in txt:
            anchor = "    pub fn save_before_exit(&mut self) {"
            assert anchor in txt, "SiglusHost::save_before_exit anchor not found"
            addition = """    pub fn set_host_paused(&mut self, paused: bool) {
        self.vm.ctx.audio.set_host_muted(paused);
        if paused {
            self.vm.ctx.bgm.suspend_host();
        } else {
            self.vm.ctx.bgm.resume_host();
        }
    }

    pub fn set_backdrop_blur_strength(&mut self, strength: f32) {
        self.renderer.borrow_mut().set_backdrop_blur_strength(strength);
    }

    pub fn set_reader_hide_native_ui(&mut self, hide: bool) {
        crate::runtime::set_hide_native_reader_ui(hide);
    }

    pub fn reader_advance(&mut self) {
        self.key_down(VmKey::Enter);
        self.key_up(VmKey::Enter);
    }

    pub fn reader_select_choice(&mut self, idx: usize) {
        if !self.vm.ctx.reader_pick_selbtn(idx) {
            self.vm.ctx.reader_pick_mwnd_selection(idx);
        }
        self.script_needs_pump = true;
    }

    pub fn reader_state_json(&self) -> String {
        self.vm.ctx.reader_state_json()
    }

"""
            txt = txt.replace(anchor, addition + anchor, 1)
            host_rs.write_text(txt, encoding="utf-8")
            print("[patch] Added pause, blur, and Reader Overlay methods to host.rs")

    # 4. FFI exports in android_host.rs
    ahost = Path("siglus_rs/crates/siglus_scene_vm/src/android_host.rs")
    if ahost.exists():
        txt = ahost.read_text(encoding="utf-8")
        if "siglus_android_set_paused" not in txt:
            addition = """
static LAST_READER_STATE: std::sync::Mutex<Option<std::ffi::CString>> = std::sync::Mutex::new(None);

#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_set_paused(handle: *mut c_void, paused: i32) {
    if handle.is_null() {
        return;
    }
    let host = unsafe { &mut *(handle as *mut SiglusHost) };
    host.set_host_paused(paused != 0);
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_set_backdrop_blur(handle: *mut c_void, strength: f32) {
    if handle.is_null() {
        return;
    }
    let host = unsafe { &mut *(handle as *mut SiglusHost) };
    host.set_backdrop_blur_strength(strength);
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_set_reader_hide_ui(handle: *mut c_void, hide: i32) {
    if handle.is_null() {
        return;
    }
    let host = unsafe { &mut *(handle as *mut SiglusHost) };
    host.set_reader_hide_native_ui(hide != 0);
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_reader_advance(handle: *mut c_void) {
    if handle.is_null() {
        return;
    }
    let host = unsafe { &mut *(handle as *mut SiglusHost) };
    host.reader_advance();
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_reader_select_choice(handle: *mut c_void, idx: i32) {
    if handle.is_null() || idx < 0 {
        return;
    }
    let host = unsafe { &mut *(handle as *mut SiglusHost) };
    host.reader_select_choice(idx as usize);
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_get_reader_state(handle: *mut c_void) -> *const c_char {
    if handle.is_null() {
        return std::ptr::null();
    }
    let host = unsafe { &*(handle as *const SiglusHost) };
    let json = host.reader_state_json();
    if let Ok(mut guard) = LAST_READER_STATE.lock() {
        *guard = std::ffi::CString::new(json.replace('\\0', "")).ok();
        if let Some(ref cstr) = *guard {
            return cstr.as_ptr();
        }
    }
    std::ptr::null()
}
"""
            txt = txt + "\n" + addition
            ahost.write_text(txt, encoding="utf-8")
            print("[patch] Exported pause, blur, and Reader Overlay FFI symbols in android_host.rs")

    # 5. JNI bridges in siglus_jni.cpp & NativeSiglus.java
    jni = Path("siglus_rs/platform/android/app/src/main/cpp/siglus_jni.cpp")
    if jni.exists():
        txt = jni.read_text(encoding="utf-8")
        if "NativeSiglus_setPaused" not in txt:
            extra_jni = r"""
extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_setPaused(JNIEnv*, jclass, jlong handle, jboolean paused) {
    if (handle == 0) return;
    load_api_or_log();
    using fn_t = void (*)(void*, int);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_set_paused"));
    if (fn) {
        fn(reinterpret_cast<void*>(handle), paused ? 1 : 0);
    }
}

extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_setBackdropBlur(JNIEnv*, jclass, jlong handle, jfloat strength) {
    if (handle == 0) return;
    load_api_or_log();
    using fn_t = void (*)(void*, float);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_set_backdrop_blur"));
    if (fn) {
        fn(reinterpret_cast<void*>(handle), strength);
    }
}

extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_setReaderHideUi(JNIEnv*, jclass, jlong handle, jboolean hide) {
    if (handle == 0) return;
    load_api_or_log();
    using fn_t = void (*)(void*, int);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_set_reader_hide_ui"));
    if (fn) {
        fn(reinterpret_cast<void*>(handle), hide ? 1 : 0);
    }
}

extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_readerAdvance(JNIEnv*, jclass, jlong handle) {
    if (handle == 0) return;
    load_api_or_log();
    using fn_t = void (*)(void*);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_reader_advance"));
    if (fn) {
        fn(reinterpret_cast<void*>(handle));
    }
}

extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_readerSelectChoice(JNIEnv*, jclass, jlong handle, jint index) {
    if (handle == 0) return;
    load_api_or_log();
    using fn_t = void (*)(void*, int);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_reader_select_choice"));
    if (fn) {
        fn(reinterpret_cast<void*>(handle), static_cast<int>(index));
    }
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chino_siglus_NativeSiglus_getReaderState(JNIEnv* env, jclass, jlong handle) {
    if (handle == 0) return nullptr;
    load_api_or_log();
    using fn_t = const char* (*)(void*);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_get_reader_state"));
    if (fn) {
        const char* s = fn(reinterpret_cast<void*>(handle));
        if (s) {
            return env->NewStringUTF(s);
        }
    }
    return nullptr;
}
"""
            txt = txt + "\n" + extra_jni
            jni.write_text(txt, encoding="utf-8")
            print("[patch] Added JNI bridges for pause, blur & Reader Overlay to siglus_jni.cpp")

    ns = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/NativeSiglus.java")
    if ns.exists():
        txt = ns.read_text(encoding="utf-8")
        if "setPaused(" not in txt:
            txt = txt.replace(
                "public static native void destroy(long handle);",
                (
                    "public static native void destroy(long handle);\n"
                    "    public static native void setPaused(long handle, boolean paused);\n"
                    "    public static native void setBackdropBlur(long handle, float strength);\n"
                    "    public static native void setReaderHideUi(long handle, boolean hide);\n"
                    "    public static native void readerAdvance(long handle);\n"
                    "    public static native void readerSelectChoice(long handle, int index);\n"
                    "    public static native String getReaderState(long handle);"
                ),
                1,
            )
            ns.write_text(txt, encoding="utf-8")
            print("[patch] Declared NativeSiglus pause, blur & Reader Overlay methods")

    # 6. Pause/resume, initial blur, and full Reader Overlay UI in SiglusGameActivity.java
    act = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/SiglusGameActivity.java")
    if act.exists():
        txt = act.read_text(encoding="utf-8")
        if "NativeSiglus.setPaused" not in txt:
            old_lifecycle = (
                "    @Override\n"
                "    protected void onResume() {\n"
                "        super.onResume();\n"
                "        applyImmersive();\n"
                "        maybeStartFrameLoop();\n"
                "    }\n"
                "\n"
                "    @Override\n"
                "    protected void onPause() {\n"
                "        stopFrameLoop();\n"
                "        super.onPause();\n"
                "    }"
            )
            new_lifecycle = (
                "    @Override\n"
                "    protected void onResume() {\n"
                "        super.onResume();\n"
                "        applyImmersive();\n"
                "        if (handle != 0) {\n"
                "            NativeSiglus.setPaused(handle, false);\n"
                "        }\n"
                "        maybeStartFrameLoop();\n"
                "    }\n"
                "\n"
                "    @Override\n"
                "    protected void onPause() {\n"
                "        stopFrameLoop();\n"
                "        if (handle != 0) {\n"
                "            NativeSiglus.setPaused(handle, true);\n"
                "        }\n"
                "        super.onPause();\n"
                "    }\n"
                "\n"
                "    @Override\n"
                "    protected void onStop() {\n"
                "        stopFrameLoop();\n"
                "        if (handle != 0) {\n"
                "            NativeSiglus.setPaused(handle, true);\n"
                "        }\n"
                "        super.onStop();\n"
                "    }"
            )
            assert old_lifecycle in txt, "Expected onResume/onPause snippet not found in SiglusGameActivity.java"
            txt = txt.replace(old_lifecycle, new_lifecycle, 1)

        if "NativeSiglus.setBackdropBlur" not in txt:
            old_cb = "        NativeSiglus.setNativeMessageboxCallback(handle);"
            new_cb = (
                "        NativeSiglus.setNativeMessageboxCallback(handle);\n"
                '        int blurPct = getIntent() != null ? getIntent().getIntExtra("backdrop_blur_strength", 50) : 50;\n'
                "        NativeSiglus.setBackdropBlur(handle, blurPct / 100.0f);\n"
                "        NativeSiglus.setReaderHideUi(handle, readerOverlayEnabled && !readerTempHidden);"
            )
            assert old_cb in txt, "Expected setNativeMessageboxCallback anchor not found in SiglusGameActivity.java"
            txt = txt.replace(old_cb, new_cb, 1)

        if "setupReaderOverlay()" not in txt:
            old_back = "        installBackKeyHandling();"
            new_back = (
                "        installBackKeyHandling();\n"
                "        setupReaderOverlay();"
            )
            assert old_back in txt, "installBackKeyHandling anchor not found in SiglusGameActivity.java"
            txt = txt.replace(old_back, new_back, 1)

            old_doframe = "        Choreographer.getInstance().postFrameCallback(this);"
            new_doframe = (
                "        pollReaderOverlay(false);\n"
                "        Choreographer.getInstance().postFrameCallback(this);"
            )
            assert old_doframe in txt, "doFrame postFrameCallback anchor not found in SiglusGameActivity.java"
            # Replace only the occurrence inside doFrame (the last occurrence in the file)
            idx_df = txt.rfind(old_doframe)
            txt = txt[:idx_df] + new_doframe + txt[idx_df + len(old_doframe):]

            reader_ui_code = """
    // ---- Mobile Reader Overlay (V16) ----
    private boolean readerOverlayEnabled = true;
    private boolean readerTempHidden = false;
    private int readerOverlayRgb = 0x000000;
    private android.widget.LinearLayout readerLayer;
    private android.widget.ScrollView readerScroll;
    private android.widget.LinearLayout readerMessagesBox;
    private android.widget.LinearLayout readerChoicesBox;
    private android.widget.FrameLayout readerAdvanceBtn;
    private View readerAdvanceSymbol;
    private android.animation.ObjectAnimator readerPulseAnim;
    private android.graphics.Typeface readerTypeface = android.graphics.Typeface.DEFAULT;
    private android.widget.TextView readerTogglePill;
    private String lastReaderJson = "";
    private int readerPollCounter = 0;

    private boolean isReaderTintLight() {
        int r = (readerOverlayRgb >> 16) & 0xFF;
        int g = (readerOverlayRgb >> 8) & 0xFF;
        int b = readerOverlayRgb & 0xFF;
        return (r * 299 + g * 587 + b * 114) > 145000;
    }

    private android.graphics.drawable.GradientDrawable makeRoundedBox(int fillColor, int strokeColor, float radiusDp, float strokeDp) {
        float dp = getResources().getDisplayMetrics().density;
        android.graphics.drawable.GradientDrawable gd = new android.graphics.drawable.GradientDrawable();
        gd.setShape(android.graphics.drawable.GradientDrawable.RECTANGLE);
        gd.setCornerRadius(radiusDp * dp);
        gd.setColor(fillColor);
        gd.setStroke((int) Math.max(1f, strokeDp * dp), strokeColor);
        return gd;
    }

    private android.graphics.Typeface loadReaderTypeface(String spec) {
        if (spec == null || spec.isEmpty()) return android.graphics.Typeface.DEFAULT;
        if ("serif".equals(spec)) return android.graphics.Typeface.SERIF;
        if ("monospace".equals(spec)) return android.graphics.Typeface.MONOSPACE;
        if (spec.startsWith("file:")) {
            try {
                java.io.File f = new java.io.File(spec.substring(5));
                if (f.isFile()) {
                    android.graphics.Typeface tf = android.graphics.Typeface.createFromFile(f);
                    if (tf != null) return tf;
                }
            } catch (Throwable ignored) {}
        }
        return android.graphics.Typeface.DEFAULT;
    }

    private void setupReaderOverlay() {
        readerOverlayEnabled = getIntent() == null || getIntent().getBooleanExtra("reader_overlay_enabled", true);
        readerOverlayRgb = getIntent() != null ? (getIntent().getIntExtra("reader_overlay_color", 0x000000) & 0xFFFFFF) : 0x000000;
        String fontSpec = getIntent() != null ? getIntent().getStringExtra("reader_overlay_font") : "";
        readerTypeface = loadReaderTypeface(fontSpec);
        if (!readerOverlayEnabled) {
            return;
        }
        android.view.ViewGroup contentRoot = findViewById(android.R.id.content);
        if (contentRoot == null) return;

        float dp = getResources().getDisplayMetrics().density;
        boolean light = isReaderTintLight();
        int primaryText = light ? 0xFF14161C : 0xFFF5F7FA;
        int borderColor = light ? 0xAA2A3040 : 0xAAFFFFFF;
        int btnFill = light ? 0xB8FFFFFF : 0x88141822;

        // 50% translucent full-screen tinted layer (alpha = 128 = 0x80)
        readerLayer = new android.widget.LinearLayout(this);
        readerLayer.setOrientation(android.widget.LinearLayout.VERTICAL);
        readerLayer.setBackgroundColor(0x80000000 | readerOverlayRgb);
        readerLayer.setPadding(0, 0, 0, 0);
        readerLayer.setVisibility(View.GONE);
        readerLayer.setClickable(true);

        // Full-screen scrollable stack: previous + current text cards, followed at the bottom by choices or advance button
        readerScroll = new android.widget.ScrollView(this);
        readerScroll.setVerticalScrollBarEnabled(false);
        readerScroll.setFillViewport(true);
        readerScroll.setClipToPadding(false);
        readerScroll.setPadding((int) (14 * dp), (int) (54 * dp), (int) (14 * dp), (int) (28 * dp));
        readerScroll.setLayoutParams(new android.widget.LinearLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.MATCH_PARENT));

        android.widget.LinearLayout scrollContent = new android.widget.LinearLayout(this);
        scrollContent.setOrientation(android.widget.LinearLayout.VERTICAL);
        scrollContent.setGravity(android.view.Gravity.BOTTOM);

        readerMessagesBox = new android.widget.LinearLayout(this);
        readerMessagesBox.setOrientation(android.widget.LinearLayout.VERTICAL);
        scrollContent.addView(readerMessagesBox, new android.widget.LinearLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT));

        // Choice buttons container (inside scroll, 22dp below last text card)
        readerChoicesBox = new android.widget.LinearLayout(this);
        readerChoicesBox.setOrientation(android.widget.LinearLayout.VERTICAL);
        readerChoicesBox.setVisibility(View.GONE);
        android.widget.LinearLayout.LayoutParams choicesLp = new android.widget.LinearLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT);
        choicesLp.topMargin = (int) (22 * dp);
        scrollContent.addView(readerChoicesBox, choicesLp);

        // Dedicated bottom advance button (inside scroll, 22dp below last text card) with pixel-centered pulsing ↵
        readerAdvanceBtn = new android.widget.FrameLayout(this);
        readerAdvanceBtn.setBackground(makeRoundedBox(btnFill, borderColor, 14f, 1.4f));
        readerAdvanceBtn.setOnClickListener(v -> {
            if (handle != 0) {
                NativeSiglus.readerAdvance(handle);
                pollReaderOverlay(true);
            }
        });

        final int symColor = primaryText;
        final float symSizePx = 26f * getResources().getDisplayMetrics().scaledDensity;
        final android.graphics.Typeface symTf = readerTypeface;
        readerAdvanceSymbol = new View(this) {
            private final android.graphics.Paint p = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
            private final android.graphics.Rect bounds = new android.graphics.Rect();
            {
                p.setColor(symColor);
                p.setTextSize(symSizePx);
                p.setTypeface(android.graphics.Typeface.create(symTf, android.graphics.Typeface.BOLD));
            }
            @Override
            protected void onDraw(android.graphics.Canvas canvas) {
                super.onDraw(canvas);
                String glyph = "\\u21B5";
                p.getTextBounds(glyph, 0, glyph.length(), bounds);
                float x = (getWidth() * 0.5f) - bounds.exactCenterX();
                float y = (getHeight() * 0.5f) - bounds.exactCenterY();
                canvas.drawText(glyph, x, y, p);
            }
        };
        readerAdvanceBtn.addView(readerAdvanceSymbol, new android.widget.FrameLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.MATCH_PARENT));

        readerPulseAnim = android.animation.ObjectAnimator.ofFloat(readerAdvanceSymbol, "alpha", 0.0f, 1.0f);
        readerPulseAnim.setDuration(1500L);
        readerPulseAnim.setRepeatMode(android.animation.ValueAnimator.REVERSE);
        readerPulseAnim.setRepeatCount(android.animation.ValueAnimator.INFINITE);
        readerPulseAnim.setInterpolator(new android.view.animation.AccelerateDecelerateInterpolator());
        readerPulseAnim.start();

        android.widget.LinearLayout.LayoutParams advLp = new android.widget.LinearLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                (int) (54 * dp));
        advLp.topMargin = (int) (22 * dp);
        scrollContent.addView(readerAdvanceBtn, advLp);

        readerScroll.addView(scrollContent, new android.widget.FrameLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT));
        readerLayer.addView(readerScroll);

        contentRoot.addView(readerLayer, new android.widget.FrameLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.MATCH_PARENT));

        // Subtle top-right toggle pill so the player can temporarily access Save/Load/Config
        readerTogglePill = new android.widget.TextView(this);
        readerTogglePill.setText("Original UI");
        readerTogglePill.setTextColor(0xE0FFFFFF);
        readerTogglePill.setTextSize(12f);
        readerTogglePill.setTypeface(readerTypeface);
        readerTogglePill.setBackground(makeRoundedBox(0x66000000, 0x66FFFFFF, 14f, 1f));
        readerTogglePill.setPadding((int) (12 * dp), (int) (6 * dp), (int) (12 * dp), (int) (6 * dp));
        readerTogglePill.setVisibility(View.GONE);
        readerTogglePill.setOnClickListener(v -> {
            readerTempHidden = !readerTempHidden;
            readerTogglePill.setText(readerTempHidden ? "Reader UI" : "Original UI");
            if (handle != 0) {
                NativeSiglus.setReaderHideUi(handle, readerOverlayEnabled && !readerTempHidden);
            }
            if (readerTempHidden && readerLayer != null) {
                readerLayer.setVisibility(View.GONE);
            } else {
                lastReaderJson = "";
                pollReaderOverlay(true);
            }
        });
        android.widget.FrameLayout.LayoutParams pillLp = new android.widget.FrameLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                android.view.Gravity.TOP | android.view.Gravity.END);
        pillLp.topMargin = (int) (12 * dp);
        pillLp.rightMargin = (int) (12 * dp);
        contentRoot.addView(readerTogglePill, pillLp);
    }

    private void pollReaderOverlay(boolean force) {
        if (!readerOverlayEnabled || readerLayer == null || handle == 0) {
            return;
        }
        readerPollCounter++;
        if (!force && (readerPollCounter % 3) != 0) {
            return;
        }
        String json = NativeSiglus.getReaderState(handle);
        if (json == null || json.isEmpty()) {
            return;
        }
        if (!force && json.equals(lastReaderJson)) {
            return;
        }
        lastReaderJson = json;
        try {
            JSONObject obj = new JSONObject(json);
            boolean active = obj.optBoolean("active", false);
            if (!active) {
                readerLayer.setVisibility(View.GONE);
                if (readerTogglePill != null) readerTogglePill.setVisibility(View.GONE);
                return;
            }
            if (readerTogglePill != null) {
                readerTogglePill.setVisibility(View.VISIBLE);
            }
            if (readerTempHidden) {
                readerLayer.setVisibility(View.GONE);
                return;
            }
            readerLayer.setVisibility(View.VISIBLE);

            float dp = getResources().getDisplayMetrics().density;
            boolean light = isReaderTintLight();
            int curTextColor = light ? 0xFF101318 : 0xFFFFFFFF;
            int prevTextColor = light ? 0xC81C222E : 0xC8E8ECF4;
            int speakerColor = light ? 0xFF1A4B8C : 0xFF9AD0FF;
            int curFill = light ? 0xB0FFFFFF : 0x7A10141E;
            int prevFill = light ? 0x66FFFFFF : 0x4510141E;
            int curStroke = light ? 0xAA222836 : 0xB8FFFFFF;
            int prevStroke = light ? 0x55222836 : 0x55FFFFFF;

            org.json.JSONArray entries = obj.optJSONArray("entries");
            readerMessagesBox.removeAllViews();
            if (entries != null) {
                int count = entries.length();
                for (int i = 0; i < count; i++) {
                    JSONObject item = entries.optJSONObject(i);
                    if (item == null) continue;
                    String speaker = item.optString("speaker", "").trim();
                    String text = item.optString("text", "").trim();
                    if (text.isEmpty() && speaker.isEmpty()) continue;
                    boolean isCurrent = (i == count - 1);

                    android.widget.LinearLayout card = new android.widget.LinearLayout(this);
                    card.setOrientation(android.widget.LinearLayout.VERTICAL);
                    card.setBackground(makeRoundedBox(
                            isCurrent ? curFill : prevFill,
                            isCurrent ? curStroke : prevStroke,
                            18f,
                            isCurrent ? 1.4f : 1.0f));
                    int ph = (int) (16 * dp);
                    int pv = (int) (12 * dp);
                    card.setPadding(ph, pv, ph, pv);

                    if (!speaker.isEmpty()) {
                        android.widget.TextView spTv = new android.widget.TextView(this);
                        spTv.setText(speaker);
                        spTv.setTextColor(speakerColor);
                        spTv.setTextSize(13.5f);
                        spTv.setTypeface(readerTypeface, android.graphics.Typeface.BOLD);
                        spTv.setPadding(0, 0, 0, (int) (4 * dp));
                        card.addView(spTv);
                    }

                    android.widget.TextView bodyTv = new android.widget.TextView(this);
                    bodyTv.setText(text);
                    bodyTv.setTextColor(isCurrent ? curTextColor : prevTextColor);
                    bodyTv.setTextSize(isCurrent ? 17f : 15.5f);
                    bodyTv.setTypeface(readerTypeface);
                    bodyTv.setLineSpacing(0f, 1.22f);
                    card.addView(bodyTv);

                    android.widget.LinearLayout.LayoutParams cardLp = new android.widget.LinearLayout.LayoutParams(
                            android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                            android.view.ViewGroup.LayoutParams.WRAP_CONTENT);
                    cardLp.topMargin = (int) (10 * dp);
                    readerMessagesBox.addView(card, cardLp);
                }
            }

            org.json.JSONArray choices = obj.optJSONArray("choices");
            readerChoicesBox.removeAllViews();
            if (choices != null && choices.length() > 0) {
                readerAdvanceBtn.setVisibility(View.GONE);
                readerChoicesBox.setVisibility(View.VISIBLE);
                int choiceFill = light ? 0xCCFFFFFF : 0x991A2234;
                for (int i = 0; i < choices.length(); i++) {
                    JSONObject ch = choices.optJSONObject(i);
                    if (ch == null) continue;
                    final int chIdx = ch.optInt("index", i);
                    String chText = ch.optString("text", "");
                    android.widget.TextView btn = new android.widget.TextView(this);
                    btn.setText(chText);
                    btn.setTextColor(curTextColor);
                    btn.setTextSize(16.5f);
                    btn.setTypeface(readerTypeface, android.graphics.Typeface.BOLD);
                    btn.setGravity(android.view.Gravity.CENTER);
                    btn.setBackground(makeRoundedBox(choiceFill, curStroke, 14f, 1.4f));
                    btn.setPadding((int) (16 * dp), (int) (13 * dp), (int) (16 * dp), (int) (13 * dp));
                    btn.setOnClickListener(v -> {
                        if (handle != 0) {
                            NativeSiglus.readerSelectChoice(handle, chIdx);
                            lastReaderJson = "";
                            pollReaderOverlay(true);
                        }
                    });
                    android.widget.LinearLayout.LayoutParams chLp = new android.widget.LinearLayout.LayoutParams(
                            android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                            android.view.ViewGroup.LayoutParams.WRAP_CONTENT);
                    chLp.topMargin = (int) (8 * dp);
                    readerChoicesBox.addView(btn, chLp);
                }
            } else {
                readerChoicesBox.setVisibility(View.GONE);
                readerAdvanceBtn.setVisibility(View.VISIBLE);
            }

            readerScroll.post(() -> readerScroll.fullScroll(View.FOCUS_DOWN));
        } catch (Throwable ignored) {}
    }
"""
            idx = txt.rfind("}")
            assert idx != -1
            txt = txt[:idx] + reader_ui_code + "}\n"

        act.write_text(txt, encoding="utf-8")
        print("[patch] Hooked pause, blur & Mobile Reader Overlay into SiglusGameActivity.java")


def patch_reader_overlay_rust():
    # 1. Hide original PC text bar in runtime/ui.rs
    ui_rs = Path("siglus_rs/crates/siglus_scene_vm/src/runtime/ui.rs")
    if ui_rs.exists():
        txt = ui_rs.read_text(encoding="utf-8")
        if "hide_native_reader_ui()" not in txt:
            old_hide = (
                "        let mwnd_hidden =\n"
                "            script.mwnd_disp_off_flag || syscom.hide_mwnd.onoff || syscom.msg_back_open;"
            )
            new_hide = (
                "        let mwnd_hidden = script.mwnd_disp_off_flag\n"
                "            || syscom.hide_mwnd.onoff\n"
                "            || syscom.msg_back_open\n"
                "            || crate::runtime::hide_native_reader_ui();"
            )
            assert old_hide in txt, "mwnd_hidden anchor not found in ui.rs"
            txt = txt.replace(old_hide, new_hide, 1)
            ui_rs.write_text(txt, encoding="utf-8")
            print("[patch] Added Reader Overlay mwnd suppression in runtime/ui.rs")

    # 2. Hide embedded mwnd buttons & btnselitem buttons + add reader state/choice helpers in runtime/mod.rs
    rt_mod = Path("siglus_rs/crates/siglus_scene_vm/src/runtime/mod.rs")
    if rt_mod.exists():
        txt = rt_mod.read_text(encoding="utf-8")
        if "HIDE_NATIVE_READER_UI" not in txt:
            # 2a0. Hide in-game mouse cursor while Reader Overlay is active
            old_cursor_guard = (
                "    fn append_mouse_cursor_sprite(&mut self, list: &mut Vec<RenderSprite>) {\n"
                "        if !self.globals.script.cursor_runtime_visible || self.globals.script.cursor_disp_off {"
            )
            new_cursor_guard = (
                "    fn append_mouse_cursor_sprite(&mut self, list: &mut Vec<RenderSprite>) {\n"
                "        if !self.globals.script.cursor_runtime_visible\n"
                "            || self.globals.script.cursor_disp_off\n"
                "            || hide_native_reader_ui()\n"
                "        {"
            )
            assert old_cursor_guard in txt, "append_mouse_cursor_sprite guard not found in runtime/mod.rs"
            txt = txt.replace(old_cursor_guard, new_cursor_guard, 1)

            # 2a. Suppress append_mwnd_embedded_groups
            old_mwnd_emb = (
                "    if ctx.globals.script.mwnd_disp_off_flag\n"
                "        || ctx.globals.syscom.hide_mwnd.onoff\n"
                "        || ctx.globals.syscom.msg_back_open\n"
                "    {"
            )
            new_mwnd_emb = (
                "    if ctx.globals.script.mwnd_disp_off_flag\n"
                "        || ctx.globals.syscom.hide_mwnd.onoff\n"
                "        || ctx.globals.syscom.msg_back_open\n"
                "        || hide_native_reader_ui()\n"
                "    {"
            )
            assert old_mwnd_emb in txt, "append_mwnd_embedded_groups guard not found in runtime/mod.rs"
            txt = txt.replace(old_mwnd_emb, new_mwnd_emb, 1)

            # 2b. Suppress append_btnselitem_groups when reader overlay hides native UI
            old_btnsel = (
                "            if let Some(items) = st.btnselitem_lists.get(&stage_idx) {\n"
                "                append_btnselitem_groups(\n"
                "                    ctx,\n"
                "                    form_id,\n"
                "                    worlds,\n"
                "                    stage_idx,\n"
                "                    items,\n"
                "                    &mut render_nodes,\n"
                "                    object_keys,\n"
                "                    &mut debug,\n"
                "                );\n"
                "            }"
            )
            new_btnsel = (
                "            if !hide_native_reader_ui() {\n"
                "                if let Some(items) = st.btnselitem_lists.get(&stage_idx) {\n"
                "                    append_btnselitem_groups(\n"
                "                        ctx,\n"
                "                        form_id,\n"
                "                        worlds,\n"
                "                        stage_idx,\n"
                "                        items,\n"
                "                        &mut render_nodes,\n"
                "                        object_keys,\n"
                "                        &mut debug,\n"
                "                    );\n"
                "                }\n"
                "            }"
            )
            assert old_btnsel in txt, "append_btnselitem_groups call not found in runtime/mod.rs"
            txt = txt.replace(old_btnsel, new_btnsel, 1)

            # 2c. Add reader helper methods inside impl CommandContext right before handle_selbtn_key
            anchor_sel = "    fn handle_selbtn_key(&mut self, k: input::VmKey) -> bool {"
            assert anchor_sel in txt, "handle_selbtn_key anchor not found in runtime/mod.rs"
            reader_ctx_methods = r"""    pub fn reader_pick_selbtn(&mut self, idx: usize) -> bool {
        if !self.globals.selbtn.started || !self.selbtn_accepts_input() {
            return false;
        }
        if self
            .globals
            .selbtn
            .choices
            .get(idx)
            .is_some_and(Self::selbtn_choice_selectable)
        {
            self.globals.selbtn.cursor = idx;
            self.sync_selbtn_item_selection();
            self.finish_selbtn(idx as i64);
            return true;
        }
        false
    }

    pub fn reader_pick_mwnd_selection(&mut self, idx: usize) -> bool {
        let Some((form_id, stage_idx, mwnd_idx)) = self.globals.focused_stage_mwnd else {
            return false;
        };
        let mut ok = false;
        if let Some(st) = self.globals.stage_forms.get_mut(&form_id) {
            if let Some(list) = st.mwnd_lists.get_mut(&stage_idx) {
                if let Some(m) = list.get_mut(mwnd_idx) {
                    if let Some(sel) = m.selection.as_mut() {
                        if idx < sel.choices.len() {
                            sel.cursor = idx;
                            ok = true;
                        }
                    }
                }
            }
        }
        if ok {
            self.handle_mwnd_selection_key(input::VmKey::Enter);
        }
        ok
    }

    pub fn reader_state_json(&self) -> String {
        let mut choices: Vec<(usize, String)> = Vec::new();
        if self.globals.selbtn.started && !self.globals.selbtn.choices.is_empty() {
            for (i, c) in self.globals.selbtn.choices.iter().enumerate() {
                if Self::selbtn_choice_selectable(c) {
                    choices.push((i, c.text.clone()));
                }
            }
        } else if let Some((form_id, stage_idx, mwnd_idx)) = self.globals.focused_stage_mwnd {
            if let Some(st) = self.globals.stage_forms.get(&form_id) {
                if let Some(m) = st.mwnd_lists.get(&stage_idx).and_then(|l| l.get(mwnd_idx)) {
                    if let Some(sel) = m.selection.as_ref() {
                        for (i, c) in sel.choices.iter().enumerate() {
                            choices.push((i, c.text.clone()));
                        }
                    }
                }
            }
        }

        let mut mwnd_open = false;
        let mut cur_name = String::new();
        let mut cur_text = String::new();
        let hidden_by_game =
            self.globals.script.mwnd_disp_off_flag || self.globals.syscom.msg_back_open;

        if !hidden_by_game {
            // Prefer current active mwnd, fallback to any open mwnd
            'outer: for st in self.globals.stage_forms.values() {
                if let Some(no) = self.globals.current_mwnd_no {
                    if let Some(m) = st
                        .mwnd_lists
                        .get(&self.globals.current_mwnd_stage_idx)
                        .and_then(|l| l.get(no))
                    {
                        if m.open {
                            mwnd_open = true;
                            cur_name = m.name_text.clone();
                            cur_text = m.msg_text.clone();
                            break 'outer;
                        }
                    }
                }
                for list in st.mwnd_lists.values() {
                    for m in list {
                        if m.open && (!m.msg_text.is_empty() || !m.name_text.is_empty()) {
                            mwnd_open = true;
                            cur_name = m.name_text.clone();
                            cur_text = m.msg_text.clone();
                            break 'outer;
                        }
                    }
                }
            }
        }

        let mut entries: Vec<(String, String)> = Vec::new();
        for bk in self.globals.msgbk_forms.values() {
            let cap = bk.history.len();
            if cap == 0 || bk.history_cnt == 0 {
                continue;
            }
            let total = bk.history_cnt.min(cap);
            let skip = total.saturating_sub(18);
            for i in skip..total {
                let idx = (bk.history_start_pos + i) % cap;
                let e = &bk.history[idx];
                if e.pct_flag {
                    continue;
                }
                let t = e.msg_str.trim();
                let sp = e.disp_name.trim();
                if !t.is_empty() {
                    entries.push((sp.to_string(), t.to_string()));
                }
            }
            if !entries.is_empty() {
                break;
            }
        }

        let cur_t = cur_text.trim();
        let cur_s = cur_name.trim();
        if !cur_t.is_empty() {
            let dup = entries
                .last()
                .map(|(_, last_t)| last_t == cur_t)
                .unwrap_or(false);
            if !dup {
                entries.push((cur_s.to_string(), cur_t.to_string()));
            }
        }

        let active = (mwnd_open && !entries.is_empty()) || !choices.is_empty();
        let mut out = String::with_capacity(512);
        out.push_str("{\"active\":");
        out.push_str(if active { "true" } else { "false" });
        out.push_str(",\"entries\":[");
        for (i, (sp, tx)) in entries.iter().enumerate() {
            if i > 0 {
                out.push(',');
            }
            out.push_str("{\"speaker\":\"");
            reader_json_escape(&mut out, sp);
            out.push_str("\",\"text\":\"");
            reader_json_escape(&mut out, tx);
            out.push_str("\"}");
        }
        out.push_str("],\"choices\":[");
        for (i, (idx, tx)) in choices.iter().enumerate() {
            if i > 0 {
                out.push(',');
            }
            out.push_str("{\"index\":");
            out.push_str(&idx.to_string());
            out.push_str(",\"text\":\"");
            reader_json_escape(&mut out, tx);
            out.push_str("\"}");
        }
        out.push_str("]}");
        out
    }

"""
            txt = txt.replace(anchor_sel, reader_ctx_methods + anchor_sel, 1)

            # 2d. Append module-level atomic flag and JSON escape helper
            module_helpers = """
static HIDE_NATIVE_READER_UI: std::sync::atomic::AtomicBool =
    std::sync::atomic::AtomicBool::new(false);

pub fn set_hide_native_reader_ui(hide: bool) {
    HIDE_NATIVE_READER_UI.store(hide, std::sync::atomic::Ordering::Relaxed);
}

pub fn hide_native_reader_ui() -> bool {
    HIDE_NATIVE_READER_UI.load(std::sync::atomic::Ordering::Relaxed)
}

fn reader_json_escape(out: &mut String, s: &str) {
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\\\\""),
            '\\\\' => out.push_str("\\\\\\\\"),
            '\\n' => out.push_str("\\\\n"),
            '\\r' => out.push_str("\\\\r"),
            '\\t' => out.push_str("\\\\t"),
            c if (c as u32) < 0x20 => {}
            c => out.push(c),
        }
    }
}
"""
            txt = txt + "\n" + module_helpers
            rt_mod.write_text(txt, encoding="utf-8")
            print("[patch] Added Reader Overlay state, choice picking, and native UI suppression to runtime/mod.rs")


def patch_blurred_backdrop():
    rmod = Path("siglus_rs/crates/siglus_scene_vm/src/render/mod.rs")
    if not rmod.exists():
        print("[patch] WARNING: render/mod.rs not found")
        return
    txt = rmod.read_text(encoding="utf-8")
    if "backdrop_blur" in txt:
        return

    # 1. Add fields to Renderer struct
    old_struct_end = "    emote_compositor: emote::EmoteCompositor,\n}"
    new_struct_end = (
        "    emote_compositor: emote::EmoteCompositor,\n"
        "    backdrop_blur: Option<BackdropBlur>,\n"
        "    backdrop_blur_strength: f32,\n"
        "    last_bg_image_key: Option<ImageKey>,\n"
        "}"
    )
    assert old_struct_end in txt, "Renderer struct end not found"
    txt = txt.replace(old_struct_end, new_struct_end, 1)

    # 2. Initialize fields in Renderer::new_internal
    old_init_end = "            emote_compositor,\n        })"
    new_init_end = (
        "            emote_compositor,\n"
        "            backdrop_blur: None,\n"
        "            backdrop_blur_strength: 0.50,\n"
        "            last_bg_image_key: None,\n"
        "        })"
    )
    assert old_init_end in txt, "Renderer Ok(Self) end not found"
    txt = txt.replace(old_init_end, new_init_end, 1)

    # 3. Draw blurred backdrop before render_copy_pass on external letterboxed target
    old_copy_call = (
        "            self.render_copy_pass(\n"
        "                &mut encoder,\n"
        "                ColorTarget::External(&view),\n"
        "                final_target,\n"
        "                blit_range,\n"
        "            )?;"
    )
    new_copy_call = (
        "            let drew_backdrop = self.maybe_render_letterbox_backdrop(&mut encoder, &view, Some(final_target));\n"
        "            self.render_copy_pass_with_clear(\n"
        "                &mut encoder,\n"
        "                ColorTarget::External(&view),\n"
        "                final_target,\n"
        "                blit_range,\n"
        "                !drew_backdrop,\n"
        "            )?;"
    )
    assert old_copy_call in txt, "render_copy_pass call in render_frame not found"
    txt = txt.replace(old_copy_call, new_copy_call, 1)

    # 4. Draw blurred backdrop in render_ordinary_frame_to_surface
    old_ordinary_slice = (
        "        self.render_command_slice(\n"
        "            &mut encoder,\n"
        "            ColorTarget::External(view),\n"
        "            DepthTarget::Surface,\n"
        "            0..draw_count,\n"
        "            wgpu::LoadOp::Clear(wgpu::Color::BLACK),\n"
        "            true,\n"
        "            None,\n"
        "            None,\n"
        "        )?;"
    )
    new_ordinary_slice = (
        "        self.update_last_bg_image_key();\n"
        "        let drew_backdrop = self.maybe_render_letterbox_backdrop(&mut encoder, view, None);\n"
        "        let color_load = if drew_backdrop {\n"
        "            wgpu::LoadOp::Load\n"
        "        } else {\n"
        "            wgpu::LoadOp::Clear(wgpu::Color::BLACK)\n"
        "        };\n"
        "        self.render_command_slice(\n"
        "            &mut encoder,\n"
        "            ColorTarget::External(view),\n"
        "            DepthTarget::Surface,\n"
        "            0..draw_count,\n"
        "            color_load,\n"
        "            true,\n"
        "            None,\n"
        "            None,\n"
        "        )?;"
    )
    assert old_ordinary_slice in txt, "render_command_slice in render_ordinary_frame_to_surface not found"
    txt = txt.replace(old_ordinary_slice, new_ordinary_slice, 1)

    # 5. Add clear_color parameter wrapper for render_copy_pass
    old_copy_sig = (
        "    fn render_copy_pass(\n"
        "        &self,\n"
        "        encoder: &mut wgpu::CommandEncoder,\n"
        "        color_target: ColorTarget<'_>,\n"
        "        src: BackdropTarget,\n"
        "        blit_range: std::ops::Range<u32>,\n"
        "    ) -> Result<()> {"
    )
    new_copy_sig = (
        "    fn render_copy_pass(\n"
        "        &self,\n"
        "        encoder: &mut wgpu::CommandEncoder,\n"
        "        color_target: ColorTarget<'_>,\n"
        "        src: BackdropTarget,\n"
        "        blit_range: std::ops::Range<u32>,\n"
        "    ) -> Result<()> {\n"
        "        self.render_copy_pass_with_clear(encoder, color_target, src, blit_range, true)\n"
        "    }\n"
        "\n"
        "    fn render_copy_pass_with_clear(\n"
        "        &self,\n"
        "        encoder: &mut wgpu::CommandEncoder,\n"
        "        color_target: ColorTarget<'_>,\n"
        "        src: BackdropTarget,\n"
        "        blit_range: std::ops::Range<u32>,\n"
        "        clear_color: bool,\n"
        "    ) -> Result<()> {"
    )
    assert old_copy_sig in txt, "render_copy_pass signature not found"
    txt = txt.replace(old_copy_sig, new_copy_sig, 1)

    old_copy_load = (
        '            label: Some("siglus-copy-pass"),\n'
        "            color_attachments: &[Some(wgpu::RenderPassColorAttachment {\n"
        "                depth_slice: None,\n"
        "                view: color_view,\n"
        "                resolve_target: None,\n"
        "                ops: wgpu::Operations {\n"
        "                    load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),"
    )
    new_copy_load = (
        '            label: Some("siglus-copy-pass"),\n'
        "            color_attachments: &[Some(wgpu::RenderPassColorAttachment {\n"
        "                depth_slice: None,\n"
        "                view: color_view,\n"
        "                resolve_target: None,\n"
        "                ops: wgpu::Operations {\n"
        "                    load: if clear_color {\n"
        "                        wgpu::LoadOp::Clear(wgpu::Color::BLACK)\n"
        "                    } else {\n"
        "                        wgpu::LoadOp::Load\n"
        "                    },"
    )
    assert old_copy_load in txt, "siglus-copy-pass LoadOp not found"
    txt = txt.replace(old_copy_load, new_copy_load, 1)

    # 6. Append true multi-pass separable Gaussian BackdropBlur & Renderer helper methods
    backdrop_impl = r"""
const BACKDROP_BLUR_W: u32 = 320;
const BACKDROP_BLUR_H: u32 = 180;

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct GaussPassUniform {
    dir_and_sigma: [f32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct BackdropPresentUniform {
    uv_scale: [f32; 2],
    uv_offset: [f32; 2],
    viewport_uv: [f32; 4],
    dim_and_pad: [f32; 4],
}

const GAUSS_PASS_WGSL: &str = r#"
struct GaussUniform {
    dir_and_sigma: vec4<f32>,
};

@group(0) @binding(0) var src_tex: texture_2d<f32>;
@group(0) @binding(1) var src_samp: sampler;
@group(0) @binding(2) var<uniform> u: GaussUniform;

struct VsOut {
    @builtin(position) pos: vec4<f32>,
    @location(0) uv: vec2<f32>,
};

@vertex
fn vs_main(@builtin(vertex_index) idx: u32) -> VsOut {
    var positions = array<vec2<f32>, 3>(
        vec2<f32>(-1.0, -3.0),
        vec2<f32>(-1.0,  1.0),
        vec2<f32>( 3.0,  1.0)
    );
    let p = positions[idx];
    var out: VsOut;
    out.pos = vec4<f32>(p, 0.0, 1.0);
    out.uv = vec2<f32>((p.x + 1.0) * 0.5, (1.0 - p.y) * 0.5);
    return out;
}

@fragment
fn fs_main(in: VsOut) -> @location(0) vec4<f32> {
    let dir = u.dir_and_sigma.xy;
    let sigma = max(u.dir_and_sigma.z, 0.25);
    let inv_2s2 = 0.5 / (sigma * sigma);
    var acc = vec3<f32>(0.0, 0.0, 0.0);
    var wsum = 0.0;
    for (var i: i32 = -6; i <= 6; i = i + 1) {
        let fi = f32(i);
        let w = exp(-(fi * fi) * inv_2s2);
        let c = clamp(in.uv + dir * fi, vec2<f32>(0.001, 0.001), vec2<f32>(0.999, 0.999));
        acc = acc + textureSampleLevel(src_tex, src_samp, c, 0.0).rgb * w;
        wsum = wsum + w;
    }
    return vec4<f32>(acc / wsum, 1.0);
}
"#;

const BACKDROP_PRESENT_WGSL: &str = r#"
struct PresentUniform {
    uv_scale: vec2<f32>,
    uv_offset: vec2<f32>,
    viewport_uv: vec4<f32>,
    dim_and_pad: vec4<f32>,
};

@group(0) @binding(0) var bg_tex: texture_2d<f32>;
@group(0) @binding(1) var bg_samp: sampler;
@group(0) @binding(2) var<uniform> u: PresentUniform;

struct VsOut {
    @builtin(position) pos: vec4<f32>,
    @location(0) uv: vec2<f32>,
};

@vertex
fn vs_main(@builtin(vertex_index) idx: u32) -> VsOut {
    var positions = array<vec2<f32>, 3>(
        vec2<f32>(-1.0, -3.0),
        vec2<f32>(-1.0,  1.0),
        vec2<f32>( 3.0,  1.0)
    );
    let p = positions[idx];
    var out: VsOut;
    out.pos = vec4<f32>(p, 0.0, 1.0);
    out.uv = vec2<f32>((p.x + 1.0) * 0.5, (1.0 - p.y) * 0.5);
    return out;
}

@fragment
fn fs_main(in: VsOut) -> @location(0) vec4<f32> {
    if (in.uv.x >= u.viewport_uv.x && in.uv.x <= u.viewport_uv.z &&
        in.uv.y >= u.viewport_uv.y && in.uv.y <= u.viewport_uv.w) {
        return vec4<f32>(0.0, 0.0, 0.0, 1.0);
    }
    let base_uv = clamp(in.uv * u.uv_scale + u.uv_offset, vec2<f32>(0.002, 0.002), vec2<f32>(0.998, 0.998));
    let col = textureSampleLevel(bg_tex, bg_samp, base_uv, 0.0).rgb;
    return vec4<f32>(col * u.dim_and_pad.x, 1.0);
}
"#;

#[derive(Debug)]
struct BackdropBlur {
    _ping_tex: wgpu::Texture,
    ping_view: wgpu::TextureView,
    _pong_tex: wgpu::Texture,
    pong_view: wgpu::TextureView,
    linear_sampler: wgpu::Sampler,
    blur_bgl: wgpu::BindGroupLayout,
    blur_pipeline: wgpu::RenderPipeline,
    h_uniform_buf: wgpu::Buffer,
    v_uniform_buf: wgpu::Buffer,
    present_bgl: wgpu::BindGroupLayout,
    present_pipeline: wgpu::RenderPipeline,
    present_uniform_buf: wgpu::Buffer,
    format: wgpu::TextureFormat,
}

impl BackdropBlur {
    fn new(device: &wgpu::Device, format: wgpu::TextureFormat) -> Self {
        let rt_desc = |label: &'static str| wgpu::TextureDescriptor {
            label: Some(label),
            size: wgpu::Extent3d {
                width: BACKDROP_BLUR_W,
                height: BACKDROP_BLUR_H,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
            view_formats: &[],
        };
        let ping_tex = device.create_texture(&rt_desc("siglus-backdrop-ping"));
        let ping_view = ping_tex.create_view(&wgpu::TextureViewDescriptor::default());
        let pong_tex = device.create_texture(&rt_desc("siglus-backdrop-pong"));
        let pong_view = pong_tex.create_view(&wgpu::TextureViewDescriptor::default());

        let linear_sampler = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("siglus-backdrop-linear-sampler"),
            address_mode_u: wgpu::AddressMode::ClampToEdge,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            address_mode_w: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            mipmap_filter: wgpu::MipmapFilterMode::Nearest,
            ..Default::default()
        });

        let blur_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("siglus-gauss-bgl"),
            entries: &[
                texture_layout_entry(0),
                sampler_layout_entry(1),
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: NonZeroU64::new(
                            std::mem::size_of::<GaussPassUniform>() as u64,
                        ),
                    },
                    count: None,
                },
            ],
        });
        let blur_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("siglus-gauss-shader"),
            source: wgpu::ShaderSource::Wgsl(GAUSS_PASS_WGSL.into()),
        });
        let blur_pl = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("siglus-gauss-pl"),
            bind_group_layouts: &[Some(&blur_bgl)],
            immediate_size: 0,
        });
        let blur_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            cache: None,
            label: Some("siglus-gauss-pipeline"),
            layout: Some(&blur_pl),
            vertex: wgpu::VertexState {
                module: &blur_shader,
                entry_point: Some("vs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                buffers: &[],
            },
            fragment: Some(wgpu::FragmentState {
                module: &blur_shader,
                entry_point: Some("fs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format: wgpu::TextureFormat::Rgba8Unorm,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                strip_index_format: None,
                front_face: wgpu::FrontFace::Ccw,
                cull_mode: None,
                polygon_mode: wgpu::PolygonMode::Fill,
                unclipped_depth: false,
                conservative: false,
            },
            depth_stencil: None,
            multisample: wgpu::MultisampleState::default(),
            multiview_mask: None,
        });

        let h_uniform_buf = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("siglus-gauss-h-ubuf"),
            size: std::mem::size_of::<GaussPassUniform>() as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let v_uniform_buf = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("siglus-gauss-v-ubuf"),
            size: std::mem::size_of::<GaussPassUniform>() as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });

        let present_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("siglus-backdrop-present-bgl"),
            entries: &[
                texture_layout_entry(0),
                sampler_layout_entry(1),
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: NonZeroU64::new(
                            std::mem::size_of::<BackdropPresentUniform>() as u64,
                        ),
                    },
                    count: None,
                },
            ],
        });
        let present_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("siglus-backdrop-present-shader"),
            source: wgpu::ShaderSource::Wgsl(BACKDROP_PRESENT_WGSL.into()),
        });
        let present_pl = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("siglus-backdrop-present-pl"),
            bind_group_layouts: &[Some(&present_bgl)],
            immediate_size: 0,
        });
        let present_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            cache: None,
            label: Some("siglus-backdrop-present-pipeline"),
            layout: Some(&present_pl),
            vertex: wgpu::VertexState {
                module: &present_shader,
                entry_point: Some("vs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                buffers: &[],
            },
            fragment: Some(wgpu::FragmentState {
                module: &present_shader,
                entry_point: Some("fs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                strip_index_format: None,
                front_face: wgpu::FrontFace::Ccw,
                cull_mode: None,
                polygon_mode: wgpu::PolygonMode::Fill,
                unclipped_depth: false,
                conservative: false,
            },
            depth_stencil: None,
            multisample: wgpu::MultisampleState::default(),
            multiview_mask: None,
        });
        let present_uniform_buf = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("siglus-backdrop-present-ubuf"),
            size: std::mem::size_of::<BackdropPresentUniform>() as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });

        Self {
            _ping_tex: ping_tex,
            ping_view,
            _pong_tex: pong_tex,
            pong_view,
            linear_sampler,
            blur_bgl,
            blur_pipeline,
            h_uniform_buf,
            v_uniform_buf,
            present_bgl,
            present_pipeline,
            present_uniform_buf,
            format,
        }
    }

    fn run_gauss_pass(
        &self,
        device: &wgpu::Device,
        encoder: &mut wgpu::CommandEncoder,
        src_view: &wgpu::TextureView,
        dst_view: &wgpu::TextureView,
        uniform_buf: &wgpu::Buffer,
    ) {
        let bg = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("siglus-gauss-bg"),
            layout: &self.blur_bgl,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(src_view),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::Sampler(&self.linear_sampler),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: uniform_buf.as_entire_binding(),
                },
            ],
        });
        let mut rp = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            multiview_mask: None,
            label: Some("siglus-gauss-pass"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                depth_slice: None,
                view: dst_view,
                resolve_target: None,
                ops: wgpu::Operations {
                    load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                    store: wgpu::StoreOp::Store,
                },
            })],
            depth_stencil_attachment: None,
            timestamp_writes: None,
            occlusion_query_set: None,
        });
        rp.set_pipeline(&self.blur_pipeline);
        rp.set_bind_group(0, &bg, &[]);
        rp.draw(0..3, 0..1);
    }
}

impl Renderer {
    pub fn set_backdrop_blur_strength(&mut self, strength: f32) {
        self.backdrop_blur_strength = strength.clamp(0.0, 1.0);
    }

    fn update_last_bg_image_key(&mut self) {
        let min_w = ((self.logical_width * 0.70) as u32).max(320);
        let min_h = ((self.logical_height * 0.70) as u32).max(240);
        for cmd in &self.plan.draws {
            if let Some(ref id) = cmd.image_id {
                let key = id.key();
                if let Some(tex) = self.textures.get(&key) {
                    if tex.width >= min_w && tex.height >= min_h {
                        self.last_bg_image_key = Some(key);
                        return;
                    }
                }
            }
        }
    }

    fn maybe_render_letterbox_backdrop(
        &mut self,
        encoder: &mut wgpu::CommandEncoder,
        color_view: &wgpu::TextureView,
        fallback_target: Option<BackdropTarget>,
    ) -> bool {
        if self.backdrop_blur_strength <= 0.005 {
            return false;
        }
        let sw = self.config.width.max(1);
        let sh = self.config.height.max(1);
        let vp = self.surface_viewport;
        if vp.w >= sw && vp.h >= sh {
            return false;
        }

        let need_init = self
            .backdrop_blur
            .as_ref()
            .map(|b| b.format != self.config.format)
            .unwrap_or(true);
        if need_init {
            self.backdrop_blur = Some(BackdropBlur::new(&self.device, self.config.format));
        }

        let (src_view, tw, th) = if let Some(key) = self.last_bg_image_key {
            if let Some(tex) = self.textures.get(&key) {
                (&tex.view, tex.width.max(1), tex.height.max(1))
            } else if let Some(ft) = fallback_target {
                let rt = self.backdrop_target_ref(ft);
                (&rt.view, rt.width.max(1), rt.height.max(1))
            } else {
                return false;
            }
        } else if let Some(ft) = fallback_target {
            let rt = self.backdrop_target_ref(ft);
            (&rt.view, rt.width.max(1), rt.height.max(1))
        } else {
            return false;
        };

        let blur = self.backdrop_blur.as_ref().unwrap();
        let sigma = 0.55 + self.backdrop_blur_strength * 2.65;
        let h_uniform = GaussPassUniform {
            dir_and_sigma: [1.0 / BACKDROP_BLUR_W as f32, 0.0, sigma, 0.0],
        };
        let v_uniform = GaussPassUniform {
            dir_and_sigma: [0.0, 1.0 / BACKDROP_BLUR_H as f32, sigma, 0.0],
        };
        self.queue
            .write_buffer(&blur.h_uniform_buf, 0, bytemuck::bytes_of(&h_uniform));
        self.queue
            .write_buffer(&blur.v_uniform_buf, 0, bytemuck::bytes_of(&v_uniform));

        // 2-iteration separable 13-tap Gaussian blur on 320x180 ping-pong targets
        blur.run_gauss_pass(&self.device, encoder, src_view, &blur.ping_view, &blur.h_uniform_buf);
        blur.run_gauss_pass(&self.device, encoder, &blur.ping_view, &blur.pong_view, &blur.v_uniform_buf);
        blur.run_gauss_pass(&self.device, encoder, &blur.pong_view, &blur.ping_view, &blur.h_uniform_buf);
        blur.run_gauss_pass(&self.device, encoder, &blur.ping_view, &blur.pong_view, &blur.v_uniform_buf);

        let surf_aspect = sw as f32 / sh as f32;
        let tex_aspect = tw as f32 / th as f32;
        let (uv_scale, uv_offset) = if surf_aspect < tex_aspect {
            let sx = surf_aspect / tex_aspect;
            ([sx, 1.0], [(1.0 - sx) * 0.5, 0.0])
        } else {
            let sy = tex_aspect / surf_aspect;
            ([1.0, sy], [0.0, (1.0 - sy) * 0.5])
        };

        let present_uniform = BackdropPresentUniform {
            uv_scale,
            uv_offset,
            viewport_uv: [
                vp.x as f32 / sw as f32,
                vp.y as f32 / sh as f32,
                (vp.x + vp.w) as f32 / sw as f32,
                (vp.y + vp.h) as f32 / sh as f32,
            ],
            dim_and_pad: [0.56, 0.0, 0.0, 0.0],
        };
        self.queue.write_buffer(
            &blur.present_uniform_buf,
            0,
            bytemuck::bytes_of(&present_uniform),
        );

        let present_bg = self.device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("siglus-backdrop-present-bg"),
            layout: &blur.present_bgl,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(&blur.pong_view),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::Sampler(&blur.linear_sampler),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: blur.present_uniform_buf.as_entire_binding(),
                },
            ],
        });

        let mut rp = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            multiview_mask: None,
            label: Some("siglus-backdrop-present-pass"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                depth_slice: None,
                view: color_view,
                resolve_target: None,
                ops: wgpu::Operations {
                    load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                    store: wgpu::StoreOp::Store,
                },
            })],
            depth_stencil_attachment: None,
            timestamp_writes: None,
            occlusion_query_set: None,
        });
        rp.set_pipeline(&blur.present_pipeline);
        rp.set_bind_group(0, &present_bg, &[]);
        rp.draw(0..3, 0..1);
        true
    }
}
"""
    txt = txt + "\n" + backdrop_impl
    rmod.write_text(txt, encoding="utf-8")
    print("[patch] Added multi-pass separable Gaussian backdrop blur to render/mod.rs")



def patch_github_self_updater():
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()

    # 1. Add INTERNET + REQUEST_INSTALL_PACKAGES permissions and FileProvider to AndroidManifest.xml
    manifest = Path("siglus_rs/platform/android/app/src/main/AndroidManifest.xml")
    if manifest.exists():
        mtxt = manifest.read_text(encoding="utf-8")
        if "android.permission.INTERNET" not in mtxt:
            mtxt = mtxt.replace(
                '<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />',
                (
                    '<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />\n'
                    '    <uses-permission android:name="android.permission.INTERNET" />\n'
                    '    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />'
                ),
                1,
            )
        if "androidx.core.content.FileProvider" not in mtxt:
            provider_xml = (
                '        <provider\n'
                '            android:name="androidx.core.content.FileProvider"\n'
                '            android:authorities="${applicationId}.fileprovider"\n'
                '            android:exported="false"\n'
                '            android:grantUriPermissions="true">\n'
                '            <meta-data\n'
                '                android:name="android.support.FILE_PROVIDER_PATHS"\n'
                '                android:resource="@xml/update_file_paths" />\n'
                '        </provider>\n\n'
                '    </application>'
            )
            assert "    </application>" in mtxt, "</application> not found in AndroidManifest.xml"
            mtxt = mtxt.replace("    </application>", provider_xml, 1)
        manifest.write_text(mtxt, encoding="utf-8")
        print("[patch] Added INTERNET, REQUEST_INSTALL_PACKAGES & FileProvider to AndroidManifest.xml")

    # 2. Write res/xml/update_file_paths.xml for FileProvider cache-path
    paths_xml = Path("siglus_rs/platform/android/app/src/main/res/xml/update_file_paths.xml")
    paths_xml.parent.mkdir(parents=True, exist_ok=True)
    paths_xml.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<paths>\n'
        '    <cache-path name="updates" path="." />\n'
        '</paths>\n',
        encoding="utf-8",
    )
    print("[patch] Created res/xml/update_file_paths.xml")

    # 2.5 Add id to engines_line TextView in activity_launcher.xml so LauncherActivity can also keep version synced dynamically
    launcher_xml = Path("siglus_rs/platform/android/res/layout/activity_launcher.xml")
    if launcher_xml.exists():
        xtxt = launcher_xml.read_text(encoding="utf-8")
        if "engines_line_tv" not in xtxt and 'android:text="@string/engines_line"' in xtxt:
            xtxt = xtxt.replace(
                'android:text="@string/engines_line"',
                'android:id="@+id/engines_line_tv"\n                android:text="@string/engines_line"',
                1,
            )
            launcher_xml.write_text(xtxt, encoding="utf-8", newline="\n")
            print("[patch] Added @+id/engines_line_tv to activity_launcher.xml")

    # 3. Inject GitHub Releases auto-updater + dynamic version subtitle into LauncherActivity.java
    launcher = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/LauncherActivity.java")
    if launcher.exists():
        ltxt = launcher.read_text(encoding="utf-8")
        if "checkGithubUpdates()" not in ltxt:
            anchor = (
                "        emptyView.setOnClickListener(v -> startImportFlow());\n\n"
                "        refresh();"
            )
            assert anchor in ltxt, "LauncherActivity onCreate refresh() anchor not found"
            ltxt = ltxt.replace(
                anchor,
                anchor + "\n        updateHeaderVersionLabel();\n        checkGithubUpdates();",
                1,
            )

            safe_repo = repo.replace("\\", "").replace('"', "")
            updater_java = f"""
    // ---- Header Version Label & GitHub Releases Self-Updater (V19+) ----
    private static final String GITHUB_UPDATE_REPO = "{safe_repo}";
    private java.io.File pendingInstallApk = null;

    private void updateHeaderVersionLabel() {{
        TextView enginesTv = findViewById(R.id.engines_line_tv);
        if (enginesTv != null) {{
            String ver = getInstalledVersionName().trim();
            if (ver.startsWith("v") || ver.startsWith("V")) ver = ver.substring(1);
            if (!ver.isEmpty()) {{
                enginesTv.setText("SiglusEngine · RealLive · AVG32 · UK2 · v" + ver);
            }}
        }}
    }}

    private String getInstalledVersionName() {{
        try {{
            android.content.pm.PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
            return pi != null && pi.versionName != null ? pi.versionName : "0.0.0";
        }} catch (Throwable t) {{
            return "0.0.0";
        }}
    }}

    private static int[] parseSemver(String raw) {{
        if (raw == null) return new int[] {{ 0, 0, 0 }};
        String s = raw.trim();
        if (s.startsWith("v") || s.startsWith("V")) s = s.substring(1);
        int dash = s.indexOf('-');
        if (dash >= 0) s = s.substring(0, dash);
        String[] parts = s.split("\\\\.");
        int[] out = new int[] {{ 0, 0, 0 }};
        for (int i = 0; i < Math.min(3, parts.length); i++) {{
            try {{
                out[i] = Integer.parseInt(parts[i].replaceAll("[^0-9]", ""));
            }} catch (Throwable ignored) {{}}
        }}
        return out;
    }}

    private static boolean isVersionNewer(String remoteTag, String localVer) {{
        int[] r = parseSemver(remoteTag);
        int[] l = parseSemver(localVer);
        for (int i = 0; i < 3; i++) {{
            if (r[i] != l[i]) return r[i] > l[i];
        }}
        return false;
    }}

    private void checkGithubUpdates() {{
        if (GITHUB_UPDATE_REPO.isEmpty() || !GITHUB_UPDATE_REPO.contains("/")) {{
            return;
        }}
        // Clean up any previously downloaded APK from cache
        try {{
            java.io.File oldApk = new java.io.File(getCacheDir(), "update.apk");
            if (oldApk.exists()) oldApk.delete();
        }} catch (Throwable ignored) {{}}

        final String installedVer = getInstalledVersionName();
        worker.execute(() -> {{
            java.net.HttpURLConnection conn = null;
            try {{
                java.net.URL url = new java.net.URL("https://api.github.com/repos/" + GITHUB_UPDATE_REPO + "/releases/latest");
                conn = (java.net.HttpURLConnection) url.openConnection();
                conn.setRequestMethod("GET");
                conn.setConnectTimeout(6000);
                conn.setReadTimeout(8000);
                conn.setRequestProperty("Accept", "application/vnd.github+json");
                conn.setRequestProperty("User-Agent", "SiglusAndroidUpdater/1.0");
                if (conn.getResponseCode() != 200) return;

                java.io.ByteArrayOutputStream baos = new java.io.ByteArrayOutputStream();
                try (java.io.InputStream in = conn.getInputStream()) {{
                    byte[] buf = new byte[8192];
                    int n;
                    while ((n = in.read(buf)) > 0) baos.write(buf, 0, n);
                }}
                org.json.JSONObject rel = new org.json.JSONObject(baos.toString("UTF-8"));
                String tag = rel.optString("tag_name", "").trim();
                if (tag.isEmpty() || !isVersionNewer(tag, installedVer)) {{
                    return;
                }}

                org.json.JSONArray assets = rel.optJSONArray("assets");
                String apkUrl = null;
                String apkName = "update.apk";
                if (assets != null) {{
                    for (int i = 0; i < assets.length(); i++) {{
                        org.json.JSONObject a = assets.optJSONObject(i);
                        if (a == null) continue;
                        String name = a.optString("name", "");
                        String dl = a.optString("browser_download_url", "");
                        if (name.toLowerCase(java.util.Locale.ROOT).endsWith(".apk") && !dl.isEmpty()) {{
                            apkUrl = dl;
                            apkName = name;
                            break;
                        }}
                    }}
                }}
                if (apkUrl == null) return;

                final String finalTag = tag;
                final String finalUrl = apkUrl;
                final String finalName = apkName;
                runOnUiThread(() -> {{
                    if (isFinishing() || isDestroyed()) return;
                    new AlertDialog.Builder(this)
                            .setTitle("Update Available (" + finalTag + ")")
                            .setMessage("Installed: v" + installedVer + "\\nLatest on GitHub: " + finalTag + "\\n\\nDownload and install " + finalName + " now?")
                            .setPositiveButton("Update Now", (dlg, which) -> downloadAndInstallApk(finalUrl, finalTag))
                            .setNegativeButton("Later", null)
                            .show();
                }});
            }} catch (Throwable ignored) {{
                // Offline or private repo: fail silently
            }} finally {{
                if (conn != null) conn.disconnect();
            }}
        }});
    }}

    private void downloadAndInstallApk(String apkUrl, String tag) {{
        float dp = getResources().getDisplayMetrics().density;
        android.widget.LinearLayout box = new android.widget.LinearLayout(this);
        box.setOrientation(android.widget.LinearLayout.VERTICAL);
        int pad = (int) (24 * dp);
        box.setPadding(pad, pad, pad, pad);

        android.widget.TextView statusTv = new android.widget.TextView(this);
        statusTv.setText("Downloading " + tag + "...");
        box.addView(statusTv);

        android.widget.ProgressBar bar = new android.widget.ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setIndeterminate(true);
        bar.setMax(100);
        android.widget.LinearLayout.LayoutParams lp = new android.widget.LinearLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = (int) (12 * dp);
        box.addView(bar, lp);

        AlertDialog progressDlg = new AlertDialog.Builder(this)
                .setTitle("Updating App")
                .setView(box)
                .setCancelable(false)
                .create();
        progressDlg.show();

        worker.execute(() -> {{
            java.io.File outFile = new java.io.File(getCacheDir(), "update.apk");
            java.net.HttpURLConnection conn = null;
            try {{
                String curUrl = apkUrl;
                for (int hops = 0; hops < 6; hops++) {{
                    java.net.URL u = new java.net.URL(curUrl);
                    conn = (java.net.HttpURLConnection) u.openConnection();
                    conn.setInstanceFollowRedirects(false);
                    conn.setConnectTimeout(10000);
                    conn.setReadTimeout(30000);
                    conn.setRequestProperty("User-Agent", "SiglusAndroidUpdater/1.0");
                    int code = conn.getResponseCode();
                    if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {{
                        String loc = conn.getHeaderField("Location");
                        conn.disconnect();
                        if (loc == null || loc.isEmpty()) throw new RuntimeException("Empty redirect");
                        curUrl = loc;
                        continue;
                    }}
                    if (code != 200) throw new RuntimeException("HTTP " + code);
                    break;
                }}

                long total = conn.getContentLengthLong();
                try (java.io.InputStream in = conn.getInputStream();
                     java.io.FileOutputStream out = new java.io.FileOutputStream(outFile)) {{
                    byte[] buf = new byte[32768];
                    long downloaded = 0;
                    int lastPct = -1;
                    int n;
                    while ((n = in.read(buf)) > 0) {{
                        out.write(buf, 0, n);
                        downloaded += n;
                        if (total > 0) {{
                            int pct = (int) Math.min(100, (downloaded * 100L) / total);
                            if (pct != lastPct) {{
                                lastPct = pct;
                                final int pVal = pct;
                                runOnUiThread(() -> {{
                                    bar.setIndeterminate(false);
                                    bar.setProgress(pVal);
                                    statusTv.setText("Downloading " + tag + "... " + pVal + "%");
                                }});
                            }}
                        }}
                    }}
                }}

                runOnUiThread(() -> {{
                    progressDlg.dismiss();
                    launchApkInstaller(outFile);
                }});
            }} catch (Throwable t) {{
                runOnUiThread(() -> {{
                    progressDlg.dismiss();
                    Toast.makeText(this, "Update download failed: " + t.getMessage(), Toast.LENGTH_LONG).show();
                }});
            }} finally {{
                if (conn != null) conn.disconnect();
            }}
        }});
    }}

    private void launchApkInstaller(java.io.File apkFile) {{
        if (apkFile == null || !apkFile.exists()) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !getPackageManager().canRequestPackageInstalls()) {{
            pendingInstallApk = apkFile;
            new AlertDialog.Builder(this)
                    .setTitle("Allow App Updates")
                    .setMessage("Please enable \\"Allow from this source\\" so the app can install downloaded updates directly.")
                    .setPositiveButton("Open Settings", (d, w) -> {{
                        Intent permIntent = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                Uri.parse("package:" + getPackageName()));
                        startActivity(permIntent);
                    }})
                    .setNegativeButton("Cancel", null)
                    .show();
            return;
        }}
        Uri uri = androidx.core.content.FileProvider.getUriForFile(
                this, getPackageName() + ".fileprovider", apkFile);
        Intent install = new Intent(Intent.ACTION_VIEW);
        install.setDataAndType(uri, "application/vnd.android.package-archive");
        install.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(install);
    }}
"""
            idx = ltxt.rfind("}")
            assert idx != -1
            ltxt = ltxt[:idx] + updater_java + "}\n"

            # Also resume pending install automatically in onResume() after user grants unknown-sources permission
            old_resume = "        if (layoutManager != null) layoutManager.setSpanCount(spanCount());\n        refresh();"
            new_resume = (
                "        if (layoutManager != null) layoutManager.setSpanCount(spanCount());\n"
                "        refresh();\n"
                "        if (pendingInstallApk != null && (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || getPackageManager().canRequestPackageInstalls())) {\n"
                "            java.io.File f = pendingInstallApk;\n"
                "            pendingInstallApk = null;\n"
                "            launchApkInstaller(f);\n"
                "        }"
            )
            assert old_resume in ltxt, "LauncherActivity onResume anchor not found"
            ltxt = ltxt.replace(old_resume, new_resume, 1)

            launcher.write_text(ltxt, encoding="utf-8")
            print(f"[patch] Added GitHub Releases self-updater (repo={safe_repo or '<unset>'}) to LauncherActivity.java")



def patch_soft_keyboard_ime():
    # 1. Prevent keyboard from resizing/squishing Vulkan surface in AndroidManifest.xml
    manifest = Path("siglus_rs/platform/android/app/src/main/AndroidManifest.xml")
    if manifest.exists():
        mtxt = manifest.read_text(encoding="utf-8")
        if "windowSoftInputMode" not in mtxt and 'android:name=".SiglusGameActivity"' in mtxt:
            mtxt = mtxt.replace(
                'android:name=".SiglusGameActivity"',
                'android:name=".SiglusGameActivity"\n            android:windowSoftInputMode="adjustNothing|stateHidden"',
                1,
            )
            manifest.write_text(mtxt, encoding="utf-8")
            print("[patch] Added windowSoftInputMode=adjustNothing to SiglusGameActivity in AndroidManifest.xml")

    # 2. Add JNI wrappers for existing siglus_android_ime_area / text_input / ime_preedit in siglus_jni.cpp
    jni = Path("siglus_rs/platform/android/app/src/main/cpp/siglus_jni.cpp")
    if jni.exists():
        jtxt = jni.read_text(encoding="utf-8")
        if "NativeSiglus_wantsSoftKeyboard" not in jtxt:
            extra_jni = r"""
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chino_siglus_NativeSiglus_wantsSoftKeyboard(JNIEnv*, jclass, jlong handle) {
    if (handle == 0) return JNI_FALSE;
    load_api_or_log();
    using fn_t = int (*)(void*, int*);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_ime_area"));
    if (fn) {
        int rect[4] = {0, 0, 0, 0};
        return fn(reinterpret_cast<void*>(handle), rect) != 0 ? JNI_TRUE : JNI_FALSE;
    }
    return JNI_FALSE;
}

extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_textInput(JNIEnv* env, jclass, jlong handle, jstring text) {
    if (handle == 0 || text == nullptr) return;
    load_api_or_log();
    using fn_t = void (*)(void*, const char*);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_text_input"));
    if (fn) {
        const char* utf = env->GetStringUTFChars(text, nullptr);
        if (utf) {
            fn(reinterpret_cast<void*>(handle), utf);
            env->ReleaseStringUTFChars(text, utf);
        }
    }
}

extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_imePreedit(JNIEnv* env, jclass, jlong handle, jstring text, jint cursorStart, jint cursorEnd) {
    if (handle == 0) return;
    load_api_or_log();
    using fn_t = void (*)(void*, const char*, int, int);
    auto fn = reinterpret_cast<fn_t>(load_symbol("siglus_android_ime_preedit"));
    if (fn) {
        if (text == nullptr) {
            fn(reinterpret_cast<void*>(handle), nullptr, -1, -1);
            return;
        }
        const char* utf = env->GetStringUTFChars(text, nullptr);
        if (utf) {
            fn(reinterpret_cast<void*>(handle), utf, static_cast<int>(cursorStart), static_cast<int>(cursorEnd));
            env->ReleaseStringUTFChars(text, utf);
        }
    }
}
"""
            jtxt = jtxt + "\n" + extra_jni
            jni.write_text(jtxt, encoding="utf-8")
            print("[patch] Added JNI soft-keyboard IME bridges to siglus_jni.cpp")

    # 3. Declare methods in NativeSiglus.java
    ns = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/NativeSiglus.java")
    if ns.exists():
        ntxt = ns.read_text(encoding="utf-8")
        if "wantsSoftKeyboard(" not in ntxt:
            ntxt = ntxt.replace(
                "public static native void destroy(long handle);",
                (
                    "public static native void destroy(long handle);\n"
                    "    public static native boolean wantsSoftKeyboard(long handle);\n"
                    "    public static native void textInput(long handle, String textUtf8);\n"
                    "    public static native void imePreedit(long handle, String textUtf8, int cursorStart, int cursorEnd);"
                ),
                1,
            )
            ns.write_text(ntxt, encoding="utf-8")
            print("[patch] Declared NativeSiglus IME methods in NativeSiglus.java")

    # 4. Wire soft keyboard proxy view & auto show/hide into SiglusGameActivity.java
    act = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/SiglusGameActivity.java")
    if act.exists():
        atxt = act.read_text(encoding="utf-8")
        if "setupSoftKeyboardProxy()" not in atxt:
            assert "        setupReaderOverlay();" in atxt, "setupReaderOverlay anchor not found in SiglusGameActivity.java"
            atxt = atxt.replace(
                "        setupReaderOverlay();",
                "        setupReaderOverlay();\n        setupSoftKeyboardProxy();",
                1,
            )

            assert "        pollReaderOverlay(false);" in atxt, "pollReaderOverlay anchor not found in SiglusGameActivity.java"
            atxt = atxt.replace(
                "        pollReaderOverlay(false);",
                "        pollReaderOverlay(false);\n        pollSoftKeyboard(false);",
                1,
            )

            # Re-open keyboard if user taps an editbox on screen while wantsSoftKeyboard is true
            old_touch_end = "        NativeSiglus.touch(handle, phase, x, y);\n        return true;"
            new_touch_end = (
                "        NativeSiglus.touch(handle, phase, x, y);\n"
                "        if (e.getActionMasked() == MotionEvent.ACTION_UP) {\n"
                "            pollSoftKeyboard(true);\n"
                "        }\n"
                "        return true;"
            )
            if old_touch_end in atxt:
                atxt = atxt.replace(old_touch_end, new_touch_end, 1)

            ime_java = r"""
    // ---- Android Soft Keyboard / IME Bridge (V20) ----
    private View imeProxyView;
    private boolean imeCurrentlyShown = false;
    private int imePollCounter = 0;

    private void sendNativeKeyTap(int code) {
        if (handle != 0) {
            NativeSiglus.keyDown(handle, code);
            NativeSiglus.keyUp(handle, code);
        }
    }

    private boolean handleSoftKeyEvent(android.view.KeyEvent event) {
        if (handle == 0 || event == null) return false;
        int action = event.getAction();
        int keyCode = event.getKeyCode();
        if (action == android.view.KeyEvent.ACTION_MULTIPLE) {
            String chars = event.getCharacters();
            if (chars != null && !chars.isEmpty()) {
                NativeSiglus.textInput(handle, chars);
                return true;
            }
            return false;
        }
        int mapped = 0;
        switch (keyCode) {
            case android.view.KeyEvent.KEYCODE_DEL: mapped = 0x08; break;
            case android.view.KeyEvent.KEYCODE_FORWARD_DEL: mapped = 0x2E; break;
            case android.view.KeyEvent.KEYCODE_ENTER:
            case android.view.KeyEvent.KEYCODE_NUMPAD_ENTER: mapped = 0x0D; break;
            case android.view.KeyEvent.KEYCODE_TAB: mapped = 0x09; break;
            case android.view.KeyEvent.KEYCODE_DPAD_LEFT: mapped = 0x25; break;
            case android.view.KeyEvent.KEYCODE_DPAD_RIGHT: mapped = 0x27; break;
            case android.view.KeyEvent.KEYCODE_MOVE_HOME: mapped = 0x24; break;
            case android.view.KeyEvent.KEYCODE_MOVE_END: mapped = 0x23; break;
            default: break;
        }
        if (mapped != 0) {
            if (action == android.view.KeyEvent.ACTION_DOWN) {
                NativeSiglus.keyDown(handle, mapped);
            } else if (action == android.view.KeyEvent.ACTION_UP) {
                NativeSiglus.keyUp(handle, mapped);
            }
            return true;
        }
        if (action == android.view.KeyEvent.ACTION_DOWN) {
            int uni = event.getUnicodeChar();
            if (uni != 0 && !Character.isISOControl(uni)) {
                NativeSiglus.textInput(handle, new String(Character.toChars(uni)));
                return true;
            }
        }
        return false;
    }

    private void setupSoftKeyboardProxy() {
        android.view.ViewGroup contentRoot = findViewById(android.R.id.content);
        if (contentRoot == null) return;
        imeProxyView = new View(this) {
            @Override
            public boolean onCheckIsTextEditor() {
                return true;
            }

            @Override
            public android.view.inputmethod.InputConnection onCreateInputConnection(android.view.inputmethod.EditorInfo outAttrs) {
                outAttrs.inputType = android.text.InputType.TYPE_CLASS_TEXT
                        | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS;
                outAttrs.imeOptions = android.view.inputmethod.EditorInfo.IME_FLAG_NO_FULLSCREEN
                        | android.view.inputmethod.EditorInfo.IME_ACTION_DONE;
                return new android.view.inputmethod.BaseInputConnection(this, false) {
                    @Override
                    public boolean commitText(CharSequence text, int newCursorPosition) {
                        if (handle != 0) {
                            NativeSiglus.imePreedit(handle, "", -1, -1);
                            if (text != null && text.length() > 0) {
                                NativeSiglus.textInput(handle, text.toString());
                            }
                        }
                        return true;
                    }

                    @Override
                    public boolean setComposingText(CharSequence text, int newCursorPosition) {
                        if (handle != 0) {
                            String s = text != null ? text.toString() : "";
                            NativeSiglus.imePreedit(handle, s, 0, s.length());
                        }
                        return true;
                    }

                    @Override
                    public boolean finishComposingText() {
                        if (handle != 0) {
                            NativeSiglus.imePreedit(handle, "", -1, -1);
                        }
                        return true;
                    }

                    @Override
                    public boolean deleteSurroundingText(int beforeLength, int afterLength) {
                        for (int i = 0; i < beforeLength; i++) {
                            sendNativeKeyTap(0x08);
                        }
                        for (int i = 0; i < afterLength; i++) {
                            sendNativeKeyTap(0x2E);
                        }
                        return true;
                    }

                    @Override
                    public boolean sendKeyEvent(android.view.KeyEvent event) {
                        if (handleSoftKeyEvent(event)) {
                            return true;
                        }
                        return super.sendKeyEvent(event);
                    }
                };
            }

            @Override
            public boolean onKeyDown(int keyCode, android.view.KeyEvent event) {
                if (handleSoftKeyEvent(event)) return true;
                return super.onKeyDown(keyCode, event);
            }

            @Override
            public boolean onKeyUp(int keyCode, android.view.KeyEvent event) {
                if (handleSoftKeyEvent(event)) return true;
                return super.onKeyUp(keyCode, event);
            }
        };
        imeProxyView.setFocusable(true);
        imeProxyView.setFocusableInTouchMode(true);
        imeProxyView.setAlpha(0f);
        contentRoot.addView(imeProxyView, new android.widget.FrameLayout.LayoutParams(1, 1));
    }

    private void pollSoftKeyboard(boolean fromTouch) {
        if (handle == 0 || imeProxyView == null) return;
        imePollCounter++;
        if (!fromTouch && (imePollCounter % 5) != 0) return;
        boolean wants = NativeSiglus.wantsSoftKeyboard(handle);
        if (wants && (!imeCurrentlyShown || fromTouch)) {
            imeCurrentlyShown = true;
            imeProxyView.post(() -> {
                imeProxyView.requestFocus();
                android.view.inputmethod.InputMethodManager imm =
                        (android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
                if (imm != null) {
                    imm.showSoftInput(imeProxyView, android.view.inputmethod.InputMethodManager.SHOW_IMPLICIT);
                }
            });
        } else if (!wants && imeCurrentlyShown) {
            imeCurrentlyShown = false;
            imeProxyView.post(() -> {
                android.view.inputmethod.InputMethodManager imm =
                        (android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
                if (imm != null) {
                    imm.hideSoftInputFromWindow(imeProxyView.getWindowToken(), 0);
                }
                if (surfaceView != null) {
                    surfaceView.requestFocus();
                }
                applyImmersive();
            });
        }
    }
"""
            idx = atxt.rfind("}")
            assert idx != -1
            atxt = atxt[:idx] + ime_java + "}\n"
            act.write_text(atxt, encoding="utf-8")
            print("[patch] Wired Android Soft Keyboard IME bridge into SiglusGameActivity.java")


def patch_capture_gallery_save():
    """V21: Fix in-game camera/capture saving & gallery loading on Android (Gin'iro, Haruka).

    Fixes:
    1. SAVE_CAPTURE_BUFFER_TO_FILE, LOAD_FLAG_FROM_CAPTURE_FILE, and
       CAPTURE_AND_SAVE_BUFFER_TO_PNG now write/read in save_dir (savedata/)
       like Windows SiglusEngine (matching SYSTEM.CHECK_FILE_EXIST_SAVE_DIR
       and OBJECT.CREATE_FROM_CAPTURE_FILE), with fallback to project_dir on reads.
    2. write_rgba_png now encodes .jpg/.jpeg via RGB8, .bmp via top-down BMP,
       and .png / unknown / empty extensions via explicit PNG instead of failing
       silently on Rgba8->JPEG or missing extension.
    3. Invalidates ImageManager cache after writing and before loading capture
       files so overwritten gallery slots refresh immediately.
    4. Normalizes Windows backslashes (\ -> /) in stage.rs resolve_capture_file_path
       and file.rs resolve_text_file_path so subdirectory paths work on Android/Linux.
    5. Parses optional (disp, x, y) arguments in OBJECT.CREATE_FROM_CAPTURE_FILE
       and supports both named and positional flag/str arguments in capture sidecars.
    """
    # --- 1. Patch syscom.rs ---
    syscom_p = Path("siglus_rs/crates/siglus_scene_vm/src/runtime/forms/syscom.rs")
    if syscom_p.exists():
        stxt = syscom_p.read_text(encoding="utf-8")
        if "fn resolve_capture_save_path(" not in stxt:
            # 1a. Patch write_rgba_png to handle jpg/jpeg, bmp, png, and unknown/empty extensions
            old_write = """fn write_rgba_png(path: &Path, img: &RgbaImage) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let Some(buf) = image::RgbaImage::from_raw(img.width, img.height, img.rgba.clone()) else {
        anyhow::bail!("invalid rgba buffer for {}x{} image", img.width, img.height);
    };
    buf.save(path)?;
    mark_game_file_written(path);
    Ok(())
}"""
            new_write = """fn build_capture_file_name(file_name: &str, extension: &str) -> String {
    let mut name = file_name.trim().to_string();
    let ext = extension.trim().trim_start_matches('.');
    if !ext.is_empty()
        && !name
            .to_ascii_lowercase()
            .ends_with(&format!(".{}", ext.to_ascii_lowercase()))
    {
        name.push('.');
        name.push_str(ext);
    }
    name
}

fn resolve_capture_save_path(project_dir: &Path, raw: &str) -> PathBuf {
    let norm = raw.replace('\\\\', "/");
    let trimmed = norm.trim_start_matches("./");
    let p = Path::new(trimmed);
    if p.is_absolute() {
        return p.to_path_buf();
    }
    let lower = trimmed.to_ascii_lowercase();
    if lower.starts_with("savedata/") || lower == "savedata" {
        return project_dir.join(p);
    }
    save_dir(project_dir).join(p)
}

fn write_rgba_png(path: &Path, img: &RgbaImage) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let ext = path
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.to_ascii_lowercase())
        .unwrap_or_default();
    if ext == "bmp" {
        write_rgba_bmp_top_down(path, img)?;
        mark_game_file_written(path);
        return Ok(());
    }
    let Some(buf) = image::RgbaImage::from_raw(img.width, img.height, img.rgba.clone()) else {
        anyhow::bail!("invalid rgba buffer for {}x{} image", img.width, img.height);
    };
    if ext == "jpg" || ext == "jpeg" {
        image::DynamicImage::ImageRgba8(buf)
            .to_rgb8()
            .save_with_format(path, image::ImageFormat::Jpeg)?;
    } else {
        buf.save_with_format(path, image::ImageFormat::Png)?;
    }
    mark_game_file_written(path);
    Ok(())
}"""
            assert old_write in stxt, "write_rgba_png anchor not found in syscom.rs"
            stxt = stxt.replace(old_write, new_write, 1)

            # 1b. Support both named and positional args in capture flag sidecars
            old_sidecar_helpers = """fn named_element(params: &[Value], id: i32) -> Option<Vec<i32>> {
    params.iter().find_map(|v| match v {
        Value::NamedArg { id: nid, value } if *nid == id => match value.as_ref() {
            Value::Element(chain) => Some(chain.clone()),
            _ => None,
        },
        _ => None,
    })
}

fn save_capture_flags_sidecar(ctx: &CommandContext, image_path: &Path, params: &[Value]) {
    let Some(flag_chain) = named_element(params, 2) else {
        return;
    };
    let Some(flag_form) = flag_chain.first().copied() else {
        return;
    };
    let flag_index = named_i64(params, 3, 0).max(0) as usize;
    let flag_cnt = named_i64(params, 4, 0).max(0) as usize;
    let str_chain = named_element(params, 5);
    let str_index = named_i64(params, 6, 0).max(0) as usize;
    let str_cnt = named_i64(params, 7, 0).max(0) as usize;"""
            new_sidecar_helpers = """fn named_element(params: &[Value], id: i32) -> Option<Vec<i32>> {
    params.iter().find_map(|v| match v {
        Value::NamedArg { id: nid, value } if *nid == id => match value.as_ref() {
            Value::Element(chain) => Some(chain.clone()),
            _ => None,
        },
        _ => None,
    })
}

fn capture_param_element(params: &[Value], id: i32) -> Option<Vec<i32>> {
    if let Some(chain) = named_element(params, id) {
        return Some(chain);
    }
    match params.get(id as usize) {
        Some(Value::Element(chain)) => Some(chain.clone()),
        _ => None,
    }
}

fn capture_param_i64(params: &[Value], id: i32, default: i64) -> i64 {
    if let Some(v) = params.iter().find_map(|v| match v {
        Value::NamedArg { id: nid, value } if *nid == id => value.as_i64(),
        _ => None,
    }) {
        return v;
    }
    match params.get(id as usize) {
        Some(Value::NamedArg { .. }) | None => default,
        Some(v) => v.as_i64().unwrap_or(default),
    }
}

fn save_capture_flags_sidecar(ctx: &CommandContext, image_path: &Path, params: &[Value]) {
    let Some(flag_chain) = capture_param_element(params, 2) else {
        return;
    };
    let Some(flag_form) = flag_chain.first().copied() else {
        return;
    };
    let flag_index = capture_param_i64(params, 3, 0).max(0) as usize;
    let flag_cnt = capture_param_i64(params, 4, 0).max(0) as usize;
    let str_chain = capture_param_element(params, 5);
    let str_index = capture_param_i64(params, 6, 0).max(0) as usize;
    let str_cnt = capture_param_i64(params, 7, 0).max(0) as usize;"""
            assert old_sidecar_helpers in stxt, "save_capture_flags_sidecar anchor not found in syscom.rs"
            stxt = stxt.replace(old_sidecar_helpers, new_sidecar_helpers, 1)

            old_load_sidecar = """    if let Some(flag_chain) = named_element(params, 2)
        && let Some(flag_form) = flag_chain.first().copied()
    {
        let flag_index = named_i64(params, 3, 0).max(0) as usize;
        let flag_cnt = named_i64(params, 4, 0).max(0) as usize;"""
            new_load_sidecar = """    if let Some(flag_chain) = capture_param_element(params, 2)
        && let Some(flag_form) = flag_chain.first().copied()
    {
        let flag_index = capture_param_i64(params, 3, 0).max(0) as usize;
        let flag_cnt = capture_param_i64(params, 4, 0).max(0) as usize;"""
            assert old_load_sidecar in stxt, "load_capture_flags_sidecar flag anchor not found in syscom.rs"
            stxt = stxt.replace(old_load_sidecar, new_load_sidecar, 1)

            old_load_str = """    if let Some(str_chain) = named_element(params, 5)
        && let Some(str_form) = str_chain.first().copied()
    {
        let str_index = named_i64(params, 6, 0).max(0) as usize;
        let str_cnt = named_i64(params, 7, 0).max(0) as usize;"""
            new_load_str = """    if let Some(str_chain) = capture_param_element(params, 5)
        && let Some(str_form) = str_chain.first().copied()
    {
        let str_index = capture_param_i64(params, 6, 0).max(0) as usize;
        let str_cnt = capture_param_i64(params, 7, 0).max(0) as usize;"""
            assert old_load_str in stxt, "load_capture_flags_sidecar str anchor not found in syscom.rs"
            stxt = stxt.replace(old_load_str, new_load_str, 1)

            # 1c. Patch SAVE_CAPTURE_BUFFER_TO_FILE, LOAD_FLAG_FROM_CAPTURE_FILE, CAPTURE_AND_SAVE_BUFFER_TO_PNG
            old_ops = """        SAVE_CAPTURE_BUFFER_TO_FILE => {
            let file_name = params.first().and_then(|v| v.as_str()).unwrap_or("");
            let extension = params.get(1).and_then(|v| v.as_str()).unwrap_or("");
            let mut name = file_name.to_string();
            if !extension.is_empty()
                && !name
                    .to_ascii_lowercase()
                    .ends_with(&format!(".{}", extension.to_ascii_lowercase()))
            {
                name.push('.');
                name.push_str(extension);
            }
            let path = join_game_path(&ctx.project_dir, &name);
            if ctx.globals.syscom.capture_buffer.is_none() {
                let mut img = ctx.capture_frame_rgba()?;
                if let Some((w, h)) = ctx.globals.syscom.capture_size {
                    img = resize_rgba(&img, w, h);
                }
                ctx.globals.syscom.capture_buffer = Some(img);
            }
            if let Some(img) = ctx.globals.syscom.capture_buffer.as_ref() {
                write_rgba_png(&path, img);
                save_capture_flags_sidecar(ctx, &path, params);
                ctx.push(Value::Int(1));
            } else {
                ctx.push(Value::Int(0));
            }
            return Ok(true);
        }
        LOAD_FLAG_FROM_CAPTURE_FILE => {
            let file_name = params.first().and_then(|v| v.as_str()).unwrap_or("");
            let extension = params.get(1).and_then(|v| v.as_str()).unwrap_or("");
            let mut name = file_name.to_string();
            if !extension.is_empty()
                && !name
                    .to_ascii_lowercase()
                    .ends_with(&format!(".{}", extension.to_ascii_lowercase()))
            {
                name.push('.');
                name.push_str(extension);
            }
            let path = join_game_path(&ctx.project_dir, &name);
            let ok = load_capture_flags_sidecar(ctx, &path, params);
            ctx.push(Value::Int(if ok { 1 } else { 0 }));
            return Ok(true);
        }
        CAPTURE_AND_SAVE_BUFFER_TO_PNG => {
            let file_name = params.get(2).and_then(|v| v.as_str()).unwrap_or("");
            let path = join_game_path(&ctx.project_dir, file_name);
            let mut img = ctx.capture_frame_rgba()?;
            if let Some((w, h)) = ctx.globals.syscom.capture_size {
                img = resize_rgba(&img, w, h);
            }
            write_rgba_png(&path, &img);
        }"""
            new_ops = """        SAVE_CAPTURE_BUFFER_TO_FILE => {
            let file_name = params.first().and_then(|v| v.as_str()).unwrap_or("");
            let extension = params.get(1).and_then(|v| v.as_str()).unwrap_or("");
            let name = build_capture_file_name(file_name, extension);
            let path = resolve_capture_save_path(&ctx.project_dir, &name);
            if ctx.globals.syscom.capture_buffer.is_none() {
                let mut img = ctx.capture_frame_rgba()?;
                if let Some((w, h)) = ctx.globals.syscom.capture_size {
                    img = resize_rgba(&img, w, h);
                }
                ctx.globals.syscom.capture_buffer = Some(img);
            }
            if let Some(img) = ctx.globals.syscom.capture_buffer.clone() {
                match write_rgba_png_opaque(&path, &img) {
                    Ok(()) => {
                        ctx.images.invalidate_file(&path);
                        save_capture_flags_sidecar(ctx, &path, params);
                        ctx.push(Value::Int(1));
                    }
                    Err(err) => {
                        log::error!(
                            "SYSCOM.SAVE_CAPTURE_BUFFER_TO_FILE failed to write {}: {err:#}",
                            path.display()
                        );
                        ctx.push(Value::Int(0));
                    }
                }
            } else {
                ctx.push(Value::Int(0));
            }
            return Ok(true);
        }
        LOAD_FLAG_FROM_CAPTURE_FILE => {
            let file_name = params.first().and_then(|v| v.as_str()).unwrap_or("");
            let extension = params.get(1).and_then(|v| v.as_str()).unwrap_or("");
            let name = build_capture_file_name(file_name, extension);
            let save_path = resolve_capture_save_path(&ctx.project_dir, &name);
            let mut ok = load_capture_flags_sidecar(ctx, &save_path, params);
            if !ok {
                let fallback_path = join_game_path(&ctx.project_dir, &name);
                if fallback_path != save_path {
                    ok = load_capture_flags_sidecar(ctx, &fallback_path, params);
                }
            }
            ctx.push(Value::Int(if ok { 1 } else { 0 }));
            return Ok(true);
        }
        CAPTURE_AND_SAVE_BUFFER_TO_PNG => {
            let w_arg = p_i64(params, 0);
            let h_arg = p_i64(params, 1);
            let file_name = params.get(2).and_then(|v| v.as_str()).unwrap_or("");
            let name = if Path::new(&file_name.replace('\\\\', "/")).extension().is_none()
                && !file_name.trim().is_empty()
            {
                build_capture_file_name(file_name, "png")
            } else {
                file_name.trim().to_string()
            };
            let path = resolve_capture_save_path(&ctx.project_dir, &name);
            let mut img = ctx.capture_frame_rgba()?;
            let target_size = if w_arg > 0 && h_arg > 0 {
                Some((w_arg as u32, h_arg as u32))
            } else {
                ctx.globals.syscom.capture_size
            };
            if let Some((w, h)) = target_size {
                img = resize_rgba(&img, w, h);
            }
            if let Err(err) = write_rgba_png_opaque(&path, &img) {
                log::error!(
                    "SYSCOM.CAPTURE_AND_SAVE_BUFFER_TO_PNG failed to write {}: {err:#}",
                    path.display()
                );
            } else {
                ctx.images.invalidate_file(&path);
            }
        }"""
            assert old_ops in stxt, "capture ops anchor not found in syscom.rs"
            stxt = stxt.replace(old_ops, new_ops, 1)
            syscom_p.write_text(stxt, encoding="utf-8")
            print("[patch] Fixed capture saving (save_dir, JPEG/BMP/PNG encoding, cache invalidation) in syscom.rs")

    # --- 2. Patch stage.rs ---
    stage_p = Path("siglus_rs/crates/siglus_scene_vm/src/runtime/forms/stage.rs")
    if stage_p.exists():
        stgt = stage_p.read_text(encoding="utf-8")
        if "let norm_raw = raw.replace('\\\\', \"/\");" not in stgt:
            old_resolve = """pub(crate) fn resolve_capture_file_path(
    project_dir: &Path,
    append_dir: &str,
    raw: &str,
) -> Option<PathBuf> {
    let raw_path = Path::new(raw);
    let mut candidates = Vec::new();
    if raw_path.is_absolute() {
        candidates.push(raw_path.to_path_buf());
    } else {
        candidates.push(project_dir.join(raw_path));
        candidates.push(project_dir.join("savedata").join(raw_path));
        candidates.push(project_dir.join("save").join(raw_path));
        candidates.push(project_dir.join("dat").join(raw_path));
        if !append_dir.is_empty() {
            let append = Path::new(append_dir);
            if append.is_absolute() {
                candidates.push(append.join(raw_path));
            } else {
                candidates.push(project_dir.join(append).join(raw_path));
            }
        }
    }"""
            new_resolve = """pub(crate) fn resolve_capture_file_path(
    project_dir: &Path,
    append_dir: &str,
    raw: &str,
) -> Option<PathBuf> {
    let norm_raw = raw.replace('\\\\', "/");
    let raw_path = Path::new(norm_raw.trim_start_matches("./"));
    let mut candidates = Vec::new();
    if raw_path.is_absolute() {
        candidates.push(raw_path.to_path_buf());
    } else {
        candidates.push(crate::original_save::save_dir(project_dir).join(raw_path));
        candidates.push(project_dir.join(raw_path));
        candidates.push(project_dir.join("savedata").join(raw_path));
        candidates.push(project_dir.join("save").join(raw_path));
        candidates.push(project_dir.join("dat").join(raw_path));
        if !append_dir.is_empty() {
            let norm_append = append_dir.replace('\\\\', "/");
            let append = Path::new(&norm_append);
            if append.is_absolute() {
                candidates.push(append.join(raw_path));
            } else {
                candidates.push(project_dir.join(append).join(raw_path));
            }
        }
    }"""
            assert old_resolve in stgt, "resolve_capture_file_path anchor not found in stage.rs"
            stgt = stgt.replace(old_resolve, new_resolve, 1)

            old_create = """        obj.movie.reset();
        obj.init_param_like();
        let img_id = if let Some(path) = path_opt {
            match ctx.images.load_file(&path, 0) {"""
            new_create = """        obj.movie.reset();
        obj.init_param_like();
        let (disp_i, cap_pos) = parse_thumb_object_create_params(al_id, &pos);
        obj.set_int_prop(&ctx.ids, ctx.ids.obj_disp, if disp_i != 0 { 1 } else { 0 });
        if let Some((x, y)) = cap_pos {
            if ctx.ids.obj_x != 0 {
                obj.set_int_prop(&ctx.ids, ctx.ids.obj_x, x);
            }
            if ctx.ids.obj_y != 0 {
                obj.set_int_prop(&ctx.ids, ctx.ids.obj_y, y);
            }
        }
        let img_id = if let Some(path) = path_opt {
            ctx.images.invalidate_file(&path);
            match ctx.images.load_file(&path, 0) {"""
            assert old_create in stgt, "OBJECT_CREATE_FROM_CAPTURE_FILE anchor not found in stage.rs"
            stgt = stgt.replace(old_create, new_create, 1)
            stage_p.write_text(stgt, encoding="utf-8")
            print("[patch] Fixed capture file path normalization, disp/xy args, and cache invalidation in stage.rs")

    # --- 3. Patch file.rs ---
    file_p = Path("siglus_rs/crates/siglus_scene_vm/src/runtime/forms/file.rs")
    if file_p.exists():
        ftxt = file_p.read_text(encoding="utf-8")
        if "let norm_raw = raw.replace('\\\\', \"/\");" not in ftxt:
            old_file_resolve = """fn resolve_text_file_path(project_dir: &Path, append_dir: &str, raw: &str) -> Option<PathBuf> {
    let raw_path = Path::new(raw);"""
            new_file_resolve = """fn resolve_text_file_path(project_dir: &Path, append_dir: &str, raw: &str) -> Option<PathBuf> {
    let norm_raw = raw.replace('\\\\', "/");
    let raw_path = Path::new(norm_raw.trim_start_matches("./"));"""
            if old_file_resolve in ftxt:
                ftxt = ftxt.replace(old_file_resolve, new_file_resolve, 1)
                file_p.write_text(ftxt, encoding="utf-8")
                print("[patch] Normalized Windows backslashes in file.rs resolve_text_file_path")



if __name__ == "__main__":
    patch_gradle()
    patch_android_build_speed()
    patch_wgpu_android_limits()
    patch_android_last_error()
    patch_orientation_blur_and_reader_menu()
    patch_background_pause()
    patch_reader_overlay_rust()
    patch_blurred_backdrop()
    patch_github_self_updater()
    patch_soft_keyboard_ime()
    patch_capture_gallery_save()
