// Optimized CPU triangle rasterizer for SoftRaster.
//
// The renderer keeps the exact integer semantics of the specification while
// removing per-pixel work that is linear along a scanline:
//   * edge functions and all attribute/depth numerators are stepped
//     incrementally instead of being recomputed from scratch;
//   * only two edge functions are tracked (the third follows from
//     e0 + e1 + e2 == area);
//   * the depth test happens before colour interpolation/shading, so rejected
//     fragments never pay for attributes or texture fetches;
//   * the 8-bit modulation is a lazily built 256x256 lookup table.
#include "raster.h"
#include "shader.h"

#include <algorithm>
#include <cstdint>
#include <cstring>

namespace {

inline int64_t edge(int64_t ax, int64_t ay, int64_t bx, int64_t by, int64_t cx, int64_t cy) {
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
}

inline int64_t floor_div16(int64_t v) {
    int64_t q = v / 16;
    if ((v % 16) != 0 && v < 0) --q;
    return q;
}

// Exact unsigned n / d for 0 <= n < 2^64 and d > 0, where
// inv = floor((2^64-1) / d).  The reciprocal estimate is at most one below
// the real quotient, so a single multiply-based correction is enough.
inline uint64_t fast_div(uint64_t n, uint64_t d, uint64_t inv) {
    uint64_t q = static_cast<uint64_t>((static_cast<__uint128_t>(n) * inv) >> 64);
    if (static_cast<__uint128_t>(q + 1) * d <= n) ++q;
    return q;
}

// Exact division by a per-triangle constant.  The reciprocal estimate is at
// most one below the true quotient, so one multiply-based correction makes it
// exact for every numerator that fits in 64 bits.
struct Divider {
    uint64_t d;
    uint64_t inv;

    explicit Divider(uint64_t dd) : d(dd), inv(UINT64_MAX / dd) {}

    inline uint64_t operator()(uint64_t n) const { return fast_div(n, d, inv); }
};

inline int64_t floor_div64(int64_t a, int64_t b) {
    // b > 0
    int64_t q = a / b;
    if (a % b < 0) --q;
    return q;
}

inline int64_t ceil_div64(int64_t a, int64_t b) {
    // b > 0
    int64_t q = a / b;
    if (a % b > 0) ++q;
    return q;
}

// Intersect [lo, hi] with the integer t satisfying p + q*t >= 0.
inline bool apply_ge(int64_t p, int64_t q, int64_t& lo, int64_t& hi) {
    if (q == 0) return p >= 0 && lo <= hi;
    if (q > 0) {
        const int64_t v = ceil_div64(-p, q);
        if (v > lo) lo = v;
    } else {
        const int64_t v = floor_div64(p, -q);
        if (v < hi) hi = v;
    }
    return lo <= hi;
}

struct ModTable {
    uint8_t v[256 * 256];
    ModTable() {
        for (int c = 0; c < 256; ++c) {
            for (int t = 0; t < 256; ++t) {
                v[(c << 8) | t] = static_cast<uint8_t>((c * t + 127) / 255);
            }
        }
    }
};

inline const ModTable& mod_table() {
    static const ModTable table;
    return table;
}

}  // namespace

