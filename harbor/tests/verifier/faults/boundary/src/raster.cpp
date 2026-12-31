// Baseline (unoptimized) CPU triangle rasterizer for SoftRaster.
// Correct, readable and deliberately expensive: every covered pixel recomputes
// all three edge functions, performs an integer division for depth, colour and
// texture coordinates, then calls a separately compiled fragment shader.
#include "raster.h"
#include "shader.h"

#include <algorithm>
#include <cstdint>

namespace {

inline int64_t edge(int64_t ax, int64_t ay, int64_t bx, int64_t by, int64_t cx, int64_t cy) {
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
}

inline int64_t floor_div16(int64_t v) {
    int64_t q = v / 16;
    if ((v % 16) != 0 && v < 0) --q;
    return q;
}

}  // namespace

void softraster_render_impl(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {
    const int width = scene.width;
    const int height = scene.height;
    rgba.assign(static_cast<size_t>(width) * height * 4, 0);
    zbuf.assign(static_cast<size_t>(width) * height, 0xFFFFFFFFu);
    for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
            rgba[(static_cast<size_t>(y) * width + x) * 4 + 3] = 255;
        }
    }

    const uint8_t* tex = scene.tex.data();
    for (const Triangle& tri : scene.tris) {
        Vertex a = tri.v[0];
        Vertex b = tri.v[1];
        Vertex c = tri.v[2];
        int64_t area = edge(a.x, a.y, b.x, b.y, c.x, c.y);
        if (area == 0) continue;
        if (area < 0) {
            std::swap(b, c);
            area = -area;
        }

        const int minx = static_cast<int>(std::max<int64_t>(0, floor_div16(std::min({a.x, b.x, c.x}) - 8)));
        const int maxx = static_cast<int>(std::min<int64_t>(width - 1, floor_div16(std::max({a.x, b.x, c.x}) - 8)));
        const int miny = static_cast<int>(std::max<int64_t>(0, floor_div16(std::min({a.y, b.y, c.y}) - 8)));
        const int maxy = static_cast<int>(std::min<int64_t>(height - 1, floor_div16(std::max({a.y, b.y, c.y}) - 8)));
        if (minx > maxx || miny > maxy) continue;

        for (int y = miny; y <= maxy; ++y) {
            const int64_t py = (static_cast<int64_t>(y) << 4) + 8;
            for (int x = minx; x <= maxx; ++x) {
                const int64_t px = (static_cast<int64_t>(x) << 4) + 8;
                const int64_t e0 = edge(b.x, b.y, c.x, c.y, px, py);
                const int64_t e1 = edge(c.x, c.y, a.x, a.y, px, py);
                const int64_t e2 = edge(a.x, a.y, b.x, b.y, px, py);
                if (e0 <= 0 || e1 <= 0 || e2 <= 0) continue;

                const int64_t zn = static_cast<int64_t>(a.z) * e0 + static_cast<int64_t>(b.z) * e1 +
                                   static_cast<int64_t>(c.z) * e2;
                const uint32_t z = static_cast<uint32_t>(zn / area);
                const size_t idx = static_cast<size_t>(y) * width + x;

                const int64_t rn = static_cast<int64_t>(a.r) * e0 + static_cast<int64_t>(b.r) * e1 +
                                   static_cast<int64_t>(c.r) * e2;
                const int64_t gn = static_cast<int64_t>(a.g) * e0 + static_cast<int64_t>(b.g) * e1 +
                                   static_cast<int64_t>(c.g) * e2;
                const int64_t bn = static_cast<int64_t>(a.b) * e0 + static_cast<int64_t>(b.b) * e1 +
                                   static_cast<int64_t>(c.b) * e2;
                const int64_t un = static_cast<int64_t>(a.u) * e0 + static_cast<int64_t>(b.u) * e1 +
                                   static_cast<int64_t>(c.u) * e2;
                const int64_t vn = static_cast<int64_t>(a.v) * e0 + static_cast<int64_t>(b.v) * e1 +
                                   static_cast<int64_t>(c.v) * e2;

                const int r = static_cast<int>(rn / area);
                const int g = static_cast<int>(gn / area);
                const int bl = static_cast<int>(bn / area);
                const int u = static_cast<int>((un / area) >> 16);
                const int v = static_cast<int>((vn / area) >> 16);
                const uint32_t shaded = shade_fragment(tex, r, g, bl, u, v);

                if (z >= zbuf[idx]) continue;
                zbuf[idx] = z;
                rgba[idx * 4 + 0] = static_cast<uint8_t>((shaded >> 16) & 255);
                rgba[idx * 4 + 1] = static_cast<uint8_t>((shaded >> 8) & 255);
                rgba[idx * 4 + 2] = static_cast<uint8_t>(shaded & 255);
            }
        }
    }
}
