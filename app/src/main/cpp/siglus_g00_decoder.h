#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

struct G00Image {
    uint32_t width = 0;
    uint32_t height = 0;
    uint8_t type = 0;
    std::vector<uint8_t> rgba; // width * height * 4 (RGBA8888)
    std::string error;
    bool ok = false;
};

class SiglusG00Decoder {
public:
    static G00Image decode(const uint8_t* data, size_t size);
};