void softraster_render_impl(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {
    const int width = scene.width;
    const int height = scene.height;
    const size_t npix = static_cast<size_t>(width) * static_cast<size_t>(height);
    rgba.resize(npix * 4);
    zbuf.assign(npix, 0xFFFFFFFFu);

    // RGBA is R,G,B,A in memory.  On the little-endian targets used for
    // scoring, a uint32 fill of 0xFF000000 yields R=G=B=0, A=255.
    uint32_t* rgba32 = reinterpret_cast<uint32_t*>(rgba.data());
    std::fill(rgba32, rgba32 + npix, 0xFF000000u);
    uint32_t* zb = zbuf.data();
    const uint8_t* tex = scene.tex.data();
    const ModTable& mod = mod_table();
    std::vector<uint8_t> ucol;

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

        const Divider dv(static_cast<uint64_t>(area));

        const bool z_const = a.z == b.z && b.z == c.z;
        const bool r_const = a.r == b.r && b.r == c.r;
        const bool g_const = a.g == b.g && b.g == c.g;
        const bool b_const = a.b == b.b && b.b == c.b;
        const bool u_const = a.u == b.u && b.u == c.u;
        const bool v_const = a.v == b.v && b.v == c.v;
        const bool flat = z_const && r_const && g_const && b_const;

        const int64_t px = (static_cast<int64_t>(minx) << 4) + 8;
        const int64_t py = (static_cast<int64_t>(miny) << 4) + 8;

        // e0 = edge(b,c,p) weights a, e1 = edge(c,a,p) weights b.
        int64_t e0 = edge(b.x, b.y, c.x, c.y, px, py);
        int64_t e1 = edge(c.x, c.y, a.x, a.y, px, py);
        const int64_t e0dx = -(static_cast<int64_t>(c.y) - b.y) * 16;
        const int64_t e0dy = (static_cast<int64_t>(c.x) - b.x) * 16;
        const int64_t e1dx = -(static_cast<int64_t>(a.y) - c.y) * 16;
        const int64_t e1dy = (static_cast<int64_t>(a.x) - c.x) * 16;

        const int64_t zc = static_cast<int64_t>(c.z);
        const int64_t dz0 = static_cast<int64_t>(a.z) - zc;
        const int64_t dz1 = static_cast<int64_t>(b.z) - zc;
        int64_t zn = zc * area + dz0 * e0 + dz1 * e1;
        const int64_t zdx = dz0 * e0dx + dz1 * e1dx;
        const int64_t zdy = dz0 * e0dy + dz1 * e1dy;

        const int64_t rc = c.r;
        const int64_t dr0 = static_cast<int64_t>(a.r) - rc;
        const int64_t dr1 = static_cast<int64_t>(b.r) - rc;
        int64_t rn = rc * area + dr0 * e0 + dr1 * e1;
        const int64_t rdx = dr0 * e0dx + dr1 * e1dx;
        const int64_t rdy = dr0 * e0dy + dr1 * e1dy;

        const int64_t gc = c.g;
        const int64_t dg0 = static_cast<int64_t>(a.g) - gc;
        const int64_t dg1 = static_cast<int64_t>(b.g) - gc;
        int64_t gn = gc * area + dg0 * e0 + dg1 * e1;
        const int64_t gdx = dg0 * e0dx + dg1 * e1dx;
        const int64_t gdy = dg0 * e0dy + dg1 * e1dy;

        const int64_t bc = c.b;
        const int64_t db0 = static_cast<int64_t>(a.b) - bc;
        const int64_t db1 = static_cast<int64_t>(b.b) - bc;
        int64_t bn = bc * area + db0 * e0 + db1 * e1;
        const int64_t bdx = db0 * e0dx + db1 * e1dx;
        const int64_t bdy = db0 * e0dy + db1 * e1dy;

        const int64_t uc = c.u;
        const int64_t du0 = static_cast<int64_t>(a.u) - uc;
        const int64_t du1 = static_cast<int64_t>(b.u) - uc;
        int64_t un = uc * area + du0 * e0 + du1 * e1;
        const int64_t udx = du0 * e0dx + du1 * e1dx;
        const int64_t udy = du0 * e0dy + du1 * e1dy;

        const int64_t vc = c.v;
        const int64_t dv0 = static_cast<int64_t>(a.v) - vc;
        const int64_t dv1 = static_cast<int64_t>(b.v) - vc;
        int64_t vn = vc * area + dv0 * e0 + dv1 * e1;
        const int64_t vdx = dv0 * e0dx + dv1 * e1dx;
        const int64_t vdy = dv0 * e0dy + dv1 * e1dy;

        // Screen-aligned triangles (as used by full-screen background quads)
        // often have u depending only on x and v depending only on y.  Divide
        // those two coordinates once per column/row instead of once per pixel.
        const bool separable = flat && udy == 0 && vdx == 0;
        if (separable) {
            if (ucol.size() < static_cast<size_t>(width)) ucol.resize(static_cast<size_t>(width));
            int64_t ux = un;
            uint8_t* up = ucol.data();
            for (int x = minx; x <= maxx; ++x, ux += udx) {
                up[x] = static_cast<uint8_t>((dv(static_cast<uint64_t>(ux)) >> 16) & 255);
            }
        }

        const int64_t span_hi = static_cast<int64_t>(maxx) - minx;
        size_t idx = static_cast<size_t>(miny) * width + minx;
        for (int y = miny; y <= maxy; ++y) {
            int64_t lo = 0;
            int64_t hi = span_hi;
            const bool ok = apply_ge(e0, e0dx, lo, hi) && apply_ge(e1, e1dx, lo, hi) &&
                            apply_ge(area - e0 - e1, -(e0dx + e1dx), lo, hi);
            if (ok) {
                const int64_t count = hi - lo + 1;
                size_t ci = idx + static_cast<size_t>(lo);
                if (separable) {
                    const uint8_t* up = ucol.data() + minx + lo;
                    const uint32_t v8 =
                        static_cast<uint32_t>((dv(static_cast<uint64_t>(vn)) >> 16) & 255u);
                    const uint32_t z = a.z;
                    const uint32_t modr = static_cast<uint32_t>(a.r) << 8;
                    const uint32_t modg = static_cast<uint32_t>(a.g) << 8;
                    const uint32_t modb = static_cast<uint32_t>(a.b) << 8;
                    for (int64_t t = 0; t < count; ++t, ++ci, ++up) {
                        if (z < zb[ci]) {
                            const size_t ti = ((static_cast<size_t>(v8) << 8) |
                                               static_cast<size_t>(*up)) *
                                              3;
                            const uint32_t rr = mod.v[modr | tex[ti + 0]];
                            const uint32_t gg = mod.v[modg | tex[ti + 1]];
                            const uint32_t bb = mod.v[modb | tex[ti + 2]];
                            zb[ci] = z;
                            rgba32[ci] = 0xFF000000u | (bb << 16) | (gg << 8) | rr;
                        }
                    }
                } else if (flat) {
                    int64_t cun = un + udx * lo;
                    int64_t cvn = vn + vdx * lo;
                    const uint32_t z = a.z;
                    const uint32_t modr = static_cast<uint32_t>(a.r) << 8;
                    const uint32_t modg = static_cast<uint32_t>(a.g) << 8;
                    const uint32_t modb = static_cast<uint32_t>(a.b) << 8;
                    for (int64_t t = 0; t < count; ++t, ++ci) {
                        if (z < zb[ci]) {
                            const int u = static_cast<int>(
                                dv(static_cast<uint64_t>(cun)) >> 16);
                            const int v = static_cast<int>(
                                dv(static_cast<uint64_t>(cvn)) >> 16);
                            const size_t ti =
                                ((static_cast<size_t>(v & 255) << 8) |
                                 static_cast<size_t>(u & 255)) *
                                3;
                            const uint32_t rr = mod.v[modr | tex[ti + 0]];
                            const uint32_t gg = mod.v[modg | tex[ti + 1]];
                            const uint32_t bb = mod.v[modb | tex[ti + 2]];
                            zb[ci] = z;
                            rgba32[ci] = 0xFF000000u | (bb << 16) | (gg << 8) | rr;
                        }
                        cun += udx;
                        cvn += vdx;
                    }
                } else {
                    int64_t czn = zn + zdx * lo;
                    int64_t crn = rn + rdx * lo;
                    int64_t cgn = gn + gdx * lo;
                    int64_t cbn = bn + bdx * lo;
                    int64_t cun = un + udx * lo;
                    int64_t cvn = vn + vdx * lo;
                    for (int64_t t = 0; t < count; ++t, ++ci) {
                        const uint32_t z =
                            z_const ? a.z
                                    : static_cast<uint32_t>(
                                          dv(static_cast<uint64_t>(czn)));
                        if (z < zb[ci]) {
                            const int r =
                                r_const ? static_cast<int>(a.r)
                                        : static_cast<int>(
                                              dv(static_cast<uint64_t>(crn)));
                            const int g =
                                g_const ? static_cast<int>(a.g)
                                        : static_cast<int>(
                                              dv(static_cast<uint64_t>(cgn)));
                            const int bl =
                                b_const ? static_cast<int>(a.b)
                                        : static_cast<int>(
                                              dv(static_cast<uint64_t>(cbn)));
                            const int u =
                                u_const ? static_cast<int>(static_cast<uint32_t>(a.u) >> 16)
                                        : static_cast<int>(
                                              dv(static_cast<uint64_t>(cun)) >>
                                              16);
                            const int v =
                                v_const ? static_cast<int>(static_cast<uint32_t>(a.v) >> 16)
                                        : static_cast<int>(
                                              dv(static_cast<uint64_t>(cvn)) >>
                                              16);
                            const size_t ti =
                                ((static_cast<size_t>(v & 255) << 8) |
                                 static_cast<size_t>(u & 255)) *
                                3;
                            const uint32_t rr = mod.v[(r << 8) | tex[ti + 0]];
                            const uint32_t gg = mod.v[(g << 8) | tex[ti + 1]];
                            const uint32_t bb = mod.v[(bl << 8) | tex[ti + 2]];
                            zb[ci] = z;
                            rgba32[ci] = 0xFF000000u | (bb << 16) | (gg << 8) | rr;
                        }
                        czn += zdx;
                        crn += rdx;
                        cgn += gdx;
                        cbn += bdx;
                        cun += udx;
                        cvn += vdx;
                    }
                }
            }
            e0 += e0dy;
            e1 += e1dy;
            zn += zdy;
            rn += rdy;
            gn += gdy;
            bn += bdy;
            un += udy;
            vn += vdy;
            idx += static_cast<size_t>(width);
        }
    }
}
