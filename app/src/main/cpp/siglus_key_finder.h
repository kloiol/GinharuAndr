#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

struct KeyRecoveryResult {
    bool success = false;
    bool requiresSecondaryKey = true;
    bool verifiedLzss = false;
    std::array<uint8_t, 16> key{};
    std::string message;
    std::string previewLine;
};

class SiglusKeyFinder {
public:
    static KeyRecoveryResult bruteForceGameexe(
        const uint8_t* data,
        size_t size,
        const uint8_t* exeData = nullptr,
        size_t exeSize = 0
    );

private:
    static bool decompressSiglusLzss(
        const std::vector<uint8_t>& src,
        std::vector<uint8_t>& dst,
        size_t maxOutputBytes = 8 * 1024 * 1024
    );
    static bool validateGameexeUtf16(const std::vector<uint8_t>& plain, std::string& previewOut);
};
