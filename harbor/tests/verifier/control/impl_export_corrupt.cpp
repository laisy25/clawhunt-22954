// Verifier-only negative-control export: the candidate implementation is
// unchanged, but every RGBA and depth byte is corrupted after rendering.
#include "raster.h"

#include <cstddef>

extern "C" void sr_render_impl(const Scene* scene, std::vector<uint8_t>* rgba,
                               std::vector<uint32_t>* zbuf) {
    softraster_render_impl(*scene, *rgba, *zbuf);
    for (size_t i = 0; i < rgba->size(); ++i) {
        (*rgba)[i] = static_cast<uint8_t>((*rgba)[i] ^ 0xA5u);
    }
    for (size_t i = 0; i < zbuf->size(); ++i) {
        (*zbuf)[i] ^= 1u;
    }
}
