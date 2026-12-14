#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

struct SceneDecodeResult {
    bool ok = false;
    std::vector<std::string> lines;
    std::string error;
};

class SiglusSceneParser {
public:
    // Decrypts, decompresses, and extracts readable UTF-8 dialogue lines from a single Scene.pck .ss chunk.
    static SceneDecodeResult decodeSceneChunk(
        const uint8_t* chunkData,
        size_t chunkSize,
        const uint8_t* extraKey16,
        bool useExtraKey
    );
};
