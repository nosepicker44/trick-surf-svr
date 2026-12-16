#include "proc_priv.h"
#include "proc_state.h"

// Should probably also allow every button bit to be input as an image for customization options.
// Every image would then just be drawn on top of each other.

bool ProcState::input_init()
{
    char path[256];
    SVR_SNPRINTF(path, "%s\\data\\input\\arrow.png", svr_resource_path);

    s32 size_x;
    s32 size_y;
    stbi_uc* image_data = stbi_load(path, &size_x, &size_y, NULL, 4);

    if (image_data == NULL)
    {
        svr_log("ERROR: Could not load input arrow image %s\n", path);
        return false;
    }

    D2D1_BITMAP_PROPERTIES1 bmp_props = D2D1::BitmapProperties1(D2D1_BITMAP_OPTIONS_NONE, D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED));
    HRESULT hr = vid_d2d1_context->CreateBitmap(D2D1::SizeU(size_x, size_y), image_data, size_x * 4, bmp_props, &input_dir_arrow);
    stbi_image_free(image_data);

    if (FAILED(hr))
    {
        svr_log("ERROR: Could not create input arrow bitmap (%#x)\n", hr);
        return false;
    }
    return true;
}

void ProcState::input_free_static()
{
    if (input_dir_arrow)
    {
        svr_release(input_dir_arrow);
        input_dir_arrow = NULL;
    }
}

void ProcState::input_free_dynamic()
{
    svr_maybe_release(&input_font_face);
    svr_maybe_release(&input_arrow_path);
}

// FillOpacityMask can silently produce an empty mask under Proton. For
// playlist arrows cache the chevron as geometry at the chosen HUD scale.
static bool build_arrow_path(ID2D1Factory* factory, float size, ID2D1PathGeometry** path)
{
    if (FAILED(factory->CreatePathGeometry(path))) return false;
    ID2D1GeometrySink* sink = nullptr;
    if (FAILED((*path)->Open(&sink))) return false;
    const float s = size / 256.f;
    sink->BeginFigure(D2D1::Point2F(166 * s, 25 * s), D2D1_FIGURE_BEGIN_FILLED);
    sink->AddLine(D2D1::Point2F(185 * s, 43 * s));
    sink->AddLine(D2D1::Point2F(100 * s, 128 * s));
    sink->AddLine(D2D1::Point2F(185 * s, 213 * s));
    sink->AddLine(D2D1::Point2F(166 * s, 231 * s));
    sink->AddLine(D2D1::Point2F(64 * s, 128 * s));
    sink->EndFigure(D2D1_FIGURE_END_CLOSED);
    auto hr = sink->Close();
    svr_release(sink);
    return SUCCEEDED(hr);
}

