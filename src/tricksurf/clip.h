#pragma once
#include <string_view>
#include <cstdint>

// Fits in the editor header's ten reserved words. Positions are alignments
// within the available screen rectangle, -101 retains the profile setting.
struct HudLayout
{
    int16_t align[6] = {-101, -101, -101, -101, -101, -101};
    int32_t colors[3] = {-1, -1, -1};
    int16_t scale[3] = {100, 100, 100};
    int16_t opacity = 100, spacing = 100, font = 0;
    // Last word of the live control header. One bit per shutter sample.
    uint32_t frozen_samples = 0;
    bool valid() const
    {
        for (auto v : align)
            if (v < -101 || v > 100) return false;
        for (auto v : colors)
            if (v < -1 || v > 0xffffff) return false;
        for (auto v : scale)
            if (v < 50 || v > 200) return false;
        return opacity >= 0 && opacity <= 100 && spacing >= 50 && spacing <= 200 && font >= 0 && font <= 4;
    }
};
static_assert(sizeof(HudLayout) == 40);

// Shared by the portable playlist reader and the private capture API.
// Only plain values cross the DLL boundary. -1 inherits the movie profile.
enum HudTheme { HUD_CLASSIC, HUD_GLACIER, HUD_MONO, HUD_EMBER };
inline int tricksurf_theme_index(std::string_view name)
{
    if (name == "glacier") return HUD_GLACIER;
    if (name == "mono") return HUD_MONO;
    if (name == "ember") return HUD_EMBER;
    if (name == "classic") return HUD_CLASSIC;
    return -1;
}

struct ClipStyle
{
    int theme = -1, accent = -1;
    int title_enabled = -1, velo_enabled = -1, input_enabled = -1;
    int fade_in_ms = -1, fade_out_ms = -1;
};
