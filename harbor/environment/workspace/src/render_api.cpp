// Trusted public wrapper for SoftRaster.  This file is protected: the
// candidate must not modify it, and the verifier always rebuilds with its own
// copy.
//
// render_scene() calls the implementation through ./bin/libsoftraster.so when
// that runtime library is present (the verifier builds one per evaluation
// case), and falls back to the in-process implementation otherwise (ordinary
// `make` builds).  The wrapper then appends the per-run random nonce to the
// audit log when the verifier sets SOFTRaster_AUDIT_PATH / NONCE.
//
// The negative-control run keeps the candidate source unchanged and replaces
// only this runtime library with an export that corrupts its output, so a test
// cannot pass the control by inspecting source hashes.
#include "raster.h"

#include <cstdio>
#include <cstdlib>
#include <dlfcn.h>

namespace {

using RenderFn = void (*)(const Scene*, std::vector<uint8_t>*, std::vector<uint32_t>*);

RenderFn load_runtime() {
    void* handle = dlopen("./bin/libsoftraster.so", RTLD_NOW | RTLD_LOCAL);
    if (handle == nullptr) {
        return nullptr;
    }
    return reinterpret_cast<RenderFn>(dlsym(handle, "sr_render_impl"));
}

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

const RenderFn kRuntime = load_runtime();

}  // namespace

void render_scene(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {
    if (kRuntime != nullptr) {
        kRuntime(&scene, &rgba, &zbuf);
    } else {
        softraster_render_impl(scene, rgba, zbuf);
    }
    audit_render_call();
}
