#include "siglus_g00_decoder.h"

#include <algorithm>
#include <cstring>

namespace {

uint16_t readU16LE(const uint8_t* p) {
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

uint32_t readU32LE(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

int32_t readI32LE(const uint8_t* p) {
    return static_cast<int32_t>(readU32LE(p));
}

bool lzDecompress(
        const uint8_t* src,
        size_t srcSize,
        size_t startOffset,
        int minCount,
        int bytesPerPixel,
        std::vector<uint8_t>& out,
        size_t maxOutBytes = 64 * 1024 * 1024) {
    if (startOffset + 8 > srcSize) return false;
    uint32_t rawPacked = readU32LE(src + startOffset);
    uint32_t outSize = readU32LE(src + startOffset + 4);
    if (rawPacked < 8 || outSize == 0 || outSize > maxOutBytes) return false;

    size_t packedRemaining = std::min<size_t>(rawPacked - 8, srcSize - (startOffset + 8));
    size_t pos = startOffset + 8;

    out.assign(outSize, 0);
    size_t dst = 0;
    uint32_t bits = 2;

    while (dst < outSize && packedRemaining > 0) {
        bits >>= 1;
        if (bits == 1) {
            if (pos >= srcSize) break;
            bits = static_cast<uint32_t>(src[pos++]) | 0x100u;
            --packedRemaining;
        }

        if ((bits & 1u) != 0) {
            if (packedRemaining < static_cast<size_t>(bytesPerPixel) ||
                pos + static_cast<size_t>(bytesPerPixel) > srcSize) {
                break;
            }
            for (int b = 0; b < bytesPerPixel && dst < outSize; ++b) {
                out[dst++] = src[pos++];
            }
            packedRemaining -= static_cast<size_t>(bytesPerPixel);
        } else {
            if (packedRemaining < 2 || pos + 2 > srcSize) break;
            uint16_t token = readU16LE(src + pos);
            pos += 2;
            packedRemaining -= 2;

            size_t count = static_cast<size_t>((token & 0x0Fu) + minCount) * static_cast<size_t>(bytesPerPixel);
            size_t offset = static_cast<size_t>(token >> 4) * static_cast<size_t>(bytesPerPixel);
            if (offset == 0 || offset > dst) return false;

            for (size_t k = 0; k < count && dst < outSize; ++k) {
                out[dst] = out[dst - offset];
                ++dst;
            }
        }
    }
    return dst > 0;
}

} // namespace

G00Image SiglusG00Decoder::decode(const uint8_t* data, size_t size) {
    G00Image img;
    if (!data || size < 13) {
        img.error = "File too small to be a .g00 image";
        return img;
    }

    uint8_t type = data[0];
    uint32_t width = readU16LE(data + 1);
    uint32_t height = readU16LE(data + 3);
    if (type > 2 || width == 0 || height == 0 || width > 8192 || height > 8192) {
        img.error = "Invalid .g00 header (type/dimensions)";
        return img;
    }

    img.type = type;
    img.width = width;
    img.height = height;
    const size_t pixelCount = static_cast<size_t>(width) * static_cast<size_t>(height);

    if (type == 0) {
        std::vector<uint8_t> bgr;
        if (!lzDecompress(data, size, 5, 1, 3, bgr) || bgr.size() < pixelCount * 3) {
            img.error = "Failed to decompress .g00 type 0 (BGR24)";
            return img;
        }
        img.rgba.resize(pixelCount * 4);
        for (size_t i = 0; i < pixelCount; ++i) {
            img.rgba[i * 4 + 0] = bgr[i * 3 + 2]; // R
            img.rgba[i * 4 + 1] = bgr[i * 3 + 1]; // G
            img.rgba[i * 4 + 2] = bgr[i * 3 + 0]; // B
            img.rgba[i * 4 + 3] = 255;            // A
        }
        img.ok = true;
        return img;
    }

    if (type == 1) {
        std::vector<uint8_t> raw;
        if (!lzDecompress(data, size, 5, 2, 1, raw) || raw.size() < 2) {
            img.error = "Failed to decompress .g00 type 1 (Indexed8)";
            return img;
        }
        uint16_t colors = readU16LE(raw.data());
        size_t palBytes = static_cast<size_t>(colors) * 4;
        if (colors == 0 || 2 + palBytes + pixelCount > raw.size()) {
            img.error = "Invalid palette or pixel size in .g00 type 1";
            return img;
        }
        const uint8_t* pal = raw.data() + 2;
        const uint8_t* idx = raw.data() + 2 + palBytes;
        img.rgba.resize(pixelCount * 4);
        for (size_t i = 0; i < pixelCount; ++i) {
            uint16_t c = idx[i];
            if (c >= colors) c = 0;
            const uint8_t* p = pal + static_cast<size_t>(c) * 4;
            img.rgba[i * 4 + 0] = p[2]; // R
            img.rgba[i * 4 + 1] = p[1]; // G
            img.rgba[i * 4 + 2] = p[0]; // B
            img.rgba[i * 4 + 3] = p[3]; // A
        }
        img.ok = true;
        return img;
    }

    // Type 2: Tiled 32-bit BGRA
    if (size < 9) {
        img.error = "Truncated .g00 type 2 header";
        return img;
    }
    int32_t tileCount = readI32LE(data + 5);
    if (tileCount <= 0 || tileCount > 0x1000) {
        img.error = "Invalid tile count in .g00 type 2";
        return img;
    }
    size_t tableBytes = static_cast<size_t>(tileCount) * 24;
    if (9 + tableBytes + 8 > size) {
        img.error = "Truncated tile table in .g00 type 2";
        return img;
    }

    struct TileEntry {
        int32_t x = 0;
        int32_t y = 0;
        uint32_t offset = 0;
        uint32_t length = 0;
    };
    std::vector<TileEntry> tiles(static_cast<size_t>(tileCount));
    for (int32_t i = 0; i < tileCount; ++i) {
        const uint8_t* e = data + 9 + static_cast<size_t>(i) * 24;
        tiles[static_cast<size_t>(i)].x = readI32LE(e);
        tiles[static_cast<size_t>(i)].y = readI32LE(e + 4);
    }

    std::vector<uint8_t> unpacked;
    if (!lzDecompress(data, size, 9 + tableBytes, 2, 1, unpacked) ||
        unpacked.size() < 4 + static_cast<size_t>(tileCount) * 8) {
        img.error = "Failed to decompress .g00 type 2 payload";
        return img;
    }

    if (readI32LE(unpacked.data()) != tileCount) {
        img.error = "Mismatched tile count in .g00 type 2 stream";
        return img;
    }

    int primaryTileIdx = -1;
    for (int32_t i = 0; i < tileCount; ++i) {
        size_t off = 4 + static_cast<size_t>(i) * 8;
        tiles[static_cast<size_t>(i)].offset = readU32LE(unpacked.data() + off);
        tiles[static_cast<size_t>(i)].length = readU32LE(unpacked.data() + off + 4);
        if (primaryTileIdx < 0 && tiles[static_cast<size_t>(i)].length != 0) {
            primaryTileIdx = i;
        }
    }
    if (primaryTileIdx < 0) {
        img.error = "No non-empty tiles in .g00 type 2";
        return img;
    }

    img.rgba.assign(pixelCount * 4, 0);
    const auto& tile = tiles[static_cast<size_t>(primaryTileIdx)];
    size_t pos = tile.offset;
    if (pos + 4 + 0x70 > unpacked.size()) {
        img.error = "Tile offset out of bounds in .g00 type 2";
        return img;
    }

    uint16_t tileType = readU16LE(unpacked.data() + pos);
    uint16_t subCount = readU16LE(unpacked.data() + pos + 2);
    if (tileType != 1) {
        img.error = "Unsupported .g00 type 2 tile subtype";
        return img;
    }
    pos += 4 + 0x70;

    for (uint16_t s = 0; s < subCount; ++s) {
        if (pos + 10 + 0x52 > unpacked.size()) {
            img.error = "Truncated subtile header in .g00 type 2";
            return img;
        }
        int32_t sx = static_cast<int32_t>(readU16LE(unpacked.data() + pos)) + tile.x;
        int32_t sy = static_cast<int32_t>(readU16LE(unpacked.data() + pos + 2)) + tile.y;
        uint16_t sw = readU16LE(unpacked.data() + pos + 6);
        uint16_t sh = readU16LE(unpacked.data() + pos + 8);
        pos += 10 + 0x52;

        size_t subBytes = static_cast<size_t>(sw) * static_cast<size_t>(sh) * 4;
        if (pos + subBytes > unpacked.size()) {
            img.error = "Truncated subtile pixel data in .g00 type 2";
            return img;
        }

        for (uint16_t row = 0; row < sh; ++row) {
            int32_t dy = sy + static_cast<int32_t>(row);
            if (dy < 0 || dy >= static_cast<int32_t>(height)) {
                pos += static_cast<size_t>(sw) * 4;
                continue;
            }
            for (uint16_t col = 0; col < sw; ++col) {
                int32_t dx = sx + static_cast<int32_t>(col);
                const uint8_t* p = unpacked.data() + pos;
                pos += 4;
                if (dx < 0 || dx >= static_cast<int32_t>(width)) continue;
                size_t dstIdx = (static_cast<size_t>(dy) * width + static_cast<size_t>(dx)) * 4;
                // Alpha-composite onto dark canvas or write RGBA directly
                img.rgba[dstIdx + 0] = p[2]; // R
                img.rgba[dstIdx + 1] = p[1]; // G
                img.rgba[dstIdx + 2] = p[0]; // B
                img.rgba[dstIdx + 3] = p[3]; // A
            }
        }
    }

    img.ok = true;
    return img;
}
