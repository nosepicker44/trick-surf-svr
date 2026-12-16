#include "proc_priv.h"
#include "proc_state.h"

// Profile loading.

// Names for ini.
OptStrIntMapping VELO_FONT_WEIGHT_TABLE[] =
{
    OptStrIntMapping { "thin", DWRITE_FONT_WEIGHT_THIN },
    OptStrIntMapping { "extralight", DWRITE_FONT_WEIGHT_EXTRA_LIGHT },
    OptStrIntMapping { "light", DWRITE_FONT_WEIGHT_LIGHT },
    OptStrIntMapping { "semilight", DWRITE_FONT_WEIGHT_SEMI_LIGHT },
    OptStrIntMapping { "normal", DWRITE_FONT_WEIGHT_NORMAL },
    OptStrIntMapping { "medium", DWRITE_FONT_WEIGHT_MEDIUM },
    OptStrIntMapping { "semibold", DWRITE_FONT_WEIGHT_SEMI_BOLD },
    OptStrIntMapping { "bold", DWRITE_FONT_WEIGHT_BOLD },
    OptStrIntMapping { "extrabold", DWRITE_FONT_WEIGHT_EXTRA_BOLD },
    OptStrIntMapping { "black", DWRITE_FONT_WEIGHT_BLACK },
    OptStrIntMapping { "extrablack", DWRITE_FONT_WEIGHT_EXTRA_BLACK },
};

// Names for ini.
OptStrIntMapping VELO_FONT_STYLE_TABLE[] =
{
    OptStrIntMapping { "normal", DWRITE_FONT_STYLE_NORMAL },
    OptStrIntMapping { "italic", DWRITE_FONT_STYLE_ITALIC },
    OptStrIntMapping { "extraitalic", DWRITE_FONT_STYLE_OBLIQUE },
};

// Names for ini.
OptStrIntMapping VELO_ANCHOR_TABLE[] =
{
    OptStrIntMapping { "left", PROC_VELO_ANCHOR_LEFT },
    OptStrIntMapping { "center", PROC_VELO_ANCHOR_CENTER },
    OptStrIntMapping { "right", PROC_VELO_ANCHOR_RIGHT },
};

// Names for ini.
OptStrIntMapping VELO_LENGTH_TABLE[] =
{
    OptStrIntMapping { "xy", PROC_VELO_LENGTH_XY },
    OptStrIntMapping { "xyz", PROC_VELO_LENGTH_XYZ },
    OptStrIntMapping { "z", PROC_VELO_LENGTH_Z },
};

// Names for ini.
// Should be synchronized with encoder_render.cpp.
const char* VIDEO_ENCODER_TABLE[] =
{
    "libx264",
    "libx264_444",
    "dnxhr",
};

// Names for ini.
// Should be synchronized with encoder_render.cpp.
const char* AUDIO_ENCODER_TABLE[] =
{
    "aac",
};

OptStrIntMapping HUD_THEME_TABLE[] = {
    { "classic", HUD_CLASSIC }, { "glacier", HUD_GLACIER }, { "mono", HUD_MONO }, { "ember", HUD_EMBER }
};
OptStrIntMapping INPUT_STYLE_TABLE[] = { { "arrows", 0 }, { "tricksurf", 1 } };
OptStrIntMapping VELO_STYLE_TABLE[] = { { "classic", 0 }, { "tricksurf", 1 } };

// Names for ini and ffmpeg.
const char* X264_PRESET_TABLE[] =
{
    "ultrafast",
    "superfast",
    "veryfast",
    "faster",
    "fast",
    "medium",
    "slow",
    "slower",
    "veryslow",
};

// Names for ini.
// Should be synchronized with encoder_render.cpp.
const char* DNXHR_PROFILE_TABLE[] =
{
    "lb",
    "sq",
    "hq",
};

bool ProcState::movie_init()
{
    return true;
}

void ProcState::movie_free_static()
{
}

void ProcState::movie_free_dynamic()
{
}

bool ProcState::movie_start()
{
    return true;
}

void ProcState::movie_end()
{
}

void ProcState::movie_setup_params()
{
    D3D11_TEXTURE2D_DESC tex_desc;
    svr_game_texture.tex->GetDesc(&tex_desc);

    source_width = movie_width = tex_desc.Width;
    source_height = movie_height = tex_desc.Height;
    // Only the 1440p playlist preset requests a 4:3 spatial resolve. Respect custom sizes.
    if (playlist_capture && movie_profile.playlist_downsample && movie_profile.mosample_enabled &&
        source_width == 2560 && source_height == 1440)
    {
        movie_width = 1920;
        movie_height = 1080;
    }
}

