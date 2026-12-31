// Deterministic procedural scene generator, bit-exact checksum and wall-clock
// harness for SoftRaster.  The verifier rebuilds this file from its own trusted
// copy and links it against the candidate's renderer, so candidate changes to
// this file are ignored during scoring.
#include "raster.h"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

namespace {

uint64_t g_state = 0;

uint32_t next_u32() {
    g_state = g_state * 6364136223846793005ULL + 1442695040888963407ULL;
    return static_cast<uint32_t>(g_state >> 32);
}

int rand_range(int lo, int hi) {
    if (hi <= lo) return lo;
    return lo + static_cast<int>(next_u32() % static_cast<uint32_t>(hi - lo + 1));
}

void make_texture(std::vector<uint8_t>& tex, uint32_t seed) {
    tex.resize(256 * 256 * 3);
    for (int y = 0; y < 256; ++y) {
        for (int x = 0; x < 256; ++x) {
            size_t i = (static_cast<size_t>(y) * 256 + x) * 3;
            tex[i + 0] = static_cast<uint8_t>((x * 3 + y * 5 + seed * 17) & 255);
            tex[i + 1] = static_cast<uint8_t>(((x ^ y) * 7 + seed * 31) & 255);
            tex[i + 2] = static_cast<uint8_t>(((x * x + y * 13) ^ (seed * 64)) & 255);
        }
    }
}

Vertex make_vertex(int x, int y, uint32_t z, int u, int v, uint32_t color) {
    Vertex p;
    p.x = x;
    p.y = y;
    p.z = z;
    p.u = u;
    p.v = v;
    p.r = static_cast<uint8_t>((color >> 16) & 255);
    p.g = static_cast<uint8_t>((color >> 8) & 255);
    p.b = static_cast<uint8_t>(color & 255);
    return p;
}

Scene make_scene(uint32_t seed, int width, int height, int count) {
    g_state = (static_cast<uint64_t>(seed) * 0x9E3779B97F4A7C15ULL) ^ 0xA5A5A5A5A5A5A5A5ULL;
    Scene s;
    s.width = width;
    s.height = height;
    make_texture(s.tex, seed);
    s.tris.reserve(static_cast<size_t>(count) + 2);

    const uint32_t far = 0xFFFFFF;
    Triangle bg;
    bg.v[0] = make_vertex(0, 0, far, 0, 0, 0x202020);
    bg.v[1] = make_vertex(width * 16, 0, far, 0xFFFFFF, 0, 0x202020);
    bg.v[2] = make_vertex(0, height * 16, far, 0, 0xFFFFFF, 0x202020);
    s.tris.push_back(bg);
    Triangle bg2;
    bg2.v[0] = make_vertex(width * 16, 0, far, 0xFFFFFF, 0, 0x202020);
    bg2.v[1] = make_vertex(width * 16, height * 16, far, 0xFFFFFF, 0xFFFFFF, 0x202020);
    bg2.v[2] = make_vertex(0, height * 16, far, 0, 0xFFFFFF, 0x202020);
    s.tris.push_back(bg2);

    const int radius = std::max(8, width / 5);
    for (int i = 0; i < count; ++i) {
        const int cx = rand_range(0, width - 1);
        const int cy = rand_range(0, height - 1);
        const int r = rand_range(radius / 8, radius);
        Triangle t;
        for (int k = 0; k < 3; ++k) {
            int x = std::clamp(cx + rand_range(-r, r), 0, width - 1);
            int y = std::clamp(cy + rand_range(-r, r), 0, height - 1);
            uint32_t color = next_u32() & 0xFFFFFF;
            int u = rand_range(0, 0xFFFFFF);
            int v = rand_range(0, 0xFFFFFF);
            uint32_t z = next_u32() & 0xFFFFFF;
            t.v[k] = make_vertex(x * 16, y * 16, z, u, v, color);
        }
        s.tris.push_back(t);
    }
    return s;
}

uint64_t fnv1a(const void* data, size_t n) {
    const uint8_t* p = static_cast<const uint8_t*>(data);
    uint64_t h = 1469598103934665603ULL;
    for (size_t i = 0; i < n; ++i) {
        h ^= p[i];
        h *= 1099511628211ULL;
    }
    return h;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 5) {
        std::fprintf(stderr, "usage: srbench <seed> <width> <height> <triangles> [reps]\n");
        return 2;
    }
    const uint32_t seed = static_cast<uint32_t>(std::strtoul(argv[1], nullptr, 10));
    const int width = std::atoi(argv[2]);
    const int height = std::atoi(argv[3]);
    const int count = std::atoi(argv[4]);
    const int reps = argc > 5 ? std::atoi(argv[5]) : 5;
    if (width <= 0 || height <= 0 || count < 0 || reps < 1) {
        std::fprintf(stderr, "invalid arguments\n");
        return 2;
    }

    Scene scene = make_scene(seed, width, height, count);
    std::vector<uint8_t> rgba;
    std::vector<uint32_t> zbuf;
    std::vector<double> times;
    for (int i = 0; i < reps; ++i) {
        auto t0 = std::chrono::steady_clock::now();
        render_scene(scene, rgba, zbuf);
        auto t1 = std::chrono::steady_clock::now();
        times.push_back(std::chrono::duration<double>(t1 - t0).count());
    }
    std::sort(times.begin(), times.end());
    const uint64_t rgba_hash = fnv1a(rgba.data(), rgba.size());
    const uint64_t depth_hash = fnv1a(zbuf.data(), zbuf.size() * sizeof(uint32_t));

    std::printf("{\"seed\": %u, \"width\": %d, \"height\": %d, \"triangles\": %d, "
                "\"median_sec\": %.9f, \"min_sec\": %.9f, \"rgba_fnv1a\": \"%016llx\", "
                "\"depth_fnv1a\": \"%016llx\"}\n",
                seed, width, height, count, times[times.size() / 2], times.front(),
                static_cast<unsigned long long>(rgba_hash),
                static_cast<unsigned long long>(depth_hash));
    return 0;
}
