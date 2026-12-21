#!/usr/bin/env python3
"""Applies Android compatibility, diagnostic, orientation, background-pause, and blurred-backdrop patches to cloned xmoezzz/siglus_rs."""

import os
import re
from pathlib import Path


def patch_gradle():
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER", "1"))
    ver_code = 1400 + run_num
    ver_name = f"14.0.{run_num}"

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

    # 3. SiglusHost::set_host_paused in host.rs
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

"""
            txt = txt.replace(anchor, addition + anchor, 1)
            host_rs.write_text(txt, encoding="utf-8")
            print("[patch] Added SiglusHost::set_host_paused() to host.rs")

    # 4. siglus_android_set_paused FFI export in android_host.rs
    ahost = Path("siglus_rs/crates/siglus_scene_vm/src/android_host.rs")
    if ahost.exists():
        txt = ahost.read_text(encoding="utf-8")
        if "siglus_android_set_paused" not in txt:
            addition = """
#[unsafe(no_mangle)]
pub unsafe extern "C" fn siglus_android_set_paused(handle: *mut c_void, paused: i32) {
    if handle.is_null() {
        return;
    }
    let host = unsafe { &mut *(handle as *mut SiglusHost) };
    host.set_host_paused(paused != 0);
}
"""
            txt = txt + "\n" + addition
            ahost.write_text(txt, encoding="utf-8")
            print("[patch] Exported siglus_android_set_paused() in android_host.rs")

    # 5. NativeSiglus.setPaused in siglus_jni.cpp & NativeSiglus.java
    jni = Path("siglus_rs/platform/android/app/src/main/cpp/siglus_jni.cpp")
    if jni.exists():
        txt = jni.read_text(encoding="utf-8")
        if "NativeSiglus_setPaused" not in txt:
            extra_jni = r"""
extern "C" JNIEXPORT void JNICALL
Java_com_chino_siglus_NativeSiglus_setPaused(JNIEnv*, jclass, jlong handle, jboolean paused) {
    if (handle == 0) return;
    load_api_or_log();
    using set_paused_fn_t = void (*)(void*, int);
    auto fn = reinterpret_cast<set_paused_fn_t>(load_symbol("siglus_android_set_paused"));
    if (fn) {
        fn(reinterpret_cast<void*>(handle), paused ? 1 : 0);
    }
}
"""
            txt = txt + "\n" + extra_jni
            jni.write_text(txt, encoding="utf-8")
            print("[patch] Added NativeSiglus.setPaused() to siglus_jni.cpp")

    ns = Path("siglus_rs/platform/android/app/src/main/java/com/chino/siglus/NativeSiglus.java")
    if ns.exists():
        txt = ns.read_text(encoding="utf-8")
        if "setPaused(" not in txt:
            txt = txt.replace(
                "public static native void destroy(long handle);",
                "public static native void destroy(long handle);\n    public static native void setPaused(long handle, boolean paused);",
                1,
            )
            ns.write_text(txt, encoding="utf-8")
            print("[patch] Declared NativeSiglus.setPaused() in NativeSiglus.java")

    # 6. Pause/resume hooks in SiglusGameActivity.java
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
            act.write_text(txt, encoding="utf-8")
            print("[patch] Hooked audio/VM pause & resume into SiglusGameActivity lifecycle")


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

    # 6. Append BackdropBlur implementation & Renderer helper methods
    backdrop_impl = r"""
#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct BackdropBlurUniform {
    uv_scale: [f32; 2],
    uv_offset: [f32; 2],
    viewport_uv: [f32; 4],
    blur_radius: [f32; 2],
    dim_and_pad: [f32; 2],
}

const BACKDROP_BLUR_WGSL: &str = r#"
struct BackdropUniform {
    uv_scale: vec2<f32>,
    uv_offset: vec2<f32>,
    viewport_uv: vec4<f32>,
    blur_radius: vec2<f32>,
    dim_and_pad: vec2<f32>,
};

@group(0) @binding(0) var bg_tex: texture_2d<f32>;
@group(0) @binding(1) var bg_samp: sampler;
@group(0) @binding(2) var<uniform> u: BackdropUniform;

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

fn sample_clamped(uv: vec2<f32>) -> vec3<f32> {
    let c = clamp(uv, vec2<f32>(0.002, 0.002), vec2<f32>(0.998, 0.998));
    return textureSampleLevel(bg_tex, bg_samp, c, 0.0).rgb;
}