void ProcState::movie_setup_default_profile()
{
    movie_profile = {};

    movie_profile.video_fps = 60;
    movie_profile.video_encoder = "dnxhr";
    movie_profile.video_x264_crf = 15;
    movie_profile.video_x264_preset = "ultrafast";
    movie_profile.video_x264_intra = 0;
    movie_profile.video_dnxhr_profile = "hq";

    movie_profile.audio_enabled = 0;
    movie_profile.audio_encoder = "aac";

    movie_profile.lagcomp_override = 0.1f;

    movie_profile.mosample_enabled = 0;
    movie_profile.mosample_mult = 60;
    movie_profile.mosample_exposure = 0.5f;

    movie_profile.velo_enabled = 0;
    movie_profile.title_enabled = 1;
    movie_profile.hud_accent_rgb = -1;
    SVR_COPY_STRING("Segoe UI", movie_profile.velo_font);
    movie_profile.velo_font_size = 48;
    movie_profile.velo_font_color = { 200, 200, 200,255 };
    movie_profile.velo_font_border_color = { 0, 0, 0,255 };
    movie_profile.velo_font_border_size = 0;
    movie_profile.velo_shadow_offset = 0;
    movie_profile.velo_font_style = DWRITE_FONT_STYLE_NORMAL;
    movie_profile.velo_font_weight = DWRITE_FONT_WEIGHT_NORMAL;
    movie_profile.velo_align = { 0, 90 };
    movie_profile.velo_anchor = PROC_VELO_ANCHOR_CENTER;
    movie_profile.velo_length = PROC_VELO_LENGTH_XY;
    movie_profile.velo_fps = 20;

    movie_profile.input_enabled = 0;
    movie_profile.input_align = { 0, 50 };
    movie_profile.input_scale = 100;
    movie_profile.input_active_color = { 200, 200, 200, 255 };
    movie_profile.input_inactive_color = { 50, 50, 50, 255 };
}

bool ProcState::movie_load_profile(const char* name)
{
    char full_profile_path[MAX_PATH];
    SVR_SNPRINTF(full_profile_path, "%s\\data\\profiles\\%s.ini", svr_resource_path, name);

    bool ret = false;

    SvrIniSection ini_root = {};

    if (!svr_ini_load(full_profile_path, &ini_root))
    {
        svr_console_msg_and_log("ERROR: Could not load profile %s\n", full_profile_path);
        goto rfail;
    }

    ret = true;

    ret &= OPT_S32(&ini_root, "video_fps", 1, 1000, &movie_profile.video_fps);
    ret &= OPT_STR_LIST(&ini_root, "video_encoder", VIDEO_ENCODER_TABLE, &movie_profile.video_encoder);
    ret &= OPT_S32(&ini_root, "video_x264_crf", 0, 52, &movie_profile.video_x264_crf);
    ret &= OPT_STR_LIST(&ini_root, "video_x264_preset", X264_PRESET_TABLE, &movie_profile.video_x264_preset);
    ret &= OPT_BOOL(&ini_root, "video_x264_intra", &movie_profile.video_x264_intra);
    ret &= OPT_STR_LIST(&ini_root, "video_dnxhr_profile", DNXHR_PROFILE_TABLE, &movie_profile.video_dnxhr_profile);
    ret &= OPT_BOOL(&ini_root, "audio_enabled", &movie_profile.audio_enabled);
    ret &= OPT_STR_LIST(&ini_root, "audio_encoder", AUDIO_ENCODER_TABLE, &movie_profile.audio_encoder);

    ret &= OPT_FLOAT(&ini_root, "lagcomp_override", 0.0f, 0.2f, &movie_profile.lagcomp_override);

    ret &= OPT_BOOL(&ini_root, "motion_blur_enabled", &movie_profile.mosample_enabled);
    ret &= OPT_S32(&ini_root, "motion_blur_fps_mult", 2, INT32_MAX, &movie_profile.mosample_mult);
    ret &= OPT_FLOAT(&ini_root, "motion_blur_exposure", 0.0f, 1.0f, &movie_profile.mosample_exposure);

    ret &= OPT_BOOL(&ini_root, "velo_enabled", &movie_profile.velo_enabled);
    ret &= OPT_BOOL(&ini_root, "title_enabled", &movie_profile.title_enabled);
    ret &= OPT_STR_MAP(&ini_root, "hud_theme", HUD_THEME_TABLE, &movie_profile.hud_theme);
    ret &= OPT_BOOL(&ini_root, "playlist_downsample", &movie_profile.playlist_downsample);
    ret &= OPT_S32(&ini_root, "playlist_fade_ms", 0, 2000, &movie_profile.playlist_fade_ms);
    ret &= OPT_STR_MAP(&ini_root, "velo_style", VELO_STYLE_TABLE, &movie_profile.velo_style);
    ret &= OPT_STR(&ini_root, "velo_font", movie_profile.velo_font);
    ret &= OPT_S32(&ini_root, "velo_font_size", 16, 192, &movie_profile.velo_font_size);
    ret &= OPT_COLOR(&ini_root, "velo_color", &movie_profile.velo_font_color);
    ret &= OPT_COLOR(&ini_root, "velo_border_color", &movie_profile.velo_font_border_color);
    ret &= OPT_S32(&ini_root, "velo_border_size", 0, 192, &movie_profile.velo_font_border_size);
    ret &= OPT_S32(&ini_root, "velo_shadow_offset", 0, 192, &movie_profile.velo_shadow_offset);
    ret &= OPT_STR_MAP(&ini_root, "velo_font_style", VELO_FONT_STYLE_TABLE, (s32*)&movie_profile.velo_font_style);
    ret &= OPT_STR_MAP(&ini_root, "velo_font_weight", VELO_FONT_WEIGHT_TABLE, (s32*)&movie_profile.velo_font_weight);
    ret &= OPT_VEC2(&ini_root, "velo_align", &movie_profile.velo_align);
    ret &= OPT_STR_MAP(&ini_root, "velo_anchor", VELO_ANCHOR_TABLE, &movie_profile.velo_anchor);
    ret &= OPT_STR_MAP(&ini_root, "velo_length", VELO_LENGTH_TABLE, &movie_profile.velo_length);
    ret &= OPT_S32(&ini_root, "velo_fps", 1, 9999, &movie_profile.velo_fps);

    ret &= OPT_BOOL(&ini_root, "input_enabled", &movie_profile.input_enabled);
    ret &= OPT_STR_MAP(&ini_root, "input_style", INPUT_STYLE_TABLE, &movie_profile.input_style);
    ret &= OPT_VEC2(&ini_root, "input_align", &movie_profile.input_align);
    if (svr_ini_section_find_kv(&ini_root, "input_active_color"))
        movie_profile.explicit_key_fill = true;
    else if (svr_ini_section_find_kv(&ini_root, "hud_theme"))
    {
        movie_profile.explicit_key_fill = false;
        use_theme_key_fill();
    }
    ret &= OPT_COLOR(&ini_root, "input_active_color", &movie_profile.input_active_color);
    ret &= OPT_COLOR(&ini_root, "input_inactive_color", &movie_profile.input_inactive_color);
    ret &= OPT_S32(&ini_root, "input_scale", 50, 500, &movie_profile.input_scale);

    ret = true;
    goto rexit;

rfail:
rexit:
    svr_ini_free(&ini_root);

    return ret;
}

