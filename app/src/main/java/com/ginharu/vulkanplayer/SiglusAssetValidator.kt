package com.ginharu.vulkanplayer

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import androidx.documentfile.provider.DocumentFile

data class G00FileRef(
    val name: String,
    val uri: Uri
)

data class SiglusDirectoryReport(
    val folderName: String,
    val hasGameexeDat: Boolean,
    val gameexeUri: Uri?,
    val exeUri: Uri?,
    val hasScenePck: Boolean,
    val sceneUri: Uri?,
    val hasKeyToml: Boolean,
    val keyConfig: SiglusKeyConfig?,
    val foundSubdirs: List<String>,
    val g00Files: List<G00FileRef>
) {
    val isReadyForRuntime: Boolean
        get() = hasGameexeDat && hasScenePck
}

object SiglusAssetValidator {
    private val expectedDirs = setOf("g00", "bg", "bgm", "se", "koe", "mov")

    private data class ChildDoc(
        val docId: String,
        val name: String,
        val isDir: Boolean,
        val uri: Uri
    )

    private fun queryChildren(
        context: Context,
        treeUri: Uri,
        parentDocId: String,
        onStep: ((processed: Int, total: Int) -> Unit)? = null
    ): List<ChildDoc> {
        val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId)
        val projection = arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE
        )
        val result = ArrayList<ChildDoc>()
        context.contentResolver.query(childrenUri, projection, null, null, null)?.use { cursor ->
            val idCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DOCUMENT_ID)
            val nameCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
            val mimeCol = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_MIME_TYPE)
            val total = cursor.count.coerceAtLeast(1)
            val stepInterval = (total / 40).coerceAtLeast(1)
            var count = 0

            while (cursor.moveToNext()) {
                val docId = if (idCol >= 0) cursor.getString(idCol) ?: continue else continue
                val name = if (nameCol >= 0) cursor.getString(nameCol) ?: "" else ""
                val mime = if (mimeCol >= 0) cursor.getString(mimeCol) ?: "" else ""
                val isDir = mime == DocumentsContract.Document.MIME_TYPE_DIR
                val docUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)
                result.add(ChildDoc(docId, name, isDir, docUri))
                count++
                if (onStep != null && (count % stepInterval == 0 || count == total)) {
                    onStep(count, total)
                }
            }
        }
        return result
    }

    fun inspectDirectory(
        context: Context,
        treeUri: Uri,
        onProgress: ((percent: Int, status: String) -> Unit)? = null
    ): SiglusDirectoryReport? {
        onProgress?.invoke(2, "Opening game folder...")
        val rootDocId = runCatching { DocumentsContract.getTreeDocumentId(treeUri) }.getOrNull()
            ?: return null
        val rootDoc = DocumentFile.fromTreeUri(context, treeUri)
        val folderName = rootDoc?.name ?: rootDocId.substringAfterLast('/')

        val rootChildren = queryChildren(context, treeUri, rootDocId) { done, total ->
            val pct = 2 + (done * 10 / total)
            onProgress?.invoke(pct, "Scanning root folder ($done/$total)...")
        }

        fun findIgnoreCase(name: String): ChildDoc? =
            rootChildren.firstOrNull { it.name.equals(name, ignoreCase = true) }

        val gameexeFile = findIgnoreCase("Gameexe.dat")
        val exeFile = findIgnoreCase("SiglusEngine.exe")
            ?: rootChildren.firstOrNull { !it.isDir && it.name.endsWith(".exe", ignoreCase = true) }
        val sceneFile = findIgnoreCase("Scene.pck")
        val keyFile = findIgnoreCase("key.toml")

        onProgress?.invoke(15, "Reading key.toml...")
        val keyConfig = keyFile?.let { file ->
            runCatching {
                context.contentResolver.openInputStream(file.uri)?.bufferedReader()?.use { reader ->
                    KeyTomlParser.parse(reader.readText())
                }
            }.getOrNull()
        }

        val foundDirs = rootChildren
            .filter { it.isDir && expectedDirs.contains(it.name.lowercase()) }
            .map { it.name.lowercase() }
            .distinct()

        // Stream-index .g00 references directly via DocumentsContract cursor (zero file copies)
        val g00Dir = findIgnoreCase("g00")?.takeIf { it.isDir }
            ?: findIgnoreCase("bg")?.takeIf { it.isDir }

        val g00Files = if (g00Dir != null) {
            onProgress?.invoke(18, "Indexing ${g00Dir.name}/ artwork...")
            val entries = queryChildren(context, treeUri, g00Dir.docId) { done, total ->
                val pct = 18 + (done * 67 / total)
                onProgress?.invoke(pct, "Indexing ${g00Dir.name}/ ($done/$total files)...")
            }
            onProgress?.invoke(86, "Sorting ${entries.size} artwork entries...")
            entries.asSequence()
                .filter { !it.isDir && it.name.endsWith(".g00", ignoreCase = true) }
                .map { G00FileRef(it.name, it.uri) }
                .sortedWith(
                    compareBy<G00FileRef> {
                        val n = it.name.lowercase()
                        when {
                            n.startsWith("bg") -> 0
                            n.startsWith("ev") || n.startsWith("cg") -> 1
                            n.startsWith("title") -> 2
                            else -> 3
                        }
                    }.thenBy { it.name.lowercase() }
                )
                .toList()
        } else {
            emptyList()
        }

        onProgress?.invoke(90, "Folder scan complete (${g00Files.size} .g00 files)")

        return SiglusDirectoryReport(
            folderName = folderName,
            hasGameexeDat = gameexeFile != null,
            gameexeUri = gameexeFile?.uri,
            exeUri = exeFile?.uri,
            hasScenePck = sceneFile != null,
            sceneUri = sceneFile?.uri,
            hasKeyToml = keyFile != null,
            keyConfig = keyConfig,
            foundSubdirs = foundDirs,
            g00Files = g00Files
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
