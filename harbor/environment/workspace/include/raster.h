// SoftRaster probe - common scene and API definitions.
// Geometry is 16.4 fixed point; texture coordinates are 16.16 fixed point.
#ifndef SOFTRASER_PROBE_RASTER_H
#define SOFTRASER_PROBE_RASTER_H

#include <cstdint>
#include <vector>

struct Vertex {
    int32_t x;   // Q12.4
    int32_t y;   // Q12.4
    uint32_t z;  // 24-bit depth, smaller is closer
    int32_t u;   // Q16.16, 0..(256*65536 - 1)
    int32_t v;   // Q16.16, 0..(256*65536 - 1)
    uint8_t r, g, b;
};

struct Triangle {
    Vertex v[3];
};

struct Scene {
    int width;
    int height;
    std::vector<Triangle> tris;
    std::vector<uint8_t> tex;  // 256*256*3 RGB
};

// Public entry point.  Implemented by the protected wrapper in
// src/render_api.cpp; callers (the harness and tests) use render_scene().
void render_scene(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf);

// Implementation entry point.  The candidate implements this in src/**.  Tests
// must not call it directly: they must go through render_scene() so that the
// trusted wrapper can record the call.
void softraster_render_impl(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf);

#endif  // SOFTRASER_PROBE_RASTER_H
