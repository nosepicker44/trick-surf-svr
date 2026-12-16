#include "proc_priv.h"

bool ProcState::velo_init()
{
    return true;
}

void ProcState::velo_free_static()
{
}

void ProcState::velo_free_dynamic()
{
    svr_maybe_release(&velo_font_face);

    for (s32 i = 0; i < 10; i++)
    {
        svr_maybe_release(&velo_number_paths[i]);
    }
}

void ProcState::velo_setup_tab_metrix()
{
    // Emulation of tabular font feature where every number is monospaced.
    // For the full feature, the font itself also changes its shaping for the glyphs to be wider, but that is not important.
    // This also prevents the text from jittering when it changes during the centering logic. Typically caused by the 1 character sometimes being thinner than other characters.

    DWRITE_FONT_METRICS font_metrix;
    velo_font_face->GetMetrics(&font_metrix);

    UINT32 tab_cp = L'0';
    DWRITE_GLYPH_METRICS tab_metrix;
    UINT16 tab_idx;

    velo_font_face->GetGlyphIndicesW(&tab_cp, 1, &tab_idx);
    velo_font_face->GetDesignGlyphMetrics(&tab_idx, 1, &tab_metrix, FALSE);

    float scale = velo_em_size / font_metrix.designUnitsPerEm;

    float t = tab_metrix.topSideBearing * scale;
    float b = tab_metrix.bottomSideBearing * scale;
    float aw = tab_metrix.advanceWidth * scale;
    float ah = tab_metrix.advanceHeight * scale;

    velo_tab_height = ah - b - t;
    velo_tab_advance_x = aw;
}

void ProcState::velo_setup_glyph_idxs()
{
    const UINT32 cps[] = { '0', '1', '2', '3', '4', '5', '6', '7', '8', '9' };
    velo_font_face->GetGlyphIndicesW(cps, SVR_ARRAY_SIZE(cps), velo_number_glyph_idxs);
}

bool ProcState::velo_start()
{
    bool ret = false;
    HRESULT hr;

    velo_font_face = vid_create_font_face(hud_font(movie_profile.velo_font), movie_profile.velo_font_weight,
                                          movie_profile.velo_font_style);

    if (velo_font_face == NULL)
    {
        goto rfail;
    }

    velo_draw_pos = velo_get_pos();
    velo_em_size = (float)movie_profile.velo_font_size;
    if (playlist_capture && movie_profile.velo_style == 0)
        velo_em_size *= hud_size(1);
    if (movie_profile.velo_style == 1)
    {
        const bool classic = movie_profile.hud_theme == HUD_CLASSIC;
        velo_em_size = roundf(velo_em_size * hud_scale() * hud_size(1) * (classic ? 1.f : 1.16f));
        velo_unit_size = roundf(velo_em_size * (classic ? 0.54f : 0.42f));
        const UINT32 unit[] = { 'u', '/', 's' };
        DWRITE_GLYPH_METRICS glyphs[3];
        DWRITE_FONT_METRICS font;
        velo_font_face->GetMetrics(&font);
        velo_font_face->GetGlyphIndicesW(unit, 3, velo_unit_glyphs);
        velo_font_face->GetDesignGlyphMetrics(velo_unit_glyphs, 3, glyphs, FALSE);
        velo_unit_width = (glyphs[0].advanceWidth + glyphs[1].advanceWidth + glyphs[2].advanceWidth)
                          * velo_unit_size / font.designUnitsPerEm;
    }

    velo_setup_tab_metrix();
    velo_setup_glyph_idxs();

    // Cache all number geometries.
    if (movie_profile.velo_font_border_size > 0)
    {
        for (s32 i = 0; i < 10; i++)
        {
            ID2D1PathGeometry* geom;
            vid_d2d1_factory->CreatePathGeometry(&geom);

            ID2D1GeometrySink* sink;
            geom->Open(&sink);

            UINT16 glyph_idx = velo_number_glyph_idxs[i];
            velo_font_face->GetGlyphRunOutline(velo_em_size, &glyph_idx, NULL, NULL, 1, FALSE, FALSE, sink);

            sink->Close();

            svr_release(sink);
            sink = NULL;

            velo_number_paths[i] = geom;
        }
    }

    velo_latest_vectors = {};
    velo_prev_vectors = {};
    memset(velo_vectors, 0, sizeof(velo_vectors));

    velo_lagcomp_write = 0;
    velo_lagcomp_read = 0;
    velo_accum_time = 0.0f;

    ret = true;
    goto rexit;

rfail:

rexit:

    return ret;
}

void ProcState::velo_end()
{
}