bool ProcState::input_start()
{
    bool ret = false;

    IDWriteFontFace* font_face =
        vid_create_font_face(hud_font(movie_profile.input_style == 1 ? "Arial" : "Segoe UI"),
                             movie_profile.input_style == 1 ? DWRITE_FONT_WEIGHT_SEMI_BOLD : DWRITE_FONT_WEIGHT_BOLD,
                             DWRITE_FONT_STYLE_NORMAL);

    if (font_face == NULL)
    {
        goto rfail;
    }

    if (FAILED(font_face->QueryInterface(IID_PPV_ARGS(&input_font_face))))
        goto rfail;

    input_draw_pos = input_get_pos();

    input_scale = movie_profile.input_scale / 100.0f;
    if (playlist_capture && movie_profile.input_style == 0)
    {
        input_scale *= hud_size(2);
        input_scale = svr_min(input_scale, (movie_height - 2 * hud_inset()) / 196.0f);
    }
    input_row_height = 24.0f * input_scale;
    input_arrow_size = 64.0f * input_scale;
    input_diamond_diameter = 72.0f * input_scale;
    input_extras_radius = 56.0f * input_scale;
    input_font_size = 24.0f * input_scale;

    if (movie_profile.input_style == 1)
    {
        input_scale *= hud_scale() * hud_size(2);
        // Fit three equal columns even at the largest supported profile scale.
        float inset = hud_inset();
        input_scale = svr_min(input_scale, svr_min((movie_width - 2 * inset) / 164.0f,
                                                    (movie_height - 2 * inset) / 89.0f));
        input_font_size = roundf((movie_profile.hud_theme == HUD_CLASSIC ? 16 : 14) * input_scale);
        for (float& k : key_emphasis) k = 0;
        DWRITE_FONT_METRICS metrics;
        static_cast<IDWriteFontFace*>(input_font_face)->GetMetrics(&metrics);
        input_cap_height = metrics.capHeight * input_font_size / metrics.designUnitsPerEm;
        const char* labels[] = { "+left", "W", "+right", "A", "S", "D", "Walk", "Duck", "Jump" };
        for (s32 i = 0; i < SVR_ARRAY_SIZE(labels); ++i)
            input_keys[i] = input_setup_string(labels[i]);
    }
    else
    {
        if (playlist_capture && !build_arrow_path(vid_d2d1_factory, input_arrow_size, &input_arrow_path))
        {
            svr_log("ERROR: Could not build the playlist arrow geometry\n");
            goto rfail;
        }
        input_jump_string = input_setup_string("JUMP");
        input_duck_string = input_setup_string("DUCK");
    }

    input_latest_buttons = {};
    input_prev_buttons = {};
    memset(input_buttons, 0, sizeof(input_buttons));

    input_lagcomp_write = 0;
    input_lagcomp_read = 0;

    ret = true;
    goto rexit;

rfail:
rexit:
    svr_maybe_release(&font_face);
    return ret;
}

void ProcState::input_end()
{
}

