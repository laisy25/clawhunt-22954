#ifndef SOFTRASER_SHADER_H
#define SOFTRASER_SHADER_H

#include <cstdint>

// Nearest-neighbour texture fetch plus the 8-bit modulate
// channel = (vertex_channel * texel + 127) / 255.  Returns 0xRRGGBB.
uint32_t shade_fragment(const uint8_t* tex, int r, int g, int b, int u, int v);

#endif  // SOFTRASER_SHADER_H
