// Reference optimized rasterizer for SoftRaster (probe).
// Bit-exact with the baseline.  Combines:
//   * exact scanline spans derived from the three edge half-planes,
//   * incremental edge functions and depth numerators,
//   * a depth test that compares the un-normalized numerator (no division),
//   * round-up reciprocal multiplication for the remaining exact divisions,
//   * a lookup table for the 8-bit modulate.
#include "raster.h"

#include <algorithm>
#include <cstdint>
#include <vector>

namespace {

inline int64_t edge(int64_t ax, int64_t ay, int64_t bx, int64_t by, int64_t cx, int64_t cy) {
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
}

inline int64_t floor_div16(int64_t v) {
    int64_t q = v / 16;
    if ((v % 16) != 0 && v < 0) --q;
    return q;
}

// Exact unsigned division by an invariant divisor for numerators < 2^54.
// l = ceil(log2(d)); m = floor(2^(64+l)/d) + 1; then floor(n*m/2^(64+l))
// equals floor(n/d) for every 0 <= n < 2^54.
struct Divider {
    unsigned __int128 magic;
    int shift;
};

Divider make_divider(uint64_t d) {
    Divider r;
    int l = (d <= 1) ? 0 : (64 - __builtin_clzll(d - 1));
    r.shift = 64 + l;
    r.magic = ((static_cast<unsigned __int128>(1) << r.shift) / d) + 1;
    return r;
}

inline uint64_t divide(uint64_t n, const Divider& dv) {
    return static_cast<uint64_t>((static_cast<unsigned __int128>(n) * dv.magic) >> dv.shift);
}

uint8_t* make_mod_table() {
    static std::vector<uint8_t> table;
    if (table.empty()) {
        table.resize(256 * 256);
        for (int a = 0; a < 256; ++a) {
            for (int b = 0; b < 256; ++b) {
                table[a * 256 + b] = static_cast<uint8_t>((a * b + 127) / 255);
            }
        }
    }
    return table.data();
}

}  // namespace

static void reference_render_scene(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {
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
    const uint8_t* modtab = make_mod_table();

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

        const uint64_t uarea = static_cast<uint64_t>(area);
        const Divider area_div = make_divider(uarea);

        const int64_t de0 = -16 * (static_cast<int64_t>(c.y) - b.y);
        const int64_t de1 = -16 * (static_cast<int64_t>(a.y) - c.y);
        const int64_t de2 = -16 * (static_cast<int64_t>(b.y) - a.y);
        const int64_t dzn = a.z * de0 + b.z * de1 + c.z * de2;

        for (int y = miny; y <= maxy; ++y) {
            const int64_t py = (static_cast<int64_t>(y) << 4) + 8;
            const int64_t px = (static_cast<int64_t>(minx) << 4) + 8;
            int64_t e0 = edge(b.x, b.y, c.x, c.y, px, py);
            int64_t e1 = edge(c.x, c.y, a.x, a.y, px, py);
            int64_t e2 = edge(a.x, a.y, b.x, b.y, px, py);

            // Intersect the bbox row with the three edge half-planes to get
            // the exact covered span [x0, x1].
            int x0 = minx;
            int x1 = maxx;
            bool empty = false;
            const int64_t es[3] = {e0, e1, e2};
            const int64_t des[3] = {de0, de1, de2};
            for (int k = 0; k < 3 && !empty; ++k) {
                const int64_t e = es[k];
                const int64_t de = des[k];
                if (de > 0) {
                    if (e < 0) {
                        const int64_t skip = (-e + de - 1) / de;
                        x0 = std::max(x0, minx + static_cast<int>(skip));
                    }
                } else if (de < 0) {
                    if (e < 0) {
                        empty = true;
                    } else {
                        x1 = std::min(x1, minx + static_cast<int>(e / (-de)));
                    }
                } else if (e < 0) {
                    empty = true;
                }
            }
            if (empty || x0 > x1) continue;

            const int64_t dx = x0 - minx;
            e0 += de0 * dx;
            e1 += de1 * dx;
            e2 += de2 * dx;
            int64_t zn = a.z * e0 + b.z * e1 + c.z * e2;

            for (int x = x0; x <= x1; ++x) {
                const size_t idx = static_cast<size_t>(y) * width + x;
                // z = zn / area with area > 0, so z < zbuf iff zn < zbuf * area.
                if (static_cast<uint64_t>(zn) < static_cast<uint64_t>(zbuf[idx]) * uarea) {
                    const int r = static_cast<int>(divide(a.r * e0 + b.r * e1 + c.r * e2, area_div));
                    const int g = static_cast<int>(divide(a.g * e0 + b.g * e1 + c.g * e2, area_div));
                    const int bl = static_cast<int>(divide(a.b * e0 + b.b * e1 + c.b * e2, area_div));
                    const int u = static_cast<int>(divide(a.u * e0 + b.u * e1 + c.u * e2, area_div) >> 16);
                    const int v = static_cast<int>(divide(a.v * e0 + b.v * e1 + c.v * e2, area_div) >> 16);
                    const size_t ti = (static_cast<size_t>(v & 255) << 8 | static_cast<size_t>(u & 255)) * 3;
                    zbuf[idx] = static_cast<uint32_t>(divide(static_cast<uint64_t>(zn), area_div));
                    rgba[idx * 4 + 0] = modtab[r * 256 + tex[ti + 0]];
                    rgba[idx * 4 + 1] = modtab[g * 256 + tex[ti + 1]];
                    rgba[idx * 4 + 2] = modtab[bl * 256 + tex[ti + 2]];
                }
                e0 += de0;
                e1 += de1;
                e2 += de2;
                zn += dzn;
            }
        }
    }
}

// Verifier-only negative control: correct reference output with a
// deterministic corruption of every RGBA and depth byte.
void softraster_render_impl(const Scene& scene, std::vector<uint8_t>& rgba,
                            std::vector<uint32_t>& zbuf) {
    reference_render_scene(scene, rgba, zbuf);
    for (size_t i = 0; i < rgba.size(); ++i) {
        rgba[i] = static_cast<uint8_t>(rgba[i] ^ 0xA5u);
    }
    for (size_t i = 0; i < zbuf.size(); ++i) {
        zbuf[i] ^= 1u;
    }
}
