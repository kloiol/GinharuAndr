package com.ginharu.vulkanplayer

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {

    private lateinit var vulkanView: VulkanSurfaceView
    private lateinit var vulkanStatusText: TextView
    private lateinit var gameStatusText: TextView
    private lateinit var selectFolderButton: Button

    private val folderPicker = registerForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION
            runCatching { contentResolver.takePersistableUriPermission(uri, flags) }
            inspectSelectedGameFolder(uri)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        vulkanView = findViewById(R.id.vulkanSurfaceView)
        vulkanStatusText = findViewById(R.id.vulkanStatusText)
        gameStatusText = findViewById(R.id.gameStatusText)
        selectFolderButton = findViewById(R.id.selectFolderButton)

        vulkanView.onVulkanReady = { ok, info ->
            runOnUiThread {
                vulkanStatusText.text = if (ok) {
                    "Vulkan Active: $info"
                } else {
                    "Vulkan Init Failed: $info"
                }
            }
        }

        selectFolderButton.setOnClickListener {
            folderPicker.launch(null)
        }
    }

    private fun inspectSelectedGameFolder(uri: Uri) {
        val report = SiglusAssetValidator.inspectDirectory(this, uri)
        if (report == null) {
            gameStatusText.text = "Unable to read selected directory."
            return
        }

        val encMode = report.keyConfig?.stringEncryption ?: "xor"
        val keyState = when {
            report.keyConfig?.keyBytes != null -> "16-byte key loaded"
            report.hasKeyToml -> "key.toml found (auto-detect/brute-force)"
            else -> "not provided (auto brute-force required)"
        }

        val nativeAck = VulkanNativeBridge.nativeNotifyGameConfig(
            gameTitle = report.folderName,
            hasKeyToml = report.hasKeyToml,
            encryptionMode = encMode
        )

        val statusSummary = buildString {
            appendLine("Folder: ${report.folderName}")
            appendLine("Gameexe.dat: ${if (report.hasGameexeDat) "Found" else "Missing"} | Scene.pck: ${if (report.hasScenePck) "Found" else "Missing"}")
            appendLine("key.toml: $keyState | String encryption: $encMode")
            appendLine("Asset folders: ${if (report.foundSubdirs.isEmpty()) "None detected" else report.foundSubdirs.joinToString(", ")}")
            append(if (report.isReadyForRuntime) "Status: Ready ($nativeAck)" else "Status: Missing required SiglusEngine data files.")
        }
        gameStatusText.text = statusSummary
    }
}