void ProcState::use_theme_key_fill()
{
    const auto c = hud_accent();
    movie_profile.input_active_color = { (s32)roundf(c.r * 255), (s32)roundf(c.g * 255),
                                         (s32)roundf(c.b * 255), 255 };
}

bool ProcState::apply_clip_style(const ClipStyle& style)
{
    // Start each clip from the loaded profile. Overrides never accumulate,
    // even for repeated files on the same BSP.
    const auto previous_theme = movie_profile.hud_theme;
    const auto previous_scale = movie_profile.input_scale;
    const bool refresh_fonts = layout.font != next_layout.font || layout.scale[1] != next_layout.scale[1] ||
                               layout.scale[2] != next_layout.scale[2];
    layout = next_layout;
    movie_profile = playlist_defaults;
    auto& p = movie_profile;
    if (style.theme >= 0) p.hud_theme = style.theme;
    if (style.title_enabled >= 0) p.title_enabled = style.title_enabled;
    if (style.input_enabled >= 0) p.input_enabled = style.input_enabled;
    if (style.velo_enabled >= 0) p.velo_enabled = style.velo_enabled;
    fade_in_ms = style.fade_in_ms >= 0 ? style.fade_in_ms : p.playlist_fade_ms;
    fade_out_ms = style.fade_out_ms >= 0 ? style.fade_out_ms : p.playlist_fade_ms;
    p.hud_accent_rgb = style.accent;
    if (style.accent >= 0 || (style.theme >= 0 && !p.explicit_key_fill))
        use_theme_key_fill();

    // Classic has different font and tile metrics, cached at movie start.
    if (refresh_fonts || (previous_theme == HUD_CLASSIC) != (p.hud_theme == HUD_CLASSIC))
    {
        velo_free_dynamic();
        input_free_dynamic();
        return velo_start() && input_start();
    }
    if (previous_scale != p.input_scale)
    {
        input_free_dynamic();
        return input_start();
    }
    return true;
}