void ProcState::input_draw()
{
    SvrButtons front = input_latest_buttons;

    if (movie_lagcomp_interp > 0.0f)
    {
        front = input_prev_buttons;

        input_buttons[input_lagcomp_write & PROC_LAGCOMP_MASK] = input_latest_buttons;
        input_lagcomp_write++;

        if (movie_lagcomp_queued_time >= movie_lagcomp_interp)
        {
            front = input_buttons[input_lagcomp_read & PROC_LAGCOMP_MASK];
            input_lagcomp_read++;

            input_prev_buttons = front;
        }
    }

    vid_d2d1_context->BeginDraw();
    vid_d2d1_context->SetTarget(encoder_d2d1_share_tex);

    if (movie_profile.input_style == 1)
    {
        hud_begin_alpha();
        input_draw_tricksurf(front);
        hud_end_alpha();
        vid_d2d1_context->EndDraw();
        vid_d2d1_context->SetTarget(NULL);
        return;
    }

    hud_begin_alpha();
    if (playlist_capture)
    {
        // Keep the diamond and both labels on screen even at +/-100.
        input_draw_pos = hud_origin(176 * input_scale, 196 * input_scale, hud_align(2, movie_profile.input_align));
        input_draw_pos.x += 88 * input_scale;
        input_draw_pos.y += 68 * input_scale;
    }
    SvrVec2 mod_pos = input_draw_pos;

    float diamond_radius = input_diamond_diameter / 2.0f;

    mod_pos.x += input_extras_radius;

    SvrVec2 move_forward_pos = { mod_pos.x, mod_pos.y };
    SvrVec2 yaw_left_pos = { mod_pos.x - input_extras_radius, mod_pos.y + diamond_radius };
    SvrVec2 move_left_pos = { mod_pos.x - diamond_radius, mod_pos.y + diamond_radius };
    SvrVec2 move_right_pos = { mod_pos.x + diamond_radius, mod_pos.y + diamond_radius };
    SvrVec2 yaw_right_pos = { mod_pos.x + input_extras_radius, mod_pos.y + diamond_radius };
    SvrVec2 move_back_pos = { mod_pos.x, mod_pos.y + diamond_radius * 2.0f };

    // Positioning stuff so we can center this thing.
    float box_left = yaw_left_pos.x;
    float box_top = move_forward_pos.y;
    float box_right = yaw_right_pos.x + input_arrow_size;
    float box_bottom = move_back_pos.y + input_arrow_size;
    float box_width = box_right - box_left;
    float box_height = box_bottom - box_top;

    // Easiest to just create this here and pass it on so we don't have to adjust every arrow.
    // Base the profile position around the diamond center.
    SvrVec2 box_offset = {};
    box_offset.x -= box_width / 2.0f;
    box_offset.y -= box_height / 2.0f;

    // vid_d2d1_solid_brush->SetColor(D2D1::ColorF(1.0f, 0.0f, 0.0f, 0.5f));
    // vid_d2d1_context->FillRectangle(D2D1::RectF(box_left + box_offset.x, box_top + box_offset.y, box_right + box_offset.x, box_bottom + box_offset.y), vid_d2d1_solid_brush);
    // vid_d2d1_context->FillEllipse(D2D1::Ellipse(D2D1::Point2F(input_draw_pos.x, input_draw_pos.y), input_extras_radius, input_extras_radius), vid_d2d1_solid_brush);
    // vid_d2d1_context->FillEllipse(D2D1::Ellipse(D2D1::Point2F(input_draw_pos.x, input_draw_pos.y), diamond_radius, diamond_radius), vid_d2d1_solid_brush);

    // Orientation order: left, right, up, down.

    input_draw_one_input_arrow(front.in_yaw_left, { 1.0f, 0.0f, 0.0f, 0.0f }, yaw_left_pos, box_offset);
    input_draw_one_input_arrow(front.in_move_left, { 1.0f, 0.0f, 0.0f, 0.0f }, move_left_pos, box_offset);

    input_draw_one_input_arrow(front.in_yaw_right, { 0.0f, 1.0f, 0.0f, 0.0f }, yaw_right_pos, box_offset);
    input_draw_one_input_arrow(front.in_move_right, { 0.0f, 1.0f, 0.0f, 0.0f }, move_right_pos, box_offset);

    input_draw_one_input_arrow(front.in_forward, { 0.0f, 0.0f, 1.0f, 0.0f }, move_forward_pos, box_offset);
    input_draw_one_input_arrow(front.in_back, { 0.0f, 0.0f, 0.0f, 1.0f }, move_back_pos, box_offset);

    // Text just goes under the diamond.

    mod_pos.x = input_draw_pos.x;
    mod_pos.x -= box_offset.x;
    mod_pos.y += diamond_radius * 4.5f;

    const auto pressed = hud_ink(2, vid_convert(movie_profile.input_active_color));
    const auto idle = vid_convert(movie_profile.input_inactive_color);
    input_draw_one_input_string(front.in_jump ? pressed : idle, &input_jump_string, mod_pos, box_offset);
    mod_pos.y += input_row_height;
    input_draw_one_input_string(front.in_duck ? pressed : idle, &input_duck_string, mod_pos, box_offset);
    hud_end_alpha();

    // vid_d2d1_solid_brush->SetColor(D2D1::ColorF(1.0f, 0.0f, 0.0f, 1.0f));
    // vid_d2d1_context->DrawLine(D2D1::Point2F(movie_width / 2.0f, 0.0f), D2D1::Point2F(movie_width / 2.0f, movie_height), vid_d2d1_solid_brush);

    vid_d2d1_context->EndDraw();
    vid_d2d1_context->SetTarget(NULL);
}

