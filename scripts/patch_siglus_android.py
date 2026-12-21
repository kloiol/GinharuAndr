#!/usr/bin/env python3
"""Applies Android compatibility, diagnostic, and orientation-picker patches to cloned xmoezzz/siglus_rs."""

import os
import re
from pathlib import Path


def patch_gradle():
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER", "1"))
    ver_code = 1200 + run_num
    ver_name = f"12.0.{run_num}"

    settings = Path("siglus_rs/platform/android/settings.gradle.kts")
    if settings.exists():
        txt = settings.read_text(encoding="utf-8")
        mirror = 'maven { url = uri("https://maven-central.storage-download.googleapis.com/maven2") }'
        if mirror not in txt:
            txt = txt.replace("mavenCentral()", mirror + "\n        mavenCentral()")
            settings.write_text(txt, encoding="utf-8")
            print("[patch] Injected Google Maven Central mirror into settings.gradle.kts")

    app_gradle = Path("siglus_rs/platform/android/app/build.gradle.kts")
    if app_gradle.exists():
        txt = app_gradle.read_text(encoding="utf-8")
        txt = re.sub(r"versionCode\s*=\s*\d+", f"versionCode = {ver_code}", txt, count=1)
        txt = re.sub(r'versionName\s*=\s*"[^"]*"', f'versionName = "{ver_name}"', txt, count=1)
        app_gradle.write_text(txt, encoding="utf-8")
        print(f"[patch] Patched app/build.gradle.kts -> versionCode={ver_code}, versionName={ver_name}")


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


def patch_orientation_picker():
    # 1. AndroidManifest.xml: allow runtime orientation selection without landscape flash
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

    # 2. LauncherActivity.java: add Orientation option in long-press menu & pass via Intent
    launcher = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/LauncherActivity.java")
    if launcher.exists():
        txt = launcher.read_text(encoding="utf-8")
        if "siglus_orientation_prefs" not in txt:
            old_siglus_launch = (
                "                LaunchConfig.write(this, e.rootPath);\n"
                "                startActivity(new Intent(this, SiglusGameActivity.class));"
            )
            new_siglus_launch = (
                "                LaunchConfig.write(this, e.rootPath);\n"
                "                Intent siglusIntent = new Intent(this, SiglusGameActivity.class);\n"
                '                siglusIntent.putExtra("screen_orientation", getOrientation(e.id));\n'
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
                '                    } else if (action.startsWith("Text Encoding")) {\n'
                '                        chooseNls(e);\n'
                '                    } else {\n'
                '                        confirmRemove(e);\n'
                '                    }\n'
                '                })'
            )
            assert old_menu in txt, "Expected long-press menu snippet not found"
            txt = txt.replace(old_menu, new_menu, 1)

            orient_helpers = """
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
"""
            idx = txt.rfind("}")
            assert idx != -1
            txt = txt[:idx] + orient_helpers + "}\n"
            launcher.write_text(txt, encoding="utf-8")
            print("[patch] Added per-game Orientation picker to LauncherActivity.java")

    # 3. SiglusGameActivity.java & FramebufferGameActivity.java: apply requested orientation in onCreate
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


if __name__ == "__main__":
    patch_gradle()
    patch_wgpu_android_limits()
    patch_android_last_error()
    patch_orientation_picker()
