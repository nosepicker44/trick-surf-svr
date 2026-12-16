#include "proc_priv.h"
#include "proc_state.h"

const s32 VID_SHADER_SIZE = 8192; // Max size one shader can be when loading.

void ProcState::draw_clip_fade()
{
    // Match the 29-frame ease at 120 fps, leaving at least half a short clip unobscured.
    const s32 ms = clip_frame < clip_frames / 2 ? fade_in_ms : fade_out_ms;
    u64 duration = (ms * movie_profile.video_fps + 500) / 1000;
    if (duration > clip_frames / 4) duration = clip_frames / 4;
    const u64 distance = svr_min(clip_frame, clip_frames - 1 - clip_frame);
    if (distance >= duration) return;
    const float t = (float)distance / (float)duration;
    vid_d2d1_context->BeginDraw();
    vid_d2d1_context->SetTarget(encoder_d2d1_share_tex);
    hud_tile(D2D1::RectF(0, 0, (float)movie_width, (float)movie_height), 0,
             D2D1::ColorF(0.f, 0.f, 0.f, 1 - t * t * (3 - 2 * t)));
    vid_d2d1_context->EndDraw();
    vid_d2d1_context->SetTarget(NULL);
}

D2D1_COLOR_F ProcState::hud_accent() const
{
    if (movie_profile.hud_accent_rgb >= 0)
        return D2D1::ColorF((UINT32)movie_profile.hud_accent_rgb);
    switch (movie_profile.hud_theme)
    {
    case HUD_GLACIER: return D2D1::ColorF(0x91E4FF);
    case HUD_MONO: return D2D1::ColorF(0xFFFFFF);
    case HUD_EMBER: return D2D1::ColorF(0xFFC078);
    default: return D2D1::ColorF(0.84f, 0.96f, 0.91f);
    }
}

void ProcState::hud_feather(float x, float y, float rx, float ry)
{
    if (!hud_shade) return;
    const auto area = D2D1::RectF(x - rx, y - ry, x + rx, y + ry);
    vid_d2d1_context->DrawBitmap(hud_shade, &area, 1.f, D2D1_INTERPOLATION_MODE_LINEAR);
}

const char* ProcState::hud_font(const char* fallback) const
{
    static const char* fonts[] = {"", "Arial", "Segoe UI", "Verdana", "Courier New"};
    return playlist_capture && layout.font ? fonts[layout.font] : fallback;
}

float ProcState::hud_size(int component) const
{
    return playlist_capture ? layout.scale[component] * 0.01f : 1.f;
}

SvrVec2I ProcState::hud_align(int component, SvrVec2I fallback) const
{
    if (playlist_capture)
    {
        const auto* pos = layout.align + component * 2;
        if (pos[0] != -101) fallback.x = pos[0];
        if (pos[1] != -101) fallback.y = pos[1];
    }
    return fallback;
}

D2D1_COLOR_F ProcState::hud_ink(int component, D2D1_COLOR_F fallback) const
{
    return playlist_capture && layout.colors[component] >= 0 ? D2D1::ColorF(UINT32(layout.colors[component]))
                                                             : fallback;
}

void ProcState::hud_begin_alpha()
{
    if (!playlist_capture || layout.opacity == 100) return;
    auto params = D2D1::LayerParameters1();
    params.opacity = layout.opacity * 0.01f;
    vid_d2d1_context->PushLayer(&params, nullptr);
}

void ProcState::hud_end_alpha()
{
    if (playlist_capture && layout.opacity != 100) vid_d2d1_context->PopLayer();
}

float ProcState::hud_inset() const
{
    return roundf((movie_profile.hud_theme == HUD_CLASSIC ? 16 : 28) * hud_scale());
}

float ProcState::hud_scale() const
{
    // Retain legible key labels in SD captures and scale with the short edge in HD.
    return svr_max(0.75f, svr_min(movie_width, movie_height) / 900.0f);
}

SvrVec2 ProcState::hud_origin(float width, float height, SvrVec2I align) const
{
    float inset = hud_inset();
    float x = (align.x + 100.0f) / 200.0f, y = (align.y + 100.0f) / 200.0f;
    svr_clamp(&x, 0.0f, 1.0f);
    svr_clamp(&y, 0.0f, 1.0f);
    return { roundf(inset + x * (movie_width - width - 2 * inset)),
             roundf(inset + y * (movie_height - height - 2 * inset)) };
}