void ProcState::input_draw_tricksurf(SvrButtons buttons)
{
    const bool pressed[] = { buttons.in_yaw_left != 0, buttons.in_forward != 0, buttons.in_yaw_right != 0,
        buttons.in_move_left != 0, buttons.in_back != 0, buttons.in_move_right != 0,
        buttons.in_walk != 0, buttons.in_duck != 0, buttons.in_jump != 0 };
    const int theme = movie_profile.hud_theme;
    const bool mono = theme == HUD_MONO, glass = theme == HUD_GLACIER;
    const bool classic = theme == HUD_CLASSIC;
    const float s = input_scale;
    const float width = floorf((classic ? 52 : 49) * s);
    const float height = floorf((classic ? 27 : 25) * s);
    const float gap = svr_max(1.f, floorf((classic ? 4
                                           : glass ? 1
                                                   : 3) *
                                          s * (playlist_capture ? layout.spacing * 0.01f : 1.f)));
    const float pad = glass ? roundf(4 * s) : 0;
    const float radius = roundf((mono ? 2 : glass ? 5 : 4) * s);
    const float w = 3 * width + 2 * (gap + pad), h = 3 * height + 2 * (gap + pad);
    SvrVec2 origin = hud_origin(w, h, hud_align(2, movie_profile.input_align));
    const float line = svr_max(1.f, roundf(s));
    if (glass)
    {
        hud_tile(D2D1::RectF(origin.x, origin.y, origin.x + w, origin.y + h),
                 roundf(9 * s), D2D1::ColorF(0x09131F, 0.77f));
    }
    if (mono)
        hud_feather(origin.x + w / 2, origin.y + h / 2, w * 1.18f, h * 1.62f);
    if (mono || glass)
    {
        for (int row = 1; row < 3; ++row)
        {
            const float y = origin.y + pad + (height + gap) * row - gap;
            hud_tile(D2D1::RectF(origin.x + pad + 5 * s, y, origin.x + w - pad - 5 * s, y + line),
                     0, D2D1::ColorF(0xFFFFFF, mono ? 0.29f : 0.14f));
        }
    }

    D2D1_COLOR_F active = hud_ink(2, vid_convert(movie_profile.input_active_color));
    D2D1_COLOR_F inactive_ink = vid_convert(movie_profile.input_inactive_color);
    D2D1_COLOR_F graphite = D2D1::ColorF(0.055f, 0.075f, 0.09f, 0.80f);
    float brightness = 0.2126f * active.r + 0.7152f * active.g + 0.0722f * active.b;
    D2D1_COLOR_F active_ink = brightness > 0.50f ? D2D1::ColorF(0.05f, 0.10f, 0.10f) : D2D1::ColorF(1, 1, 1);
    for (s32 i = 0; i < SVR_ARRAY_SIZE(pressed); ++i)
    {
        float x = origin.x + pad + (i % 3) * (width + gap);
        float y = origin.y + pad + (i / 3) * (height + gap);
        if (classic || theme == HUD_EMBER || pressed[i])
        {
            const auto background = classic ? graphite : D2D1::ColorF(0x191510, 0.80f);
            hud_tile(D2D1::RectF(x, y, x + width, y + height), radius, pressed[i] ? active : background);
        }
        // Fill and ink always switch on the recorded tick. Only a thin edge
        // recedes after release, with the same duration at any output rate.
        if (!classic)
        {
            float& k = key_emphasis[i];
            k = pressed[i] ? 1.f : svr_max(0.f, k - 1.f / (0.09f * movie_profile.video_fps));
            if (!pressed[i] && k > 0)
            {
                const float half = roundf(width * 0.29f * k);
                auto edge = active;
                edge.a *= 0.8f * k;
                hud_tile(D2D1::RectF(x + width / 2 - half, y + height - 2 * line,
                                     x + width / 2 + half, y + height - line), 0, edge);
            }
        }
        SvrVec2 pos = { x + width / 2, roundf(y + (height + input_cap_height) / 2) };
        input_draw_one_input_string(pressed[i] ? active_ink : inactive_ink, &input_keys[i], pos, {});
    }
}

