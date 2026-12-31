// Trusted public wrapper for SoftRaster.  This file is protected: the
// candidate must not modify it, and the verifier always rebuilds with its own
// copy.
//
// render_scene() calls the candidate implementation and, when the verifier has
// set SOFTRaster_AUDIT_PATH / SOFTRaster_AUDIT_NONCE, appends the per-run nonce
// to the audit log.  The verifier uses this to confirm that a candidate test
// actually executed the renderer.
#include "raster.h"

#include <cstdio>
#include <cstdlib>

namespace {

void audit_render_call() {
    const char* path = std::getenv("SOFTRaster_AUDIT_PATH");
    const char* nonce = std::getenv("SOFTRaster_AUDIT_NONCE");
    if (path == nullptr || nonce == nullptr || *path == '\0' || *nonce == '\0') {
        return;
    }
    std::FILE* log = std::fopen(path, "a");
    if (log == nullptr) {
        return;
    }
    std::fprintf(log, "%s\n", nonce);
    std::fclose(log);
}

}  // namespace

void render_scene(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {
    softraster_render_impl(scene, rgba, zbuf);
    audit_render_call();
}