void ProcState::hud_tile(D2D1_RECT_F rect, float radius, D2D1_COLOR_F color)
{
    vid_d2d1_solid_brush->SetColor(color);
    vid_d2d1_context->FillRoundedRectangle(D2D1::RoundedRect(rect, radius, radius), vid_d2d1_solid_brush);
}

bool ProcState::vid_init(ID3D11Device* d3d11_device)
{
    bool ret = false;
    HRESULT hr;

    vid_d3d11_device = d3d11_device;
    vid_d3d11_device->AddRef();

    vid_d3d11_device->GetImmediateContext(&vid_d3d11_context);

    if (!vid_create_d2d1())
    {
        goto rfail;
    }

    if (!vid_create_dwrite())
    {
        goto rfail;
    }

    vid_shader_mem = svr_alloc(VID_SHADER_SIZE);

    ret = true;
    goto rexit;

rfail:

rexit:
    return ret;
}

bool ProcState::vid_create_d2d1()
{
    bool ret = false;
    HRESULT hr;

    IDXGIDevice* dxgi_device = NULL;
    vid_d3d11_device->QueryInterface(IID_PPV_ARGS(&dxgi_device));

    hr = D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, IID_PPV_ARGS(&vid_d2d1_factory));

    if (FAILED(hr))
    {
        svr_log("ERROR: D2D1CreateFactory returned %#x\n", hr);
        goto rfail;
    }

    hr = vid_d2d1_factory->CreateDevice(dxgi_device, &vid_d2d1_device);

    if (FAILED(hr))
    {
        svr_log("ERROR: ID2D1Factory::CreateDevice returned %#x\n", hr);
        goto rfail;
    }

    hr = vid_d2d1_device->CreateDeviceContext(D2D1_DEVICE_CONTEXT_OPTIONS_NONE, &vid_d2d1_context);

    if (FAILED(hr))
    {
        svr_log("ERROR: ID2D1Device::CreateDeviceContext returned %#x\n", hr);
        goto rfail;
    }

    vid_d2d1_context->CreateSolidColorBrush({}, &vid_d2d1_solid_brush);
    vid_d2d1_context->SetTextAntialiasMode(D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE);

    ret = true;
    goto rexit;

rfail:

rexit:
    svr_maybe_release(&dxgi_device);
    return ret;
}

bool ProcState::vid_create_dwrite()
{
    bool ret = false;
    HRESULT hr;

    hr = DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED, __uuidof(IDWriteFactory), (IUnknown**)&vid_dwrite_factory);

    if (FAILED(hr))
    {
        svr_log("ERROR: Could not create DirectWrite factory (#x)\n", hr);
        goto rfail;
    }

    ret = true;
    goto rexit;

rfail:

rexit:
    return ret;
}

void ProcState::vid_free_static()
{
    svr_maybe_release(&vid_d3d11_device);
    svr_maybe_release(&vid_d3d11_context);

    svr_maybe_release(&vid_d2d1_factory);
    svr_maybe_release(&vid_d2d1_device);
    svr_maybe_release(&vid_d2d1_context);
    svr_maybe_release(&vid_dwrite_factory);
    svr_maybe_release(&vid_d2d1_solid_brush);

    svr_maybe_free((void**)&vid_shader_mem);
}

void ProcState::vid_free_dynamic()
{
    svr_maybe_release(&hud_shade);
    svr_maybe_release(&credit_layout);
}

