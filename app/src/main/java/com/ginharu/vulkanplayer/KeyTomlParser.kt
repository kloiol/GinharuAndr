package com.ginharu.vulkanplayer

data class SiglusKeyConfig(
    val keyBytes: ByteArray?,
    val stringEncryption: String
)

object KeyTomlParser {
    private val hexTokenRegex = Regex("0x([0-9a-fA-F]{1,2})")
    private val encryptionRegex = Regex("override_string_encryption\\s*=\\s*[\"']?(\\w+)[\"']?")

    fun parse(content: String): SiglusKeyConfig {
        val keyLine = content.lineSequence()
            .filterNot { it.trimStart().startsWith("#") }
            .joinToString("\n")

        val keyBlockMatch = Regex("key\\s*=\\s*\\[(.*?)]", RegexOption.DOT_MATCHES_ALL)
            .find(keyLine)

        val bytes = keyBlockMatch?.groupValues?.getOrNull(1)?.let { inside ->
            val values = hexTokenRegex.findAll(inside)
                .map { it.groupValues[1].toInt(16).toByte() }
                .toList()
            if (values.size == 16) values.toByteArray() else null
        }

        val encMode = encryptionRegex.find(keyLine)?.groupValues?.getOrNull(1)?.lowercase() ?: "xor"
        return SiglusKeyConfig(keyBytes = bytes, stringEncryption = encMode)
    }
}