void ProcState::velo_draw_badge(float number_width, SvrVec2* baseline)
{
    const int theme = movie_profile.hud_theme;
    const bool classic = theme == HUD_CLASSIC, ember = theme == HUD_EMBER;
    const float s = hud_scale() * hud_size(1);
    const float pad = classic || ember ? roundf(velo_em_size * 0.38f) : 0;
    const float gap = roundf(velo_em_size * 0.22f * (playlist_capture ? layout.spacing * 0.01f : 1.f));
    const float field = svr_max(number_width, (classic ? 3 : 4) * velo_tab_advance_x);
    const float mark = theme == HUD_GLACIER ? roundf(22 * s) : 0;
    const float width = ceilf(mark + pad * 2 + field + gap + velo_unit_width);
    const float height = roundf(velo_em_size * (classic || ember ? 1.35f : 1.f));
    const SvrVec2 p = hud_origin(width, height, hud_align(1, movie_profile.velo_align));
    if (classic || ember)
        hud_tile(D2D1::RectF(p.x, p.y, p.x + width, p.y + height), roundf((classic ? 4 : 9) * s),
                 classic ? D2D1::ColorF(0.055f, 0.075f, 0.09f, 0.84f) : D2D1::ColorF(0x191510, 0.83f));
    else
        hud_feather(p.x + width * 0.44f, p.y + height * 0.55f, width * 1.35f, height + 62 * s);

    baseline->x = p.x + pad + mark;
    if (movie_profile.velo_anchor == PROC_VELO_ANCHOR_RIGHT)
        baseline->x += field - number_width;
    else if (movie_profile.velo_anchor == PROC_VELO_ANCHOR_CENTER)
        baseline->x += (field - number_width) / 2;
    baseline->x = roundf(baseline->x);
    baseline->y = roundf(p.y + (height + velo_tab_height) / 2);

    DWRITE_GLYPH_RUN run = {};
    run.fontFace = velo_font_face;
    run.fontEmSize = velo_unit_size;
    run.glyphCount = 3;
    run.glyphIndices = velo_unit_glyphs;
    if (theme == HUD_GLACIER)
    {
        // Two oblique strokes echo the slash in the TrickSurf logo.
        for (int i = 0; i < 2; ++i)
        {
            auto ink = hud_accent();
            ink.a = i ? 1.f : 0.52f;
            const float x = p.x + roundf((2 + 6 * i) * s);
            vid_d2d1_solid_brush->SetColor(ink);
            vid_d2d1_context->DrawLine(D2D1::Point2F(x, baseline->y),
                D2D1::Point2F(x + 7 * s, baseline->y - velo_tab_height), vid_d2d1_solid_brush, 3 * s);
        }
    }
    vid_d2d1_solid_brush->SetColor(classic ? D2D1::ColorF(0.78f, 0.82f, 0.84f, 1.0f) : hud_accent());
    vid_d2d1_context->DrawGlyphRun(D2D1::Point2F(roundf(p.x + pad + mark + field + gap), baseline->y),
                                   &run, vid_d2d1_solid_brush);
}

