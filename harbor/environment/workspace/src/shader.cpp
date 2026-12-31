// Baseline fragment shader, kept in its own translation unit so that the
// measurement reflects the cost of a real function call plus texture fetch.
#include "shader.h"

#include <cstddef>

uint32_t shade_fragment(const uint8_t* tex, int r, int g, int b, int u, int v) {
    const size_t ti = (static_cast<size_t>(v & 255) << 8 | static_cast<size_t>(u & 255)) * 3;
    const uint32_t rr = static_cast<uint32_t>((r * tex[ti + 0] + 127) / 255);
    const uint32_t gg = static_cast<uint32_t>((g * tex[ti + 1] + 127) / 255);
    const uint32_t bb = static_cast<uint32_t>((b * tex[ti + 2] + 127) / 255);
    return (rr << 16) | (gg << 8) | bb;
}
