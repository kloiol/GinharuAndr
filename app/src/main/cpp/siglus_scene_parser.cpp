#include "siglus_scene_parser.h"
#include "siglus_base_key.h"

#include <algorithm>
#include <cctype>
#include <cstring>

namespace {

uint32_t readU32LE(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

bool decompressSiglusSceneLzss(
        const std::vector<uint8_t>& src,
        std::vector<uint8_t>& dst,
        size_t maxOutBytes = 16 * 1024 * 1024) {
    if (src.size() < 8) return false;
    uint32_t packedSize = readU32LE(src.data());
    uint32_t unpackedSize = readU32LE(src.data() + 4);
    if (unpackedSize == 0 || unpackedSize > maxOutBytes || packedSize < 8) return false;

    dst.clear();
    dst.reserve(unpackedSize);

    size_t limit = std::min<size_t>(src.size(), packedSize);
    size_t pos = 8;
    while (pos < limit && dst.size() < unpackedSize) {
        uint8_t flags = src[pos++];
        for (int bit = 0; bit < 8 && dst.size() < unpackedSize; ++bit) {
            if ((flags & (1u << bit)) != 0) {
                if (pos >= limit) return false;
                dst.push_back(src[pos++]);
            } else {
                if (pos + 1 >= limit) return false;
                uint16_t token = static_cast<uint16_t>(src[pos]) |
                                 (static_cast<uint16_t>(src[pos + 1]) << 8);
                pos += 2;
                size_t distance = token >> 4;
                size_t length = (token & 0x0Fu) + 2;
                if (distance == 0 || distance > dst.size()) return false;
                for (size_t k = 0; k < length && dst.size() < unpackedSize; ++k) {
                    uint8_t prev = dst[dst.size() - distance];
                    dst.push_back(prev);
                }
            }
        }
    }
    return dst.size() == unpackedSize;
}

void appendUtf8(std::string& out, uint32_t cp) {
    if (cp <= 0x7Fu) {
        out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FFu) {
        out.push_back(static_cast<char>(0xC0u | (cp >> 6)));
        out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
    } else if (cp <= 0xFFFFu) {
        out.push_back(static_cast<char>(0xE0u | (cp >> 12)));
        out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
        out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
    } else {
        out.push_back(static_cast<char>(0xF0u | (cp >> 18)));
        out.push_back(static_cast<char>(0x80u | ((cp >> 12) & 0x3Fu)));
        out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
        out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
    }
}

bool isLikelyDialogueLine(const std::string& s) {
    if (s.size() < 2) return false;
    // Skip obvious internal script/file identifiers (e.g. bg_001, se_click, _flag)
    bool hasSpaceOrPunct = false;
    bool hasNonAscii = false;
    bool hasAlpha = false;
    for (unsigned char c : s) {
        if (c >= 0x80) {
            hasNonAscii = true;
        } else if (std::isalpha(c)) {
            hasAlpha = true;
        } else if (c == ' ' || c == '.' || c == '!' || c == '?' || c == ',' || c == '"' || c == '\'') {
            hasSpaceOrPunct = true;
        }
    }
    if (hasNonAscii) return true;
    if (hasAlpha && hasSpaceOrPunct) return true;
    // Allow short character names (TitleCase single word, no underscores/digits)
    if (s.size() >= 2 && s.size() <= 20 && std::isupper(static_cast<unsigned char>(s[0]))) {
        bool cleanName = true;
        for (unsigned char c : s) {
            if (!std::isalpha(c) && c != ' ' && c != '-') {
                cleanName = false;
                break;
            }
        }
        if (cleanName) return true;
    }
    return false;
}

} // namespace

SceneDecodeResult SiglusSceneParser::decodeSceneChunk(
        const uint8_t* chunkData,
        size_t chunkSize,
        const uint8_t* extraKey16,
        bool useExtraKey) {
    SceneDecodeResult res;
    if (!chunkData || chunkSize < 16) {
        res.error = "Scene chunk is empty or truncated";
        return res;
    }

    std::vector<uint8_t> decrypted(chunkSize);
    bool hasNonZeroExtra = false;
    if (useExtraKey && extraKey16 != nullptr) {
        for (int i = 0; i < 16; ++i) {
            if (extraKey16[i] != 0) {
                hasNonZeroExtra = true;
                break;
            }
        }
    }

    for (size_t i = 0; i < chunkSize; ++i) {
        uint8_t b = chunkData[i];
        if (hasNonZeroExtra) {
            b ^= extraKey16[i & 0x0F];
        }
        b ^= SIGLUS_SCENE_BASE_KEY[i & 0xFF];
        decrypted[i] = b;
    }

    std::vector<uint8_t> ss;
    if (!decompressSiglusSceneLzss(decrypted, ss)) {
        res.error = "Failed to LZSS-decompress Scene.pck chunk";
        return res;
    }

    // Parse .ss header (matches hiroshil/SiglusEngine ssDumper.py)
    if (ss.size() < 132) {
        res.error = "Decompressed .ss scene is too small";
        return res;
    }
    uint32_t strIndexOffset = readU32LE(ss.data() + 4 + 2 * 4);
    uint32_t strIndexCount  = readU32LE(ss.data() + 4 + 3 * 4);
    uint32_t strDataOffset  = readU32LE(ss.data() + 4 + 4 * 4);

    if (strIndexCount == 0 ||
        static_cast<uint64_t>(strIndexOffset) + static_cast<uint64_t>(strIndexCount) * 8 > ss.size()) {
        res.error = "Invalid string index table in .ss scene";
        return res;
    }

    res.lines.reserve(std::min<size_t>(strIndexCount, 2048));
    for (uint32_t idx = 0; idx < strIndexCount; ++idx) {
        size_t entryPos = static_cast<size_t>(strIndexOffset) + static_cast<size_t>(idx) * 8;
        uint32_t charOff = readU32LE(ss.data() + entryPos);
        uint32_t charLen = readU32LE(ss.data() + entryPos + 4);
        if (charLen == 0 || charLen > 4096) continue;

        uint64_t byteOff = static_cast<uint64_t>(strDataOffset) + static_cast<uint64_t>(charOff) * 2;
        uint64_t byteLen = static_cast<uint64_t>(charLen) * 2;
        if (byteOff + byteLen > ss.size()) continue;

        uint16_t localKey = static_cast<uint16_t>((28807u * idx) & 0xFFFFu);
        std::string line;
        line.reserve(charLen * 2);

        for (uint32_t c = 0; c < charLen; ++c) {
            size_t p = static_cast<size_t>(byteOff) + static_cast<size_t>(c) * 2;
            uint16_t encUnit = static_cast<uint16_t>(ss[p]) | (static_cast<uint16_t>(ss[p + 1]) << 8);
            uint16_t unit = encUnit ^ localKey;
            if (unit == 0) continue;
            if (unit == '\r') continue;
            if (unit == '\n') {
                line.push_back('\n');
                continue;
            }
            if (unit < 0x20) continue;
            // Handle UTF-16 surrogate pairs
            if (unit >= 0xD800u && unit <= 0xDBFFu && c + 1 < charLen) {
                size_t p2 = p + 2;
                uint16_t encLow = static_cast<uint16_t>(ss[p2]) | (static_cast<uint16_t>(ss[p2 + 1]) << 8);
                uint16_t low = encLow ^ localKey;
                if (low >= 0xDC00u && low <= 0xDFFFu) {
                    uint32_t cp = 0x10000u + (((unit - 0xD800u) << 10) | (low - 0xDC00u));
                    appendUtf8(line, cp);
                    ++c;
                    continue;
                }
            }
            appendUtf8(line, unit);
        }

        // Trim leading/trailing whitespace
        size_t first = line.find_first_not_of(" \t\n");
        if (first == std::string::npos) continue;
        size_t last = line.find_last_not_of(" \t\n");
        std::string trimmed = line.substr(first, last - first + 1);
        if (isLikelyDialogueLine(trimmed)) {
            res.lines.push_back(std::move(trimmed));
        }
    }

    res.ok = true;
    return res;
}
