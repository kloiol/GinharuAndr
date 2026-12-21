#!/usr/bin/env python3
"""Applies Android compatibility & diagnostic patches to cloned xmoezzz/siglus_rs."""

import os
import re
from pathlib import Path


def patch_gradle():
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER", "1"))
    ver_code = 1100 + run_num
    ver_name = f"11.0.{run_num}"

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


if __name__ == "__main__":
    patch_gradle()
    patch_wgpu_android_limits()
    patch_android_last_error()