@fragment
fn fs_main(in: VsOut) -> @location(0) vec4<f32> {
    if (in.uv.x >= u.viewport_uv.x && in.uv.x <= u.viewport_uv.z &&
        in.uv.y >= u.viewport_uv.y && in.uv.y <= u.viewport_uv.w) {
        return vec4<f32>(0.0, 0.0, 0.0, 1.0);
    }

    let base_uv = in.uv * u.uv_scale + u.uv_offset;
    let r = u.blur_radius;
    let d = 0.70710678;

    var col = sample_clamped(base_uv) * 0.16;

    // Inner ring (8 taps)
    let r1 = r * 0.48;
    col += sample_clamped(base_uv + vec2<f32>( r1.x, 0.0)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>(-r1.x, 0.0)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>( 0.0,  r1.y)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>( 0.0, -r1.y)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>( r1.x * d,  r1.y * d)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>(-r1.x * d,  r1.y * d)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>( r1.x * d, -r1.y * d)) * 0.065;
    col += sample_clamped(base_uv + vec2<f32>(-r1.x * d, -r1.y * d)) * 0.065;

    // Outer ring (8 taps)
    col += sample_clamped(base_uv + vec2<f32>( r.x, 0.0)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>(-r.x, 0.0)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>( 0.0,  r.y)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>( 0.0, -r.y)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>( r.x * d,  r.y * d)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>(-r.x * d,  r.y * d)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>( r.x * d, -r.y * d)) * 0.04;
    col += sample_clamped(base_uv + vec2<f32>(-r.x * d, -r.y * d)) * 0.04;

    return vec4<f32>(col * u.dim_and_pad.x, 1.0);
}
"#;

#[derive(Debug)]
struct BackdropBlur {
    bind_group_layout: wgpu::BindGroupLayout,
    pipeline: wgpu::RenderPipeline,
    uniform_buf: wgpu::Buffer,
    format: wgpu::TextureFormat,
}

impl BackdropBlur {
    fn new(device: &wgpu::Device, format: wgpu::TextureFormat) -> Self {
        let bind_group_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("siglus-backdrop-blur-bgl"),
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
                            std::mem::size_of::<BackdropBlurUniform>() as u64,
                        ),
                    },
                    count: None,
                },
            ],
        });
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("siglus-backdrop-blur-shader"),
            source: wgpu::ShaderSource::Wgsl(BACKDROP_BLUR_WGSL.into()),
        });
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("siglus-backdrop-blur-pl"),
            bind_group_layouts: &[Some(&bind_group_layout)],
            immediate_size: 0,
        });
        let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            cache: None,
            label: Some("siglus-backdrop-blur-pipeline"),
            layout: Some(&pipeline_layout),
            vertex: wgpu::VertexState {
                module: &shader,
                entry_point: Some("vs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                buffers: &[],
            },
            fragment: Some(wgpu::FragmentState {
                module: &shader,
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
        let uniform_buf = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("siglus-backdrop-blur-ubuf"),
            size: std::mem::size_of::<BackdropBlurUniform>() as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        Self {
            bind_group_layout,
            pipeline,
            uniform_buf,
            format,
        }
    }
}

impl Renderer {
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

        let (src_view, src_sampler, tw, th) = if let Some(key) = self.last_bg_image_key {
            if let Some(tex) = self.textures.get(&key) {
                (&tex.view, &tex.sampler, tex.width.max(1), tex.height.max(1))
            } else if let Some(ft) = fallback_target {
                let rt = self.backdrop_target_ref(ft);
                (&rt.view, &rt.sampler, rt.width.max(1), rt.height.max(1))
            } else {
                return false;
            }
        } else if let Some(ft) = fallback_target {
            let rt = self.backdrop_target_ref(ft);
            (&rt.view, &rt.sampler, rt.width.max(1), rt.height.max(1))
        } else {
            return false;
        };

        let blur = self.backdrop_blur.as_ref().unwrap();
        let surf_aspect = sw as f32 / sh as f32;
        let tex_aspect = tw as f32 / th as f32;
        let (uv_scale, uv_offset) = if surf_aspect < tex_aspect {
            let sx = surf_aspect / tex_aspect;
            ([sx, 1.0], [(1.0 - sx) * 0.5, 0.0])
        } else {
            let sy = tex_aspect / surf_aspect;
            ([1.0, sy], [0.0, (1.0 - sy) * 0.5])
        };

        let uniform = BackdropBlurUniform {
            uv_scale,
            uv_offset,
            viewport_uv: [
                vp.x as f32 / sw as f32,
                vp.y as f32 / sh as f32,
                (vp.x + vp.w) as f32 / sw as f32,
                (vp.y + vp.h) as f32 / sh as f32,
            ],
            blur_radius: [0.024, 0.024 * tex_aspect],
            dim_and_pad: [0.52, 0.0],
        };
        self.queue
            .write_buffer(&blur.uniform_buf, 0, bytemuck::bytes_of(&uniform));

        let bind_group = self.device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("siglus-backdrop-blur-bg"),
            layout: &blur.bind_group_layout,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(src_view),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::Sampler(src_sampler),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: blur.uniform_buf.as_entire_binding(),
                },
            ],
        });

        let mut rp = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            multiview_mask: None,
            label: Some("siglus-backdrop-blur-pass"),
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
        rp.set_pipeline(&blur.pipeline);
        rp.set_bind_group(0, &bind_group, &[]);
        rp.draw(0..3, 0..1);
        true
    }
}
"""
    txt = txt + "\n" + backdrop_impl
    rmod.write_text(txt, encoding="utf-8")
    print("[patch] Added blurred VN background letterbox backdrop to render/mod.rs")


if __name__ == "__main__":
    patch_gradle()
    patch_wgpu_android_limits()
    patch_android_last_error()
    patch_orientation_picker()
    patch_background_pause()
    patch_blurred_backdrop()
