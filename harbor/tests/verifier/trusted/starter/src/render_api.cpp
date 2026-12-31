// Trusted public wrapper for SoftRaster.  This file is protected: the
// candidate must not modify it, and the verifier always rebuilds with its own
// copy.
//
// render_scene() calls the candidate implementation directly and, when the
// verifier sets SOFTRaster_AUDIT_PATH / SOFTRaster_AUDIT_NONCE, appends the
// per-run random nonce to the audit log.  There is no runtime library loading
// here, so a candidate cannot redirect rendering through a prebuilt binary.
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
