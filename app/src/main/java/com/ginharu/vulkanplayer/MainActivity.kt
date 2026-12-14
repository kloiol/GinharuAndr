package com.ginharu.vulkanplayer

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.ProgressBar
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var vulkanView: VulkanSurfaceView
    private lateinit var topBar: View
    private lateinit var dialogueBox: View
    private lateinit var vulkanStatusText: TextView
    private lateinit var sceneInfoText: TextView
    private lateinit var indexProgressBar: ProgressBar
    private lateinit var dialogueText: TextView
    private lateinit var selectFolderButton: Button
    private lateinit var bruteForceButton: Button
    private lateinit var prevBgButton: Button
    private lateinit var nextBgButton: Button
    private lateinit var prevSceneButton: Button
    private lateinit var nextSceneButton: Button

    private val workerExecutor = Executors.newSingleThreadExecutor()
    private val prefs by lazy { getSharedPreferences("ginharu_prefs", MODE_PRIVATE) }

    private var selectedTreeUri: Uri? = null
    private var lastReport: SiglusDirectoryReport? = null
    private var sceneIndex: ScenePckIndex? = null
    private var currentG00Idx: Int = 0
    private var currentSceneIdx: Int = 0
    private var currentLines: List<String> = emptyList()
    private var currentLineIdx: Int = 0
    private var vulkanReady: Boolean = false
    private var appVersion: String = "7.0"

    private val legacyStoragePermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) {
        promptGameFolderIfMissing()
    }

    private val folderPicker = registerForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            runCatching { contentResolver.takePersistableUriPermission(uri, flags) }
            prefs.edit().putString(KEY_SAVED_TREE_URI, uri.toString()).apply()
            selectedTreeUri = uri
            loadGameDirectoryAsync(uri)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        applyEdgeToEdgeFullscreen()
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        appVersion = runCatching {
            @Suppress("DEPRECATION")
            packageManager.getPackageInfo(packageName, 0).versionName ?: "7.0"
        }.getOrDefault("7.0")

        vulkanView = findViewById(R.id.vulkanSurfaceView)
        topBar = findViewById(R.id.topToolbar)
        dialogueBox = findViewById(R.id.dialogueBox)
        vulkanStatusText = findViewById(R.id.vulkanStatusText)
        sceneInfoText = findViewById(R.id.sceneInfoText)
        indexProgressBar = findViewById(R.id.indexProgressBar)
        dialogueText = findViewById(R.id.dialogueText)
        selectFolderButton = findViewById(R.id.selectFolderButton)
        bruteForceButton = findViewById(R.id.bruteForceKeyButton)
        prevBgButton = findViewById(R.id.prevBgButton)
        nextBgButton = findViewById(R.id.nextBgButton)
        prevSceneButton = findViewById(R.id.prevSceneButton)
        nextSceneButton = findViewById(R.id.nextSceneButton)

        val padH = (14 * resources.displayMetrics.density).toInt()
        val padV = (10 * resources.displayMetrics.density).toInt()
        ViewCompat.setOnApplyWindowInsetsListener(topBar) { v, insets ->
            val cutout = insets.getInsets(WindowInsetsCompat.Type.displayCutout())
            v.setPadding(padH + cutout.left, padV + cutout.top, padH + cutout.right, padV)
            insets
        }
        ViewCompat.setOnApplyWindowInsetsListener(dialogueBox) { v, insets ->
            val cutout = insets.getInsets(WindowInsetsCompat.Type.displayCutout())
            v.setPadding(padH + cutout.left, padV, padH + cutout.right, padV + cutout.bottom)
            insets
        }

        vulkanView.onVulkanReady = { ok, info ->
            vulkanReady = ok
            runOnUiThread {
                vulkanStatusText.text = if (ok) {
                    "v$appVersion | Vulkan: $info"
                } else {
                    "v$appVersion | Vulkan Failed: $info"
                }
                if (ok && lastReport?.g00Files?.isNotEmpty() == true) {
                    loadG00AtIndex(currentG00Idx)
                }
            }
        }

        // Tap anywhere on the screen or dialogue box to advance dialogue
        vulkanView.setOnClickListener { advanceDialogueLine() }
        dialogueBox.setOnClickListener { advanceDialogueLine() }

        selectFolderButton.setOnClickListener { folderPicker.launch(null) }
        bruteForceButton.setOnClickListener { runKeyBruteForce() }
        prevBgButton.setOnClickListener { stepG00(-1) }
        nextBgButton.setOnClickListener { stepG00(+1) }
        prevSceneButton.setOnClickListener { stepScene(-1) }
        nextSceneButton.setOnClickListener { stepScene(+1) }

        // Check permissions immediately on boot
        requestBootPermissionsAndRestore()
    }

    override fun onResume() {
        super.onResume()
        hideSystemBars()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
    }

    override fun onDestroy() {
        super.onDestroy()
        workerExecutor.shutdownNow()
    }

    private fun requestBootPermissionsAndRestore() {
        // On Android 8-12 (API <= 32), request READ_EXTERNAL_STORAGE on boot if not yet granted
        if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.S_V2) {
            val granted = ContextCompat.checkSelfPermission(
                this, Manifest.permission.READ_EXTERNAL_STORAGE
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                legacyStoragePermLauncher.launch(Manifest.permission.READ_EXTERNAL_STORAGE)
                return
            }
        }
        promptGameFolderIfMissing()
    }

    private fun promptGameFolderIfMissing() {
        val saved = prefs.getString(KEY_SAVED_TREE_URI, null)?.let { runCatching { Uri.parse(it) }.getOrNull() }
        val hasPersistedPerm = saved != null && contentResolver.persistedUriPermissions.any {
            it.uri == saved && it.isReadPermission
        }
        if (saved != null && hasPersistedPerm) {
            selectedTreeUri = saved
            loadGameDirectoryAsync(saved)
        } else {
            AlertDialog.Builder(this)
                .setTitle("Grant Game Folder Permission")
                .setMessage(
                    "Ginharu Vulkan streams Gameexe.dat, Scene.pck, and g00 images directly from your " +
                    "installed game folder without copying files into app storage. Select your game folder to continue."
                )
                .setPositiveButton("Select Folder") { _, _ -> folderPicker.launch(null) }
                .setNegativeButton("Later", null)
                .show()
        }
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

    private fun updateIndexProgress(percent: Int, message: String) {
        val clamped = percent.coerceIn(0, 100)
        runOnUiThread {
            indexProgressBar.visibility = View.VISIBLE
            indexProgressBar.progress = clamped
            dialogueText.text = "Indexing game folder: $clamped% — $message"
        }
    }

    private fun hideIndexProgress() {
        runOnUiThread {
            indexProgressBar.visibility = View.GONE
        }
    }

    private fun loadGameDirectoryAsync(uri: Uri) {
        updateIndexProgress(0, "Starting...")
        workerExecutor.execute {
            val report = SiglusAssetValidator.inspectDirectory(this, uri) { pct, status ->
                updateIndexProgress(pct, status)
            }
            lastReport = report
            if (report == null) {
                hideIndexProgress()
                runOnUiThread {
                    dialogueText.text = "Unable to read selected directory. Tap Folder to grant access again."
                    setControlsEnabled(false, false, false)
                }
                return@execute
            }

            updateIndexProgress(92, "Indexing Scene.pck table...")
            val idx = report.sceneUri?.let { ScenePckIndex.loadIndex(this, it) }
            sceneIndex = idx
            currentG00Idx = 0

            // Prefer starting on the first story scene (skip '_' system scripts)
            val firstStoryIdx = idx?.entries?.indexOfFirst { !it.name.startsWith("_") }
                ?.takeIf { it >= 0 } ?: 0
            currentSceneIdx = firstStoryIdx
            updateIndexProgress(100, "Ready (${report.g00Files.size} .g00, ${idx?.entries?.size ?: 0} scenes)")

            runOnUiThread {
                hideIndexProgress()
                setControlsEnabled(
                    canKey = report.hasGameexeDat,
                    canBg = report.g00Files.isNotEmpty(),
                    canScene = idx != null && idx.entries.isNotEmpty()
                )
                sceneInfoText.text = buildString {
                    append(report.folderName)
                    append(" | g00: ${report.g00Files.size}")
                    append(" | Scenes: ${idx?.entries?.size ?: 0}")
                }
                if (report.g00Files.isNotEmpty() && vulkanReady) {
                    loadG00AtIndex(0)
                }
                if (idx != null && idx.entries.isNotEmpty()) {
                    loadSceneAtIndex(firstStoryIdx, autoSkipEmpty = true)
                } else {
                    dialogueText.text = "Scene.pck not found or unreadable in ${report.folderName}."
                }
            }
        }
    }

    private fun setControlsEnabled(canKey: Boolean, canBg: Boolean, canScene: Boolean) {
        bruteForceButton.isEnabled = canKey
        prevBgButton.isEnabled = canBg
        nextBgButton.isEnabled = canBg
        prevSceneButton.isEnabled = canScene
        nextSceneButton.isEnabled = canScene
    }

    private fun stepG00(delta: Int) {
        val list = lastReport?.g00Files ?: return
        if (list.isEmpty()) return
        currentG00Idx = (currentG00Idx + delta + list.size) % list.size
        loadG00AtIndex(currentG00Idx)
    }

    private fun loadG00AtIndex(index: Int) {
        val list = lastReport?.g00Files ?: return
        if (index !in list.indices) return
        val ref = list[index]
        workerExecutor.execute {
            val bytes = runCatching {
                contentResolver.openInputStream(ref.uri)?.use { it.readBytes() }
            }.getOrNull()
            val result = if (bytes != null && bytes.isNotEmpty()) {
                VulkanNativeBridge.nativeLoadG00Image(bytes)
            } else {
                "ERR|Could not read ${ref.name}"
            }
            val parts = result.split("|", limit = 2)
            val detail = parts.getOrNull(1) ?: result
            runOnUiThread {
                updateHeaderBanner(bgLabel = "${ref.name} [$detail]")
            }
        }
    }

    private fun stepScene(delta: Int) {
        val idx = sceneIndex ?: return
        if (idx.entries.isEmpty()) return
        currentSceneIdx = (currentSceneIdx + delta + idx.entries.size) % idx.entries.size
        loadSceneAtIndex(currentSceneIdx, autoSkipEmpty = false)
    }

    private fun loadSceneAtIndex(startIndex: Int, autoSkipEmpty: Boolean) {
        val idx = sceneIndex ?: return
        val sceneUri = lastReport?.sceneUri ?: return
        if (idx.entries.isEmpty()) return

        val keyBytes = lastReport?.keyConfig?.keyBytes
        workerExecutor.execute {
            var chosenIdx = startIndex
            var decoded: List<String> = emptyList()
            val maxProbe = if (autoSkipEmpty) minOf(idx.entries.size, 100) else 1

            for (step in 0 until maxProbe) {
                val tryIdx = (startIndex + step) % idx.entries.size
                val chunk = ScenePckIndex.readSceneChunk(this, sceneUri, idx.entries[tryIdx])
                if (chunk != null) {
                    val lines = VulkanNativeBridge.nativeDecodeSceneChunk(
                        chunk, keyBytes, idx.extraKeyUse
                    ).toList()
                    if (lines.isNotEmpty() || !autoSkipEmpty) {
                        chosenIdx = tryIdx
                        decoded = lines
                        break
                    }
                }
            }

            currentSceneIdx = chosenIdx
            currentLines = decoded
            currentLineIdx = 0
            val sceneName = idx.entries[chosenIdx].name

            runOnUiThread {
                if (currentLines.isEmpty()) {
                    dialogueText.text = "[$sceneName] No dialogue lines in this scene. Tap Next Scene."
                } else {
                    dialogueText.text = currentLines[0]
                }
                updateHeaderBanner(sceneLabel = "$sceneName (${if (currentLines.isEmpty()) 0 else 1}/${currentLines.size})")
            }
        }
    }

    private fun advanceDialogueLine() {
        if (currentLines.isEmpty()) return
        if (currentLineIdx + 1 < currentLines.size) {
            currentLineIdx++
            dialogueText.text = currentLines[currentLineIdx]
            val name = sceneIndex?.entries?.getOrNull(currentSceneIdx)?.name ?: "scene"
            updateHeaderBanner(sceneLabel = "$name (${currentLineIdx + 1}/${currentLines.size})")
        } else {
            stepScene(+1)
        }
    }

    private var lastBgLabel: String = ""
    private var lastSceneLabel: String = ""

    private fun updateHeaderBanner(bgLabel: String? = null, sceneLabel: String? = null) {
        if (bgLabel != null) lastBgLabel = bgLabel
        if (sceneLabel != null) lastSceneLabel = sceneLabel
        val parts = listOf(lastSceneLabel, lastBgLabel).filter { it.isNotBlank() }
        if (parts.isNotEmpty()) {
            sceneInfoText.text = parts.joinToString("  •  ")
        }
    }

    private fun runKeyBruteForce() {
        val treeUri = selectedTreeUri ?: return
        val gameexeUri = lastReport?.gameexeUri ?: return

        bruteForceButton.isEnabled = false
        dialogueText.text = "Running native C++ 16-byte key recovery on Gameexe.dat..."

        workerExecutor.execute {
            val bytes = runCatching {
                contentResolver.openInputStream(gameexeUri)?.use { it.readBytes() }
            }.getOrNull()

            if (bytes == null || bytes.isEmpty()) {
                runOnUiThread {
                    dialogueText.text = "Failed to read Gameexe.dat from selected directory."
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
                    savedMsg = if (wrote) " (saved key.toml)" else " (could not write key.toml)"
                }
            }

            runOnUiThread {
                dialogueText.text = "Key [$tag]: $detail$savedMsg"
                bruteForceButton.isEnabled = true
            }
        }
    }

    companion object {
        private const val KEY_SAVED_TREE_URI = "saved_game_tree_uri"
    }
}