bool ProcState::set_credit(const wchar_t* text, unsigned title_chars)
{
    svr_maybe_release(&credit_layout);
    for (float& k : key_emphasis) k = 0;
    if (!movie_profile.title_enabled || !text[0]) return true;
    const int theme = movie_profile.hud_theme;
    const bool floating = theme == HUD_GLACIER || theme == HUD_MONO;
    credit_rule_offset = 0;

    const float scale = hud_scale() * hud_size(0);
    const float max_width = svr_max(1.0f, svr_min(760 * scale, movie_width - 56 * scale));
    const UINT32 length = static_cast<UINT32>(wcslen(text));
    // Use a single line for short Ember credits. Revert to the wrapped two-line
    // layout when either name is long. Preserve the original UTF-16 text.
    const bool inline_credit = theme == HUD_EMBER && title_chars < length &&
                               (length * 12.f * scale < max_width);
    if (inline_credit)
    {
        wchar_t* line = SVR_ALLOCA_NUM(wchar_t, length + 1);
        memcpy(line, text, (length + 1) * sizeof(wchar_t));
        line[title_chars] = L' ';
        text = line;
    }
    IDWriteTextFormat* format = NULL;
    static const wchar_t* families[] = {L"Arial", L"Arial", L"Segoe UI", L"Verdana", L"Courier New"};
    HRESULT hr = vid_dwrite_factory->CreateTextFormat(families[playlist_capture ? layout.font : 0], NULL,
                                                      theme == HUD_MONO ? DWRITE_FONT_WEIGHT_NORMAL
                                                                        : DWRITE_FONT_WEIGHT_SEMI_BOLD,
                                                      DWRITE_FONT_STYLE_NORMAL, DWRITE_FONT_STRETCH_NORMAL,
                                                      roundf((theme == HUD_GLACIER ? 23
                                                              : theme == HUD_EMBER ? 19
                                                                                   : 22) *
                                                             scale),
                                                      L"", &format);
    if (FAILED(hr)) return false;
    hr = vid_dwrite_factory->CreateTextLayout(text, length, format, max_width, (float)movie_height, &credit_layout);
    if (FAILED(hr))
    {
        format->Release();
        return false;
    }
    hr = credit_layout->SetTextAlignment(DWRITE_TEXT_ALIGNMENT_CENTER);
    if (SUCCEEDED(hr) && title_chars < length)
    {
        DWRITE_TEXT_RANGE byline = { title_chars + 1, length - title_chars - 1 };
        hr = credit_layout->SetFontSize(roundf((floating ? 14 : 16) * scale), byline);
        if (SUCCEEDED(hr)) hr = credit_layout->SetFontWeight(DWRITE_FONT_WEIGHT_NORMAL, byline);
        if (!floating)
        {
            ID2D1SolidColorBrush* tint = NULL;
            if (SUCCEEDED(hr)) hr = vid_d2d1_context->CreateSolidColorBrush(hud_accent(), &tint);
            if (SUCCEEDED(hr)) hr = credit_layout->SetDrawingEffect(tint, byline);
            svr_maybe_release(&tint);
        }
        else
        {
            // Measure the byline separately. HitTestTextPosition is not
            // available on every DirectWrite implementation.
            IDWriteTextLayout* author = NULL;
            if (SUCCEEDED(vid_dwrite_factory->CreateTextLayout(text + byline.startPosition, byline.length,
                    format, max_width, (float)movie_height, &author)))
            {
                DWRITE_TEXT_RANGE all = { 0, byline.length };
                author->SetFontSize(roundf(14 * scale), all);
                author->SetFontWeight(DWRITE_FONT_WEIGHT_NORMAL, all);
                DWRITE_TEXT_METRICS bounds = {};
                if (SUCCEEDED(author->GetMetrics(&bounds)) && bounds.lineCount == 1)
                    credit_rule_offset = bounds.width / 2;
                author->Release();
            }
        }
    }
    format->Release();
    DWRITE_TEXT_METRICS metrics = {};
    if (SUCCEEDED(hr)) hr = credit_layout->GetMetrics(&metrics);
    if (SUCCEEDED(hr) && metrics.lineCount != 2) credit_rule_offset = 0;
    if (FAILED(hr))
    {
        svr_maybe_release(&credit_layout);
        return false;
    }
    credit_bounds = D2D1::SizeF(ceilf(metrics.width) + 2 * roundf(12 * scale),
                                ceilf(metrics.height) + 2 * roundf(4 * scale));
    return true;
}

