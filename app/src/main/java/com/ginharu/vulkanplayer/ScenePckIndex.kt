package com.ginharu.vulkanplayer

import android.content.Context
import android.net.Uri
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

data class SceneEntry(
    val name: String,
    val dataOffset: Long,
    val dataLength: Int
)

data class ScenePckIndex(
    val extraKeyUse: Boolean,
    val sceneDataBaseOffset: Long,
    val entries: List<SceneEntry>
) {
    companion object {
        private fun readExact(
            channel: java.nio.channels.FileChannel,
            position: Long,
            length: Int
        ): ByteArray? {
            if (length <= 0 || length > 32 * 1024 * 1024) return null
            val buf = ByteBuffer.allocate(length)
            var pos = position
            while (buf.hasRemaining()) {
                val n = channel.read(buf, pos)
                if (n <= 0) return null
                pos += n
            }
            return buf.array()
        }

        fun loadIndex(context: Context, scenePckUri: Uri): ScenePckIndex? {
            return runCatching {
                context.contentResolver.openFileDescriptor(scenePckUri, "r")?.use { pfd ->
                    FileInputStream(pfd.fileDescriptor).channel.use { ch ->
                        val headerBytes = readExact(ch, 0L, 92) ?: return@use null
                        val bb = ByteBuffer.wrap(headerBytes).order(ByteOrder.LITTLE_ENDIAN)
                        bb.position(4)
                        // Skip 6 pairs: varInfo, varNameIndex, varName, cmdInfo, cmdNameIndex, cmdName (48 bytes)
                        bb.position(4 + 48)
                        val sceneNameIndexOff = bb.int.toLong() and 0xFFFFFFFFL
                        val sceneNameIndexCount = bb.int
                        val sceneNameOff = bb.int.toLong() and 0xFFFFFFFFL
                        val sceneNameCount = bb.int
                        val sceneInfoOff = bb.int.toLong() and 0xFFFFFFFFL
                        val sceneInfoCount = bb.int
                        val sceneDataOff = bb.int.toLong() and 0xFFFFFFFFL
                        val sceneDataCount = bb.int
                        val extraKeyUse = bb.int != 0

                        val count = minOf(sceneNameIndexCount, sceneNameCount, sceneInfoCount, sceneDataCount)
                        if (count <= 0 || count > 20000) return@use null

                        val nameIdxBytes = readExact(ch, sceneNameIndexOff, count * 8) ?: return@use null
                        val nameIdxBuf = ByteBuffer.wrap(nameIdxBytes).order(ByteOrder.LITTLE_ENDIAN)
                        val nameCharOffsets = IntArray(count)
                        val nameCharLengths = IntArray(count)
                        var maxNameEndBytes = 0
                        for (i in 0 until count) {
                            nameCharOffsets[i] = nameIdxBuf.int
                            nameCharLengths[i] = nameIdxBuf.int
                            val endB = (nameCharOffsets[i] + nameCharLengths[i]) * 2
                            if (endB > maxNameEndBytes) maxNameEndBytes = endB
                        }

                        val namesBlob = readExact(ch, sceneNameOff, maxNameEndBytes) ?: return@use null
                        val infoBytes = readExact(ch, sceneInfoOff, count * 8) ?: return@use null
                        val infoBuf = ByteBuffer.wrap(infoBytes).order(ByteOrder.LITTLE_ENDIAN)

                        val entries = ArrayList<SceneEntry>(count)
                        for (i in 0 until count) {
                            val relOff = infoBuf.int.toLong() and 0xFFFFFFFFL
                            val len = infoBuf.int
                            val nStart = nameCharOffsets[i] * 2
                            val nLen = nameCharLengths[i] * 2
                            val name = if (nStart >= 0 && nLen > 0 && nStart + nLen <= namesBlob.size) {
                                String(namesBlob, nStart, nLen, Charsets.UTF_16LE)
                            } else {
                                "scene_$i"
                            }
                            if (len > 0) {
                                entries.add(SceneEntry(name, sceneDataOff + relOff, len))
                            }
                        }
                        ScenePckIndex(extraKeyUse, sceneDataOff, entries)
                    }
                }
            }.getOrNull()
        }

        fun readSceneChunk(context: Context, scenePckUri: Uri, entry: SceneEntry): ByteArray? {
            return runCatching {
                context.contentResolver.openFileDescriptor(scenePckUri, "r")?.use { pfd ->
                    FileInputStream(pfd.fileDescriptor).channel.use { ch ->
                        readExact(ch, entry.dataOffset, entry.dataLength)
                    }
                }
            }.getOrNull()
        }
    }
}