void ProcState::input_draw_one_input_arrow(bool state, SvrVec4 orientation, SvrVec2 pos, SvrVec2 offset)
{
    float half_arrow_size = input_arrow_size / 2.0f;

    pos.x += offset.x;
    pos.y += offset.y;

    // The source image faces left.
    // Orientation order: left, right, up, down.
    SvrVec4 angles = { 0.0f, 180.0f, 90.0f, -90.0f };

    float rotation = (angles.x * orientation.x) + (angles.y * orientation.y) + (angles.z * orientation.z) + (angles.w * orientation.w);

    D2D1_RECT_F dest_rect = D2D1::RectF(pos.x, pos.y, pos.x + input_arrow_size, pos.y + input_arrow_size);

    if (state)
    {
        vid_d2d1_solid_brush->SetColor(hud_ink(2, vid_convert(movie_profile.input_active_color)));
    }

    else
    {
        vid_d2d1_solid_brush->SetColor(vid_convert(movie_profile.input_inactive_color));
    }

    D2D1_POINT_2F center = D2D1::Point2F(pos.x + half_arrow_size, pos.y + half_arrow_size);
    auto transform = D2D1::Matrix3x2F::Rotation(rotation, center);

    if (playlist_capture)
    {
        vid_d2d1_context->SetTransform(D2D1::Matrix3x2F::Translation(pos.x, pos.y) * transform);
        vid_d2d1_context->FillGeometry(input_arrow_path, vid_d2d1_solid_brush);
        vid_d2d1_context->SetTransform(D2D1::Matrix3x2F::Identity());
        return;
    }
    vid_d2d1_context->SetTransform(transform);
    vid_d2d1_context->SetAntialiasMode(D2D1_ANTIALIAS_MODE_ALIASED); // Must be done for opacity mask.

    vid_d2d1_context->FillOpacityMask(input_dir_arrow, vid_d2d1_solid_brush, &dest_rect);

    vid_d2d1_context->SetAntialiasMode(D2D1_ANTIALIAS_MODE_PER_PRIMITIVE);
    vid_d2d1_context->SetTransform(D2D1::Matrix3x2F::Identity());
}

void ProcState::input_draw_one_input_string(D2D1_COLOR_F ink, ProcInputString* display, SvrVec2 pos, SvrVec2 offset)
{
    pos.x += offset.x;
    pos.y += offset.y;

    DWRITE_GLYPH_RUN run = {};
    run.fontFace = input_font_face;
    run.fontEmSize = input_font_size;
    run.glyphCount = display->length;
    run.glyphIndices = display->glyph_idxs;
    run.glyphAdvances = display->advances;

    pos.x = pos.x - (display->width / 2.0f);

    vid_d2d1_solid_brush->SetColor(ink);
    vid_d2d1_context->DrawGlyphRun(vid_convert(pos), &run, vid_d2d1_solid_brush);
}

void ProcState::input_give(SvrButtons buttons)
{
    input_latest_buttons = buttons;
}

SvrVec2 ProcState::input_get_pos()
{
    float scr_pos_x = movie_width / 2.0f;
    float scr_pos_y = movie_height / 2.0f;

    scr_pos_x += (movie_profile.input_align.x / 200.0f) * movie_width;
    scr_pos_y += (movie_profile.input_align.y / 200.0f) * movie_height;

    return SvrVec2 { scr_pos_x, scr_pos_y };
}

ProcInputString ProcState::input_setup_string(const char* display)
{
    ProcInputString ret = {};
    ret.length = strlen(display);

    assert(ret.length <= SVR_ARRAY_SIZE(ret.glyph_idxs));
    assert(ret.length <= SVR_ARRAY_SIZE(ret.advances));

    UINT32* cps = SVR_ALLOCA_NUM(UINT32, ret.length);
    UINT16* idxs = SVR_ALLOCA_NUM(UINT16, ret.length);
    INT32* fdu_advances = SVR_ALLOCA_NUM(INT32, ret.length);
    INT32* fdu_adjustments = SVR_ALLOCA_NUM(INT32, ret.length);

    for (s32 i = 0; i < ret.length; i++)
    {
        cps[i] = display[i];
    }

    input_font_face->GetGlyphIndicesW(cps, ret.length, idxs);
    input_font_face->GetDesignGlyphAdvances(ret.length, idxs, fdu_advances, FALSE);
    input_font_face->GetKerningPairAdjustments(ret.length, idxs, fdu_adjustments);

    DWRITE_FONT_METRICS font_metrix;
    static_cast<IDWriteFontFace*>(input_font_face)->GetMetrics(&font_metrix);

    float font_scale = input_font_size / (float)font_metrix.designUnitsPerEm;
    float text_width = 0.0f;

    for (s32 i = 0; i < ret.length; i++)
    {
        ret.advances[i] = (fdu_advances[i] + fdu_adjustments[i]) * font_scale;
        ret.width += ret.advances[i];
        ret.glyph_idxs[i] = idxs[i];
    }

    return ret;
}
