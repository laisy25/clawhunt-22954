// Trusted public wrapper for SoftRaster.  This file is protected: the
// candidate must not modify it, and the verifier always rebuilds with its own
// copy.
//
// render_scene() calls the candidate implementation directly.  No runtime
// library is loaded, so a candidate cannot redirect rendering through a
// prebuilt binary, and no verifier state is exposed to the test process.
#include "raster.h"

void render_scene(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {
    softraster_render_impl(scene, rgba, zbuf);
}