void ProcState::draw_credit()
{
    const float scale = hud_scale() * hud_size(0);
    const SvrVec2 pos = hud_origin(credit_bounds.width, credit_bounds.height, hud_align(0, {0, -100}));
    vid_d2d1_context->BeginDraw();
    vid_d2d1_context->SetTarget(encoder_d2d1_share_tex);
    const int theme = movie_profile.hud_theme;
    hud_begin_alpha();
    const float cx = playlist_capture && layout.align[0] != -101 ? pos.x + credit_bounds.width / 2 : movie_width / 2.f;
    const float left = roundf(cx - credit_layout->GetMaxWidth() / 2);
    const float top = pos.y + roundf(4 * scale);
    if (theme == HUD_GLACIER || theme == HUD_MONO)
    {
        hud_feather(cx, pos.y + credit_bounds.height * 0.30f, credit_bounds.width + 110 * scale, credit_bounds.height + 63 * scale);
        // Keep the fine rules clear of wrapped names.
        if (credit_rule_offset > 0 && credit_rule_offset + 34 * scale < cx)
        {
            const float y = roundf(pos.y + credit_bounds.height - 12 * scale);
            const float dx = roundf(credit_rule_offset + 10 * scale);
            const float w = roundf((theme == HUD_GLACIER ? 21 : 11) * scale);
            const float h = svr_max(1.f, roundf(1.25f * scale));
            const float ends[] = { cx - dx - w, cx + dx };
            for (float x : ends)
                hud_tile(D2D1::RectF(x, y, x + w, y + h), 0, hud_accent());
        }
        vid_d2d1_solid_brush->SetColor(D2D1::ColorF(0x03070B, 0.62f));
        vid_d2d1_context->DrawTextLayout(D2D1::Point2F(left, top + roundf(scale)), credit_layout, vid_d2d1_solid_brush);
    }
    else
    {
        const bool ember = theme == HUD_EMBER;
        hud_tile(D2D1::RectF(pos.x, pos.y, pos.x + credit_bounds.width, pos.y + credit_bounds.height),
                 roundf((ember ? 12 : 4) * scale), ember ? D2D1::ColorF(0x191510, 0.83f) :
                 D2D1::ColorF(0.055f, 0.075f, 0.09f, 0.84f));
    }
    vid_d2d1_solid_brush->SetColor(hud_ink(0, D2D1::ColorF(1, 1, 1)));
    vid_d2d1_context->DrawTextLayout(D2D1::Point2F(left, top), credit_layout, vid_d2d1_solid_brush);
    hud_end_alpha();
    vid_d2d1_context->EndDraw();
    vid_d2d1_context->SetTarget(NULL);
}

bool ProcState::vid_load_shader(const char* name)
{
    bool ret = false;

    char path[MAX_PATH];
    SVR_SNPRINTF(path, "%s\\data\\shaders\\%s", svr_resource_path, name);

    HANDLE h = CreateFileA(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);

    if (h == INVALID_HANDLE_VALUE)
    {
        DWORD error = GetLastError();

        svr_log("ERROR: Could not load shader %s (%lu)\n", name, error);
        goto rfail;
    }

    DWORD shader_size;
    ReadFile(h, vid_shader_mem, VID_SHADER_SIZE, &shader_size, NULL);

    vid_shader_size = shader_size;

    ret = true;
    goto rexit;

rfail:

rexit:
    if (h != INVALID_HANDLE_VALUE)
    {
        CloseHandle(h);
    }

    return ret;
}

bool ProcState::vid_create_shader(const char* name, void** shader, D3D11_SHADER_TYPE type)
{
    bool ret = false;
    HRESULT hr;

    if (!vid_load_shader(name))
    {
        goto rfail;
    }

    switch (type)
    {
        case D3D11_COMPUTE_SHADER:
        {
            hr = vid_d3d11_device->CreateComputeShader(vid_shader_mem, vid_shader_size, NULL, (ID3D11ComputeShader**)shader);
            break;
        }

        case D3D11_PIXEL_SHADER:
        {
            hr = vid_d3d11_device->CreatePixelShader(vid_shader_mem, vid_shader_size, NULL, (ID3D11PixelShader**)shader);
            break;
        }

        case D3D11_VERTEX_SHADER:
        {
            hr = vid_d3d11_device->CreateVertexShader(vid_shader_mem, vid_shader_size, NULL, (ID3D11VertexShader**)shader);
            break;
        }
    }

    if (FAILED(hr))
    {
        svr_log("ERROR: Could not create shader %s (%#x)\n", name, hr);
        goto rfail;
    }

    ret = true;
    goto rexit;

rfail:

rexit:
    return ret;
}

bool ProcState::vid_create_shaders_list(ProcShader* shaders, s32 num)
{
    bool ret = true;

    for (s32 i = 0; i < num; i++)
    {
        ProcShader* s = &shaders[i];

        if (!vid_create_shader(s->name, s->dest, s->type))
        {
            ret = false;
            break;
        }
    }

    return ret;
}

void ProcState::vid_update_constant_buffer(ID3D11Buffer* buffer, void* data, UINT size)
{
    D3D11_MAPPED_SUBRESOURCE mapped;
    HRESULT hr = vid_d3d11_context->Map(buffer, 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped);
    assert(SUCCEEDED(hr));

    memcpy(mapped.pData, data, size);

    vid_d3d11_context->Unmap(buffer, 0);
}

