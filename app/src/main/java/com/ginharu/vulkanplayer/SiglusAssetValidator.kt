package com.ginharu.vulkanplayer

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile

data class SiglusDirectoryReport(
    val folderName: String,
    val hasGameexeDat: Boolean,
    val gameexeUri: Uri?,
    val exeUri: Uri?,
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

        val gameexeFile = findIgnoreCase("Gameexe.dat")
        val exeFile = findIgnoreCase("SiglusEngine.exe")
            ?: children.firstOrNull {
                it.isFile && (it.name?.endsWith(".exe", ignoreCase = true) == true)
            }
        val sceneFile = findIgnoreCase("Scene.pck")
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
            hasGameexeDat = gameexeFile != null,
            gameexeUri = gameexeFile?.uri,
            exeUri = exeFile?.uri,
            hasScenePck = sceneFile != null,
            hasKeyToml = keyFile != null,
            keyConfig = keyConfig,
            foundSubdirs = foundDirs
        )
    }

    fun writeKeyToml(context: Context, treeUri: Uri, tomlContent: String): Boolean {
        val root = DocumentFile.fromTreeUri(context, treeUri) ?: return false
        val existing = root.listFiles().firstOrNull { it.name.equals("key.toml", ignoreCase = true) }
        val target = existing ?: root.createFile("application/octet-stream", "key.toml") ?: return false
        return runCatching {
            context.contentResolver.openOutputStream(target.uri, "wt")?.use { out ->
                out.write(tomlContent.toByteArray(Charsets.UTF_8))
                out.flush()
            } != null
        }.getOrDefault(false)
    }
}
