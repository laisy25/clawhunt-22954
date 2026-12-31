// Runtime export compiled into bin/libsoftraster.so by the verifier.
// Normal version: calls the candidate implementation unchanged.
#include "raster.h"

extern "C" void sr_render_impl(const Scene* scene, std::vector<uint8_t>* rgba,
                               std::vector<uint32_t>* zbuf) {
    softraster_render_impl(*scene, *rgba, *zbuf);
}