void ProcState::velo_draw()
{
    SvrVec3 front = velo_latest_vectors;

    if (movie_lagcomp_interp > 0.0f)
    {
        front = velo_prev_vectors;

        velo_vectors[velo_lagcomp_write & PROC_LAGCOMP_MASK] = velo_latest_vectors;
        velo_lagcomp_write++;

        if (movie_lagcomp_queued_time >= movie_lagcomp_interp)
        {
            front = velo_vectors[velo_lagcomp_read & PROC_LAGCOMP_MASK];
            velo_lagcomp_read++;

            velo_prev_vectors = front;
        }
    }

    float length = velo_get_length(front);
    s32 speed = (s32)(sqrtf(length) + (playlist_capture ? 0.5f : 0.0f));

    char buf[128];
    s32 text_length = SVR_SNPRINTF(buf, "%d", speed);

    UINT16* idxs = SVR_ALLOCA_NUM(UINT16, text_length);
    float* advances = SVR_ALLOCA_NUM(float, text_length);

    // Map the glyph indexes.
    for (s32 i = 0; i < text_length; i++)
    {
        s32 idx = buf[i] - '0';
        idxs[i] = velo_number_glyph_idxs[idx];
    }

    // Emulation of tabular font feature where every number is monospaced.
    // For the full feature, the font itself also changes its shaping for the glyphs to be wider, but that is not important.
    // This also prevents the text from jittering when it changes during the centering logic. Typically caused by the 1 character sometimes being thinner than other characters.

    for (s32 i = 0; i < text_length; i++)
    {
        advances[i] = velo_tab_advance_x;
    }

    // Vertical positioning is done from the baseline.

    float w = text_length * velo_tab_advance_x;
    float h = velo_tab_height;

    SvrVec2 pos = velo_draw_pos;

    if (movie_profile.velo_anchor == PROC_VELO_ANCHOR_CENTER)
    {
        pos.x = velo_draw_pos.x - (w / 2.0f);
    }

    if (movie_profile.velo_anchor == PROC_VELO_ANCHOR_RIGHT)
    {
        pos.x -= w;
    }

    vid_d2d1_context->BeginDraw();
    vid_d2d1_context->SetTarget(encoder_d2d1_share_tex);
    hud_begin_alpha();
    if (movie_profile.velo_style == 1)
        velo_draw_badge(w, &pos);
    else if (playlist_capture)
    {
        // The TrickSurf profile defaults to a corner. A bare text baseline
        // placed at -100 with a right anchor would lie outside the picture.
        const float field = svr_max(w, 4.0f * velo_tab_advance_x);
        pos = hud_origin(field, h, hud_align(1, movie_profile.velo_align));
        if (movie_profile.velo_anchor == PROC_VELO_ANCHOR_RIGHT)
            pos.x += field - w;
        else if (movie_profile.velo_anchor == PROC_VELO_ANCHOR_CENTER)
            pos.x += (field - w) * 0.5f;
        pos.y += h;
    }

    if (movie_profile.velo_font_border_size > 0)
    {
        float advance_x = 0.0f;

        for (s32 i = 0; i < text_length; i++)
        {
            s32 idx = buf[i] - '0';
            ID2D1PathGeometry* geom = velo_number_paths[idx];

            vid_d2d1_context->SetTransform(D2D1::Matrix3x2F::Translation(pos.x + advance_x, pos.y));

            // Draw the fill.
            vid_d2d1_solid_brush->SetColor(hud_ink(1, vid_convert(movie_profile.velo_font_color)));
            vid_d2d1_context->FillGeometry(geom, vid_d2d1_solid_brush);

            // Draw the border.
            vid_d2d1_solid_brush->SetColor(vid_convert(movie_profile.velo_font_border_color));
            vid_d2d1_context->DrawGeometry(geom, vid_d2d1_solid_brush, movie_profile.velo_font_border_size);

            advance_x += advances[i];
        }

        vid_d2d1_context->SetTransform(D2D1::Matrix3x2F::Identity());
    }

    // Use more specialized path with no border.
    else
    {
        DWRITE_GLYPH_RUN run = {};
        run.fontFace = velo_font_face;
        run.fontEmSize = velo_em_size;
        run.glyphCount = text_length;
        run.glyphIndices = idxs;
        run.glyphAdvances = advances;

        if (movie_profile.velo_shadow_offset > 0)
        {
            SvrVec2 pos_copy = pos;
            pos_copy.x += movie_profile.velo_shadow_offset;
            pos_copy.y += movie_profile.velo_shadow_offset;

            vid_d2d1_solid_brush->SetColor(vid_convert(movie_profile.velo_font_border_color));
            vid_d2d1_context->DrawGlyphRun(vid_convert(pos_copy), &run, vid_d2d1_solid_brush);
        }

        vid_d2d1_solid_brush->SetColor(hud_ink(1, vid_convert(movie_profile.velo_font_color)));
        vid_d2d1_context->DrawGlyphRun(vid_convert(pos), &run, vid_d2d1_solid_brush);

        // vid_d2d1_solid_brush->SetColor(D2D1::ColorF(1.0f, 0.0f, 0.0f, 0.2f));
        // vid_d2d1_context->FillRectangle(D2D1::RectF(pos.x, pos.y - h, pos.x + w, pos.y), vid_d2d1_solid_brush);
    }

    hud_end_alpha();
    vid_d2d1_context->EndDraw();
    vid_d2d1_context->SetTarget(NULL);
}

void ProcState::velo_give(SvrVec3 source)
{
    s32 game_rate = get_game_rate();

    velo_accum_time += (1.0f / game_rate);

    float velo_fps_reciprocal = (1.0f / movie_profile.velo_fps);

    if (velo_accum_time >= velo_fps_reciprocal)
    {
        velo_latest_vectors = source;
        velo_accum_time = 0.0f;
    }
}

// Percentage alignments based from the center of the screen.
SvrVec2 ProcState::velo_get_pos()
{
    float scr_pos_x = movie_width / 2.0f;
    float scr_pos_y = movie_height / 2.0f;

    scr_pos_x += (movie_profile.velo_align.x / 200.0f) * movie_width;
    scr_pos_y += (movie_profile.velo_align.y / 200.0f) * movie_height;

    return SvrVec2 { scr_pos_x, scr_pos_y };
}

float ProcState::velo_get_length(SvrVec3 vec)
{
    float length = 0.0f;

    switch (movie_profile.velo_length)
    {
        case PROC_VELO_LENGTH_XY:
        {
            length = (vec.x * vec.x) + (vec.y * vec.y);
            break;
        }

        case PROC_VELO_LENGTH_XYZ:
        {
            length = (vec.x * vec.x) + (vec.y * vec.y) + (vec.z * vec.z);
            break;
        }

        case PROC_VELO_LENGTH_Z:
        {
            length = (vec.z * vec.z);
            break;
        }
    }

    return length;
}
