package com.ginharu.vulkanplayer

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile

data class SiglusDirectoryReport(
    val folderName: String,
    val hasGameexeDat: Boolean,
    val hasScenePck: Boolean,
    val hasKeyToml: Boolean,
    val keyConfig: SiglusKeyConfig?,
    val foundSubdirs: List<String>
) {
    val isReadyForRuntime: Boolean
        get() = hasGameexeDat && hasScenePck
}

object SiglusAssetValidator {
    private val expectedDirs = listOf("g00", "bg", "bgm", "se", "koe", "mov")

    fun inspectDirectory(context: Context, treeUri: Uri): SiglusDirectoryReport? {
        val root = DocumentFile.fromTreeUri(context, treeUri) ?: return null
        val children = root.listFiles()

        fun findIgnoreCase(name: String): DocumentFile? =
            children.firstOrNull { it.name.equals(name, ignoreCase = true) }

        val hasGameexe = findIgnoreCase("Gameexe.dat") != null
        val hasScene = findIgnoreCase("Scene.pck") != null
        val keyFile = findIgnoreCase("key.toml")

        val keyConfig = keyFile?.let { file ->
            context.contentResolver.openInputStream(file.uri)?.bufferedReader()?.use { reader ->
                KeyTomlParser.parse(reader.readText())
            }
        }

        val foundDirs = expectedDirs.filter { dirName ->
            children.any { it.isDirectory && it.name.equals(dirName, ignoreCase = true) }
        }

        return SiglusDirectoryReport(
            folderName = root.name ?: "Selected Folder",
            hasGameexeDat = hasGameexe,
            hasScenePck = hasScene,
            hasKeyToml = keyFile != null,
            keyConfig = keyConfig,
            foundSubdirs = foundDirs
        )
    }
}
