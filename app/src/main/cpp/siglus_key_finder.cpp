#include "siglus_key_finder.h"
#include "siglus_base_key.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstring>
#include <sstream>

namespace {

uint32_t readU32LE(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

int scorePlainByte(uint8_t b, bool expectHighUtf16Zero) {
    if (b == 0x00) return expectHighUtf16Zero ? 8 : 2;
    if (b == '\r' || b == '\n' || b == '\t' || b == ' ') return 3;
    if (b >= 0x21 && b <= 0x7E) return expectHighUtf16Zero ? 1 : 4;
    if (b == 0xFF || b == 0xFE) return 1;
    return -1;
}

} // namespace

bool SiglusKeyFinder::decompressSiglusLzss(
        const std::vector<uint8_t>& src,
        std::vector<uint8_t>& dst,
        size_t maxOutputBytes) {
    if (src.size() < 8) return false;
    uint32_t packedSize = readU32LE(src.data());
    uint32_t unpackedSize = readU32LE(src.data() + 4);

    if (packedSize != src.size() || unpackedSize == 0 || unpackedSize > maxOutputBytes) {
        return false;
    }

    dst.clear();
    dst.reserve(unpackedSize);

    size_t pos = 8;
    while (pos < src.size() && dst.size() < unpackedSize) {
        uint8_t flags = src[pos++];
        for (int bit = 0; bit < 8 && dst.size() < unpackedSize; ++bit) {
            if ((flags & (1u << bit)) != 0) {
                if (pos >= src.size()) return false;
                dst.push_back(src[pos++]);
            } else {
                if (pos + 1 >= src.size()) return false;
                uint16_t token = static_cast<uint16_t>(src[pos]) |
                                 (static_cast<uint16_t>(src[pos + 1]) << 8);
                pos += 2;
                size_t distance = (token >> 4);
                size_t length = (token & 0x0F) + 2;
                if (distance == 0 || distance > dst.size()) {
                    return false;
                }
                for (size_t k = 0; k < length && dst.size() < unpackedSize; ++k) {
                    uint8_t prev = dst[dst.size() - distance];
                    dst.push_back(prev);
                }
            }
        }
    }

    return dst.size() == unpackedSize;
}

bool SiglusKeyFinder::validateGameexeUtf16(
        const std::vector<uint8_t>& plain,
        std::string& previewOut) {
    if (plain.size() < 16 || (plain.size() % 2) != 0) return false;

    size_t start = 0;
    if (plain[0] == 0xFF && plain[1] == 0xFE) {
        start = 2;
    }

    size_t sampleUnits = std::min<size_t>((plain.size() - start) / 2, 512);
    size_t asciiPrintable = 0;
    size_t hashCount = 0;
    std::string preview;

    for (size_t i = 0; i < sampleUnits; ++i) {
        uint16_t ch = static_cast<uint16_t>(plain[start + i * 2]) |
                      (static_cast<uint16_t>(plain[start + i * 2 + 1]) << 8);
        if (ch == '#') ++hashCount;
        if ((ch >= 0x20 && ch <= 0x7E) || ch == '\r' || ch == '\n' || ch == '\t') {
            ++asciiPrintable;
            if (preview.size() < 96 && ch >= 0x20 && ch <= 0x7E) {
                preview.push_back(static_cast<char>(ch));
            } else if (preview.size() < 96 && ch == '\n' && !preview.empty() && preview.back() != ' ') {
                preview.push_back(' ');
            }
        } else if (ch >= 0x3000 && ch <= 0x9FFF) {
            ++asciiPrintable;
        }
    }

    if (asciiPrintable * 100 / sampleUnits >= 80 && hashCount >= 1) {
        previewOut = preview;
        return true;
    }
    return false;
}

KeyRecoveryResult SiglusKeyFinder::bruteForceGameexe(const uint8_t* data, size_t size) {
    KeyRecoveryResult result;
    auto startClock = std::chrono::steady_clock::now();

    if (!data || size < 24) {
        result.message = "Gameexe.dat is too small or unreadable.";
        return result;
    }

    if (!SIGLUS_BASE_KEY_LOADED) {
        result.message = "SiglusEngine 256-byte base key table was not embedded during CI build.";
        return result;
    }

    uint32_t headerVer = readU32LE(data);
    uint32_t encryptedFlag = readU32LE(data + 4);
    size_t payloadSize = size - 8;

    std::vector<uint8_t> stage1(payloadSize);
    for (size_t i = 0; i < payloadSize; ++i) {
        stage1[i] = data[8 + i] ^ SIGLUS_BASE_KEY[i & 0xFF];
    }

    if (encryptedFlag == 0) {
        result.requiresSecondaryKey = false;
        result.key.fill(0);
        std::vector<uint8_t> plain;
        if (decompressSiglusLzss(stage1, plain) && validateGameexeUtf16(plain, result.previewLine)) {
            result.success = true;
            result.verifiedLzss = true;
            result.message = "Gameexe.dat uses base encryption only (no secondary key needed).";
        } else {
            result.success = true;
            result.verifiedLzss = false;
            result.message = "Gameexe.dat flag=0 (header v" + std::to_string(headerVer) + "), zero secondary key selected.";
        }
        return result;
    }

    // Exact recovery of key[0..3] from LZSS packed_size == payloadSize
    uint32_t expectedPacked = static_cast<uint32_t>(payloadSize);
    std::array<uint8_t, 16> candidateKey{};
    for (int i = 0; i < 4; ++i) {
        uint8_t expectedByte = static_cast<uint8_t>((expectedPacked >> (i * 8)) & 0xFF);
        candidateKey[i] = stage1[i] ^ expectedByte;
    }

    // Frequency-score each remaining key byte (lanes 4..15)
    std::array<std::vector<std::pair<int, uint8_t>>, 16> laneCandidates;
    size_t scanLimit = std::min<size_t>(payloadSize, 16384);

    for (int lane = 4; lane < 16; ++lane) {
        std::vector<std::pair<int, uint8_t>> scores;
        scores.reserve(256);
        for (int k = 0; k < 256; ++k) {
            int score = 0;
            // For lane 7 (MSB of unpackedSize), unpackedSize < 16MB -> almost always 0x00
            if (lane == 7 && (stage1[7] ^ static_cast<uint8_t>(k)) == 0x00) {
                score += 200;
            }
            for (size_t pos = static_cast<size_t>(lane); pos < scanLimit; pos += 16) {
                uint8_t dec = stage1[pos] ^ static_cast<uint8_t>(k);
                score += scorePlainByte(dec, (pos & 1u) != 0);
            }
            scores.emplace_back(score, static_cast<uint8_t>(k));
        }
        std::sort(scores.begin(), scores.end(),
                  [](const auto& a, const auto& b) { return a.first > b.first; });
        laneCandidates[lane] = std::move(scores);
        candidateKey[lane] = laneCandidates[lane][0].second;
    }

    auto testKey = [&](const std::array<uint8_t, 16>& testK, std::string& previewOut) -> bool {
        std::vector<uint8_t> dec(payloadSize);
        for (size_t i = 0; i < payloadSize; ++i) {
            dec[i] = stage1[i] ^ testK[i & 0x0F];
        }
        std::vector<uint8_t> plain;
        return decompressSiglusLzss(dec, plain) && validateGameexeUtf16(plain, previewOut);
    };

    // 1) Try top statistical candidate directly
    if (testKey(candidateKey, result.previewLine)) {
        result.success = true;
        result.verifiedLzss = true;
        result.key = candidateKey;
    } else {
        // 2) Try single-lane and pair-lane refinements over top-4 candidates per lane
        bool found = false;
        for (int lane = 4; lane < 16 && !found; ++lane) {
            for (int r = 1; r < 6 && !found; ++r) {
                auto trial = candidateKey;
                trial[lane] = laneCandidates[lane][r].second;
                if (testKey(trial, result.previewLine)) {
                    candidateKey = trial;
                    found = true;
                }
            }
        }
        result.key = candidateKey;
        result.verifiedLzss = found;
        result.success = found;
    }

    auto elapsedMs = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now() - startClock).count();

    std::ostringstream oss;
    if (result.verifiedLzss) {
        oss << "Verified 16-byte key in " << elapsedMs << " ms (LZSS + UTF-16LE OK)";
    } else {
        oss << "Statistical key estimate computed in " << elapsedMs
            << " ms (LZSS verification did not match; game may need SiglusExtract key.toml)";
    }
    result.message = oss.str();
    return result;
}
