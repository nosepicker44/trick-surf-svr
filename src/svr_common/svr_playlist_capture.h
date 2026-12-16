#pragma once
#include "svr_api.h"
#include "../tricksurf/clip.h"

// Private API between the bundled standalone and capture DLLs.
extern "C" SVR_API bool svr_playlist_start(const char* staging_path, const char* profile, SvrStartMovieData* data);
extern "C" SVR_API bool svr_playlist_set_layout(const HudLayout* layout);
extern "C" SVR_API bool svr_playlist_begin_clip_v2(const wchar_t* text, unsigned title_chars,
                                                    unsigned long long frames, const ClipStyle* style);
// Takes ownership of the current render-target reference, including on failure.
extern "C" SVR_API bool svr_playlist_frame(IUnknown* target, const float velocity[3],
                                           SvrButtons buttons, int subsample, bool first);
extern "C" SVR_API bool svr_playlist_frame_v3(IUnknown* target, const float velocity[3], SvrButtons buttons,
                                              int subsample, bool first, bool reuse_scene);
extern "C" SVR_API bool svr_playlist_encode_ok();

// Editor-only path through the same spatial/temporal shaders and Direct2D HUD.
// Fixed-width values are also serialized by tricksurf/engine.py.
struct SvrPreviewStyle
{
    ClipStyle style;
    uint32_t frame, frames;
    int fps, samples;
    float exposure;
    int velocity, key_scale;
    uint32_t title_chars;
    float emphasis[9];
};
static_assert(sizeof(SvrPreviewStyle) == 96);
extern "C" SVR_API void svr_preview_enable();
extern "C" SVR_API bool svr_preview_start(IUnknown* target);
extern "C" SVR_API bool svr_preview_prepare(const SvrPreviewStyle* settings, const wchar_t* credit);
extern "C" SVR_API bool svr_preview_pixels(unsigned char* bgra, unsigned capacity, unsigned* width, unsigned* height);
extern "C" SVR_API void svr_preview_close();