void ProcState::vid_clear_rtv(ID3D11RenderTargetView* rtv, float r, float g, float b, float a)
{
    float clear_color[] = { r, g, b, a };
    vid_d3d11_context->ClearRenderTargetView(rtv, clear_color);
}

s32 ProcState::vid_get_num_cs_threads(s32 unit)
{
    // Thread group divisor constant must match the thread count in the compute shaders!
    return svr_align32(unit, 8) >> 3;
}

bool ProcState::vid_start()
{
    if (playlist_capture || movie_profile.hud_theme == HUD_GLACIER || movie_profile.hud_theme == HUD_MONO)
    {
        // Cache a premultiplied mask with zero RGBA at the edge. This avoids
        // bright rectangles from straight-alpha gradient brushes on Wine.
        constexpr int size = 128;
        u32* pixels = SVR_ALLOCA_NUM(u32, size * size);
        for (int y = 0; y < size; ++y)
        {
            for (int x = 0; x < size; ++x)
            {
                const float u = x * (2.f / (size - 1)) - 1, v = y * (2.f / (size - 1)) - 1;
                const float t = svr_max(0.f, 1 - u * u - v * v);
                const u32 alpha = (u32)roundf(158.f * t * t * t);
                pixels[y * size + x] = alpha << 24;
            }
        }
        const auto props = D2D1::BitmapProperties1(D2D1_BITMAP_OPTIONS_NONE,
            D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED));
        if (FAILED(vid_d2d1_context->CreateBitmap(D2D1::SizeU(size, size), pixels, size * 4, props, &hud_shade)))
            return false;
    }
    return true;
}

void ProcState::vid_end()
{
}

D2D1_COLOR_F ProcState::vid_convert(SvrVec4I color)
{
    D2D1_COLOR_F ret;
    ret.r = color.x / 255.0f;
    ret.g = color.y / 255.0f;
    ret.b = color.z / 255.0f;
    ret.a = color.w / 255.0f;
    return ret;
}

D2D1_POINT_2F ProcState::vid_convert(SvrVec2I p)
{
    return D2D1::Point2F(p.x, p.y);
}

D2D1_POINT_2F ProcState::vid_convert(SvrVec2 p)
{
    return D2D1::Point2F(p.x, p.y);
}

// Try to find the font in the system.
IDWriteFontFace* ProcState::vid_create_font_face(const char* font_family, DWRITE_FONT_WEIGHT weight, DWRITE_FONT_STYLE style)
{
    HRESULT hr;
    IDWriteFontCollection* coll = NULL;
    IDWriteFontFamily* font_fam = NULL;
    IDWriteFont* font = NULL;
    IDWriteFontFace* font_face = NULL;

    wchar stupid_buf[128];
    svr_to_utf16(font_family, strlen(font_family), stupid_buf, SVR_ARRAY_SIZE(stupid_buf));

    vid_dwrite_factory->GetSystemFontCollection(&coll, FALSE);

    UINT font_index;
    BOOL font_exists;
    coll->FindFamilyName(stupid_buf, &font_index, &font_exists);

    if (!font_exists)
    {
        svr_console_msg_and_log("ERROR: The specified velo font %s is not installed in the system\n", font_family);
        goto rfail;
    }

    hr = coll->GetFontFamily(font_index, &font_fam);

    if (FAILED(hr))
    {
        svr_console_msg_and_log("ERROR: Could not get the font family of font %s\n", font_family);
        goto rfail;
    }

    hr = font_fam->GetFirstMatchingFont(weight, DWRITE_FONT_STRETCH_NORMAL, style, &font);

    if (FAILED(hr))
    {
        svr_console_msg_and_log("ERROR: Could not find the combination of font parameters (weight, stretch, style) in the font %s\n", font_family);
        goto rfail;
    }

    hr = font->CreateFontFace(&font_face);

    if (FAILED(hr))
    {
        svr_console_msg_and_log("ERROR: Could not create a font face of font %s\n", font_family);
        goto rfail;
    }

    goto rexit;

rfail:
    svr_maybe_release(&font_face);

rexit:
    svr_maybe_release(&coll);
    svr_maybe_release(&font_fam);
    svr_maybe_release(&font);

    return font_face;
}
