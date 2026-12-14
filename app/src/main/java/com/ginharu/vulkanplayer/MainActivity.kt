package com.ginharu.vulkanplayer

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var vulkanView: VulkanSurfaceView
    private lateinit var hudOverlay: View
    private lateinit var vulkanStatusText: TextView
    private lateinit var gameStatusText: TextView
    private lateinit var selectFolderButton: Button
    private lateinit var bruteForceButton: Button

    private val workerExecutor = Executors.newSingleThreadExecutor()
    private var selectedTreeUri: Uri? = null
    private var lastReport: SiglusDirectoryReport? = null

    private val folderPicker = registerForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            runCatching { contentResolver.takePersistableUriPermission(uri, flags) }
            selectedTreeUri = uri
            inspectSelectedGameFolder(uri)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        applyEdgeToEdgeFullscreen()
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        vulkanView = findViewById(R.id.vulkanSurfaceView)
        hudOverlay = findViewById(R.id.hudOverlay)
        vulkanStatusText = findViewById(R.id.vulkanStatusText)
        gameStatusText = findViewById(R.id.gameStatusText)
        selectFolderButton = findViewById(R.id.selectFolderButton)
        bruteForceButton = findViewById(R.id.bruteForceKeyButton)

        // Keep HUD text clear of the punch-hole camera cutout while Vulkan renders full edge-to-edge
        val basePadH = (16 * resources.displayMetrics.density).toInt()
        val basePadV = (14 * resources.displayMetrics.density).toInt()
        ViewCompat.setOnApplyWindowInsetsListener(hudOverlay) { v, insets ->
            val cutout = insets.getInsets(WindowInsetsCompat.Type.displayCutout())
            v.setPadding(
                basePadH + cutout.left,
                basePadV,
                basePadH + cutout.right,
                basePadV + cutout.bottom
            )
            insets
        }

        val appVersion = runCatching {
            @Suppress("DEPRECATION")
            packageManager.getPackageInfo(packageName, 0).versionName ?: "5.0"
        }.getOrDefault("5.0")

        vulkanView.onVulkanReady = { ok, info ->
            runOnUiThread {
                vulkanStatusText.text = if (ok) {
                    "v$appVersion | Vulkan Active: $info"
                } else {
                    "v$appVersion | Vulkan Init Failed: $info"
                }
            }
        }

        selectFolderButton.setOnClickListener {
            folderPicker.launch(null)
        }

        bruteForceButton.setOnClickListener {
            runKeyBruteForce()
        }
    }

    override fun onResume() {
        super.onResume()
        hideSystemBars()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) {
            hideSystemBars()
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        workerExecutor.shutdownNow()
    }

    private fun applyEdgeToEdgeFullscreen() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.attributes.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.attributes.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        hideSystemBars()
    }

    private fun hideSystemBars() {
        val controller = WindowInsetsControllerCompat(window, window.decorView)
        controller.systemBarsBehavior =
            WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller.hide(WindowInsetsCompat.Type.systemBars())
    }

    private fun inspectSelectedGameFolder(uri: Uri) {
        val report = SiglusAssetValidator.inspectDirectory(this, uri)
        lastReport = report
        if (report == null) {
            gameStatusText.text = "Unable to read selected directory."
            bruteForceButton.isEnabled = false
            return
        }

        val encMode = report.keyConfig?.stringEncryption ?: "xor"
        val keyState = when {
            report.keyConfig?.keyBytes != null -> "16-byte key loaded"
            report.hasKeyToml -> "key.toml found (invalid/empty key)"
            else -> "not provided (tap Brute-Force Key)"
        }

        val nativeAck = VulkanNativeBridge.nativeNotifyGameConfig(
            gameTitle = report.folderName,
            hasKeyToml = report.hasKeyToml,
            encryptionMode = encMode
        )

        bruteForceButton.isEnabled = report.hasGameexeDat

        val statusSummary = buildString {
            appendLine("Folder: ${report.folderName}")
            appendLine("Gameexe.dat: ${if (report.hasGameexeDat) "Found" else "Missing"} | Scene.pck: ${if (report.hasScenePck) "Found" else "Missing"}")
            appendLine("key.toml: $keyState | String encryption: $encMode")
            appendLine("Asset folders: ${if (report.foundSubdirs.isEmpty()) "None detected" else report.foundSubdirs.joinToString(", ")}")
            append(if (report.isReadyForRuntime) "Status: Ready ($nativeAck)" else "Status: Missing required SiglusEngine data files.")
        }
        gameStatusText.text = statusSummary
    }

    private fun runKeyBruteForce() {
        val treeUri = selectedTreeUri ?: return
        val gameexeUri = lastReport?.gameexeUri ?: return

        bruteForceButton.isEnabled = false
        gameStatusText.text = "Running native C++ 16-byte key brute-force on Gameexe.dat..."

        workerExecutor.execute {
            val bytes = runCatching {
                contentResolver.openInputStream(gameexeUri)?.use { it.readBytes() }
            }.getOrNull()

            if (bytes == null || bytes.isEmpty()) {
                runOnUiThread {
                    gameStatusText.text = "Failed to read Gameexe.dat from selected directory."
                    bruteForceButton.isEnabled = true
                }
                return@execute
            }

            val exeBytes = lastReport?.exeUri?.let { exeUri ->
                runCatching {
                    contentResolver.openInputStream(exeUri)?.use { stream ->
                        val data = stream.readBytes()
                        if (data.size <= 32 * 1024 * 1024) data else null
                    }
                }.getOrNull()
            }
            val rawResult = VulkanNativeBridge.nativeBruteForceGameexeKey(bytes, exeBytes)
            val parts = rawResult.split("|", limit = 3)
            val tag = parts.getOrNull(0) ?: "ERR"
            val hexCsv = parts.getOrNull(1) ?: ""
            val detail = parts.getOrNull(2) ?: rawResult

            var savedMsg = ""
            if (tag == "OK" && hexCsv.isNotBlank()) {
                val tokens = hexCsv.split(",").filter { it.isNotBlank() }
                if (tokens.size == 16) {
                    val toml = KeyTomlParser.formatKeyToml(tokens, "xor")
                    val wrote = SiglusAssetValidator.writeKeyToml(this, treeUri, toml)
                    savedMsg = if (wrote) {
                        "\nSaved key.toml to ${lastReport?.folderName}."
                    } else {
                        "\nCould not write key.toml (check folder write permission)."
                    }
                }
            }

            runOnUiThread {
                gameStatusText.text = buildString {
                    appendLine("Key Recovery [$tag]: $detail")
                    if (hexCsv.isNotBlank()) {
                        append("Key: $hexCsv")
                    }
                    append(savedMsg)
                }
                bruteForceButton.isEnabled = true
            }
        }
    }
}
