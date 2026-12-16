#include "proc_priv.h"
#include "svr_api.h"
#include "svr_playlist_capture.h"

// Used for internal and external SVR.
// This layer if necessary translates operations from D3D9Ex to D3D11.

// -------------------------------------------------

ID3D11Device* svr_d3d11_device;
ID3D11DeviceContext* svr_d3d11_context;
IDirect3DDevice9Ex* svr_d3d9ex_device;

// For D3D9Ex, we have to create an additional D3D9Ex texture and then copy that to a D3D11 texture.
IDirect3DSurface9* svr_d3d9ex_content_surf;
IDirect3DSurface9* svr_d3d9ex_share_surf;
static IDirect3DQuery9* playlist_copy_done;
static ID3D11Query* playlist_read_done;

// For D3D11 we can read the game texture directly.
// Destination texture that we work with (Both D3D11 and D3D9Ex).
ID3D11Texture2D* svr_content_tex;
ID3D11ShaderResourceView* svr_content_srv;

// -------------------------------------------------

ProcState proc_state;

// -------------------------------------------------

bool svr_movie_running;

// -------------------------------------------------

bool integrated_init_done;

// -------------------------------------------------

int32_t svr_api_version()
{
    return SVR_API_VERSION;
}

int32_t svr_dll_version()
{
    return SVR_VERSION;
}

// Stuff that is created during init.
void free_all_static_svr_stuff()
{
    svr_maybe_release(&svr_d3d11_device);
    svr_maybe_release(&svr_d3d11_context);
    svr_maybe_release(&svr_d3d9ex_device);
}

// Stuff that is created during movie start.
void free_all_dynamic_svr_stuff()
{
    svr_maybe_release(&playlist_copy_done);
    svr_maybe_release(&playlist_read_done);
    svr_maybe_release(&svr_d3d9ex_content_surf);
    svr_maybe_release(&svr_d3d9ex_share_surf);
    svr_maybe_release(&svr_content_tex);
    svr_maybe_release(&svr_content_srv);
}

// Big hack but don't know any other way to do this.
// In standalone mode, the log and console would have already been opened by svr_standalone.dll.
// In integrated mode, we will have to open them ourselves to be sure we can output diagonstic messages.
void check_standalone_svr_mode(const char* svr_path)
{
    if (integrated_init_done)
    {
        return;
    }

#ifdef _WIN64
    if (GetModuleHandleA("svr_standalone64.dll"))
#else
    if (GetModuleHandleA("svr_standalone.dll"))
#endif
    {
        return; // Log already open in standalone mode.
    }

    char log_file_path[MAX_PATH];
    SVR_SNPRINTF(log_file_path, "%s\\data\\svr_log.txt", svr_path);

    svr_init_log(log_file_path, false);

    SYSTEMTIME lt;
    GetLocalTime(&lt);

    svr_log("SVR " SVR_ARCH_STRING " version %d (%02d/%02d/%04d %02d:%02d:%02d)\n", SVR_VERSION, lt.wDay, lt.wMonth, lt.wYear, lt.wHour, lt.wMinute, lt.wSecond);
    svr_log("This is a integrated version of SVR\n");
    svr_log("For more information see https://github.com/crashfort/SourceDemoRender\n");

    svr_console_init();

    integrated_init_done = true;
}

bool svr_init(const char* svr_path, IUnknown* game_device)
{
    bool ret = false;

    check_standalone_svr_mode(svr_path);

    // Adds a reference if successful.
    game_device->QueryInterface(IID_PPV_ARGS(&svr_d3d11_device));
    game_device->QueryInterface(IID_PPV_ARGS(&svr_d3d9ex_device));
    game_device->Release();

    if (svr_d3d11_device == NULL && svr_d3d9ex_device == NULL)
    {
        OutputDebugStringA("SVR (svr_init): The passed game_device is not a ID3D11Device or a IDirect3DDevice9Ex type\n");
        goto rfail;
    }

    if (svr_d3d11_device)
    {
        svr_log("Init for a D3D11 game\n");

        UINT device_flags = svr_d3d11_device->GetCreationFlags();
        UINT device_level = svr_d3d11_device->GetFeatureLevel();

        if (device_level < (UINT)D3D_FEATURE_LEVEL_12_0)
        {
            OutputDebugStringA("SVR (svr_init): The game D3D11 device must be created with D3D_FEATURE_LEVEL_12_0 or higher\n");
            goto rfail;
        }

        if (!(device_flags & D3D11_CREATE_DEVICE_BGRA_SUPPORT))
        {
            OutputDebugStringA("SVR (svr_init): The game D3D11 device must be created with the D3D11_CREATE_DEVICE_BGRA_SUPPORT flag\n");
            goto rfail;
        }

#ifdef SVR_DEBUG
        if (device_flags & D3D11_CREATE_DEVICE_DEBUG)
        {
            OutputDebugStringA("SVR (svr_init): The game D3D11 device has the debug layer enabled\n");
        }
#endif

        svr_d3d11_device->GetImmediateContext(&svr_d3d11_context);
    }

    // If we are a D3D9Ex game, we have to create a new D3D11 device for game_proc.
    else if (svr_d3d9ex_device)
    {
        svr_log("Init for a D3D9Ex game\n");

        // BGRA support needed for Direct2D interoperability.
        // It is also only intended to be used from a single thread.
        UINT device_create_flags = D3D11_CREATE_DEVICE_SINGLETHREADED | D3D11_CREATE_DEVICE_BGRA_SUPPORT;

#ifdef SVR_DEBUG
        device_create_flags |= D3D11_CREATE_DEVICE_DEBUG;
#endif

        // Should be good enough for all the features that we make use of.
        const D3D_FEATURE_LEVEL MINIMUM_DEVICE_LEVEL = D3D_FEATURE_LEVEL_12_0;

        HRESULT hr;

        D3D_FEATURE_LEVEL created_device_level;

        hr = D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, device_create_flags, &MINIMUM_DEVICE_LEVEL, 1, D3D11_SDK_VERSION, &svr_d3d11_device, &created_device_level, &svr_d3d11_context);

        if (FAILED(hr))
        {
            svr_log("ERROR: Could not create D3D11 device (%#x)\n", hr);
            goto rfail;
        }
    }

    if (!proc_state.init(svr_path, svr_d3d11_device))
    {
        goto rfail;
    }

    ret = true;
    goto rexit;

rfail:
    free_all_static_svr_stuff();

rexit:
    return ret;
}

bool svr_movie_active()
{
    return svr_movie_running;
}

void copy_shared_d3d9ex_tex_to_d3d11_tex()
{
    // If we are a D3D9Ex game, we have to copy over the game content texture to the D3D11 texture.
    if (svr_d3d9ex_device)
    {
        // Copy over the game content to the shared texture.
        // Don't use any filtering type because the source and destinations are both same size.
        svr_d3d9ex_device->StretchRect(svr_d3d9ex_content_surf, NULL, svr_d3d9ex_share_surf, NULL, D3DTEXF_NONE);
    }
}

static bool start_movie(const char* movie_name, const char* movie_profile, SvrStartMovieData* movie_data, bool playlist)
{
    ProcGameTexture game_texture = {};
    bool ret = false;

    if (svr_movie_running)
    {
        OutputDebugStringA("SVR (svr_start): Movie is already started. It is not allowed to call this now\n");
        return false;
    }

    if (!movie_data->game_tex_view)
    {
        svr_log("ERROR: No game surface available at movie startup\n");
        return false;
    }
    movie_data->game_tex_view->QueryInterface(IID_PPV_ARGS(&svr_d3d9ex_content_surf));
    movie_data->game_tex_view->QueryInterface(IID_PPV_ARGS(&svr_content_srv));
    svr_release(movie_data->game_tex_view);

    if (svr_d3d9ex_content_surf == NULL && svr_content_srv == NULL)
    {
        OutputDebugStringA("SVR (svr_start): The passed game texture view is not a ID3D11ShaderResourceView or a IDirect3DSurface9 type\n");
        goto rfail;
    }

    // We are a D3D11 game.
    if (svr_content_srv)
    {
        ID3D11Resource* content_res = NULL;
        svr_content_srv->GetResource(&content_res);
        content_res->QueryInterface(IID_PPV_ARGS(&svr_content_tex));

        svr_release(content_res);
        content_res = NULL;

        D3D11_TEXTURE2D_DESC tex_desc;
        svr_content_tex->GetDesc(&tex_desc);

        if (!(tex_desc.BindFlags & D3D11_BIND_RENDER_TARGET))
        {
            OutputDebugStringA("SVR (svr_start): The passed game texture must be created with D3D11_BIND_RENDER_TARGET\n");
            goto rfail;
        }
    }

    // We are a D3D9Ex game.
    else if (svr_d3d9ex_content_surf)
    {
        // Have to create a new texture that we can open in D3D11. This D3D9Ex texture will be copied to the game content texture every frame.

        D3DSURFACE_DESC desc;
        if (FAILED(svr_d3d9ex_content_surf->GetDesc(&desc)))
        {
            svr_log("ERROR: Cannot query game surface at movie startup\n");
            goto rfail;
        }
        if (playlist)
            svr_log("TrickSurf: D3D9 capture surface %u x %u, format %u\n", desc.Width, desc.Height, desc.Format);

        HRESULT hr;
        HANDLE d3d9ex_share_h = NULL;
        IDirect3DTexture9* d3d9ex_share_tex = NULL;

        hr = svr_d3d9ex_device->CreateTexture(desc.Width, desc.Height, 1, D3DUSAGE_RENDERTARGET, D3DFMT_A8R8G8B8, D3DPOOL_DEFAULT, &d3d9ex_share_tex, &d3d9ex_share_h);

        if (FAILED(hr))
        {
            svr_log("ERROR: Could not create D3D9Ex share texture (%#x)\n", hr);
            goto rfail;
        }

        hr = d3d9ex_share_tex->GetSurfaceLevel(0, &svr_d3d9ex_share_surf);

        svr_release(d3d9ex_share_tex);
        d3d9ex_share_tex = NULL;

        if (SUCCEEDED(hr)) hr = svr_d3d11_device->OpenSharedResource(d3d9ex_share_h, IID_PPV_ARGS(&svr_content_tex));
        if (SUCCEEDED(hr)) hr = svr_d3d11_device->CreateShaderResourceView(svr_content_tex, NULL, &svr_content_srv);
        if (FAILED(hr))
        {
            svr_log("ERROR: Cannot open shared video surface (%#x)\n", hr);
            goto rfail;
        }
    }

    game_texture.tex = svr_content_tex;
    game_texture.srv = svr_content_srv;

    if (!proc_state.start(movie_name, movie_profile, &game_texture, &movie_data->audio_params, playlist))
    {
        goto rfail;
    }

    // Immediately copy from the backbuffer so the first frame is not empty.
    copy_shared_d3d9ex_tex_to_d3d11_tex();

    svr_movie_running = !proc_state.live_preview;

    ret = true;
    goto rexit;

rfail:
    free_all_dynamic_svr_stuff();

rexit:
    return ret;
}

bool svr_start(const char* movie_name, const char* movie_profile, SvrStartMovieData* movie_data)
{
    return start_movie(movie_name, movie_profile, movie_data, false);
}

bool svr_playlist_start(const char* staging_path, const char* profile, SvrStartMovieData* data)
{
    return start_movie(staging_path, profile, data, true);
}

int32_t svr_get_game_rate()
{
    if (!svr_movie_running)
    {
        OutputDebugStringA("SVR (svr_get_game_rate): Movie is not started. It is not allowed to call this now\n");
        return 0;
    }

    return proc_state.get_game_rate();
}

int32_t svr_get_video_frame_rate()
{
    if (!svr_movie_running)
    {
        OutputDebugStringA("SVR (svr_get_game_rate): Movie is not started. It is not allowed to call this now\n");
        return 0;
    }

    return proc_state.movie_profile.video_fps;
}

void svr_stop()
{
    if (!svr_movie_running)
    {
        OutputDebugStringA("SVR (svr_stop): Movie is not started. It is not allowed to call this now\n");
        return;
    }

    proc_state.end();

    free_all_dynamic_svr_stuff();

    svr_movie_running = false;
}

void svr_frame()
{
    copy_shared_d3d9ex_tex_to_d3d11_tex();

    // The D3D11 texture now contains the game content.

    proc_state.new_video_frame();
    proc_state.studio_update();
}

bool svr_is_velo_enabled()
{
    return proc_state.is_velo_enabled();
}

bool svr_is_input_enabled()
{
    return proc_state.is_input_enabled();
}

bool svr_is_audio_enabled()
{
    return proc_state.is_audio_enabled();
}

void svr_give_velocity(float* xyz)
{
    SvrVec3 vec = { xyz[0], xyz[1], xyz[2] };
    proc_state.velo_give(vec);
}

void svr_give_buttons(SvrButtons buttons)
{
    proc_state.input_give(buttons);
}

void svr_give_audio(SvrWaveSample* samples, int32_t num_samples)
{
    proc_state.new_audio_samples(samples, num_samples);
}

bool svr_playlist_frame(IUnknown* target, const float velocity[3], SvrButtons buttons,
                        int subsample, bool first)
{
    return svr_playlist_frame_v3(target, velocity, buttons, subsample, first, false);
}

bool svr_playlist_frame_v3(IUnknown* target, const float velocity[3], SvrButtons buttons, int subsample, bool first,
                           bool reuse_scene)
{
    auto failure = [](const char* stage, HRESULT code)
    {
        svr_log("ERROR: %s (%#x)\n", stage, code);
        return false;
    };
    if (!target) return failure("Missing game surface", E_POINTER);
    IDirect3DSurface9* current = NULL;
    HRESULT hr = target->QueryInterface(IID_PPV_ARGS(&current));
    target->Release();
    if (FAILED(hr)) return failure("Cannot open D3D9 surface", hr);

    D3DSURFACE_DESC desc = {};
    hr = current->GetDesc(&desc);
    if (FAILED(hr))
    {
        current->Release();
        return failure("Cannot read D3D9 surface dimensions", hr);
    }
    if (desc.Width != (UINT)proc_state.source_width || desc.Height != (UINT)proc_state.source_height)
    {
        svr_log("ERROR: Unexpected D3D9 surface %u x %u, expected %d x %d\n", desc.Width, desc.Height,
                proc_state.source_width, proc_state.source_height);
        current->Release();
        return false;
    }
    // Reuse the previous synchronized, uncomposited scene during a freeze.
    // SVR still samples this frame and composites the HUD and fades once.
    if (!reuse_scene) hr = svr_d3d9ex_device->StretchRect(current, NULL, svr_d3d9ex_share_surf, NULL, D3DTEXF_NONE);
    current->Release();
    if (FAILED(hr)) return failure("D3D9 game surface copy failed", hr);

    // The D3D9 writer and D3D11 reader have independent command queues. A shared
    // handle alone can expose the previous map or pose while the copy is pending.
    if (!playlist_copy_done)
    {
        hr = svr_d3d9ex_device->CreateQuery(D3DQUERYTYPE_EVENT, &playlist_copy_done);
        if (FAILED(hr)) return failure("Cannot create D3D9 event query", hr);
    }
    if (!playlist_read_done)
    {
        D3D11_QUERY_DESC query = {D3D11_QUERY_EVENT, 0};
        hr = svr_d3d11_device->CreateQuery(&query, &playlist_read_done);
        if (FAILED(hr)) return failure("Cannot create D3D11 event query", hr);
    }
    hr = playlist_copy_done->Issue(D3DISSUE_END);
    if (FAILED(hr)) return failure("Cannot issue D3D9 event query", hr);
    ULONGLONG deadline = GetTickCount64() + 30000;
    while ((hr = playlist_copy_done->GetData(NULL, 0, D3DGETDATA_FLUSH)) == S_FALSE)
    {
        if (GetTickCount64() >= deadline) return failure("D3D9 copy timed out", hr);
        SwitchToThread();
    }
    if (FAILED(hr)) return failure("Cannot synchronize D3D9 copy", hr);

    // Each map can provide a new backbuffer. Retain only the shared work surface.
    svr_maybe_release(&svr_d3d9ex_content_surf);
    proc_state.movie_lagcomp_interp = 0;
    SvrVec3 speed = {velocity[0], velocity[1], velocity[2]};
    // Sample the speed readout on the first output frame of each refresh
    // interval. Commit the last shutter sample of that frame. The editor
    // reconstructs the same interval on seeks, including backward seeks.
    const auto frame = proc_state.clip_frame;
    const auto refresh = proc_state.movie_profile.velo_fps;
    const auto fps = proc_state.movie_profile.video_fps;
    if (first || proc_state.live_preview || frame == 0 || refresh >= fps ||
        frame * refresh / fps != (frame - 1) * refresh / fps)
    {
        proc_state.velo_latest_vectors = speed;
        proc_state.velo_accum_time = 0;
    }
    proc_state.input_give(buttons);

    if (proc_state.movie_profile.mosample_enabled)
        proc_state.mosample_new_video_frame(subsample);
    else
        proc_state.new_video_frame();
    svr_d3d11_context->End(playlist_read_done);
    svr_d3d11_context->Flush();
    deadline = GetTickCount64() + 30000;
    while ((hr = svr_d3d11_context->GetData(playlist_read_done, NULL, 0, D3D11_ASYNC_GETDATA_DONOTFLUSH)) == S_FALSE)
    {
        if (GetTickCount64() >= deadline) return failure("D3D11 read timed out", hr);
        SwitchToThread();
    }
    if (FAILED(hr)) return failure("Cannot synchronize D3D11 read", hr);
    if (!proc_state.encoder_ok) return failure("Encoder rejected frame. See encoder log", E_FAIL);
    return true;
}

bool svr_playlist_encode_ok()
{
    return proc_state.encoder_ok;
}

bool svr_playlist_set_layout(const HudLayout* layout)
{
    if (!layout || !layout->valid()) return false;
    proc_state.next_layout = *layout;
    return true;
}

bool svr_playlist_begin_clip_v2(const wchar_t* text, unsigned title_chars, unsigned long long frames,
                                const ClipStyle* style)
{
    if (!proc_state.apply_clip_style(*style)) return false;
    proc_state.clip_frame = 0;
    proc_state.clip_frames = frames;
    return proc_state.set_credit(text, title_chars);
}

static ID3D11Texture2D* preview_readback;

void svr_preview_enable()
{
    proc_state.live_preview = true; // Set before svr_init, in a dedicated CS:S session.
}

bool svr_preview_start(IUnknown* target)
{
    if (!target) return false;
    SvrStartMovieData data = {target};
    if (!start_movie("", "tricksurf", &data, true)) return false;
    D3D11_TEXTURE2D_DESC desc{};
    proc_state.encoder_share_tex->GetDesc(&desc);
    desc.Usage = D3D11_USAGE_STAGING;
    desc.BindFlags = 0;
    desc.MiscFlags = 0;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    if (FAILED(svr_d3d11_device->CreateTexture2D(&desc, nullptr, &preview_readback)))
    {
        svr_preview_close();
        return false;
    }
    svr_log("TrickSurf: live SVR compositor ready (%d x %d)\n", proc_state.movie_width, proc_state.movie_height);
    return true;
}

bool svr_preview_prepare(const SvrPreviewStyle* settings, const wchar_t* credit)
{
    const auto& s = *settings;
    auto& p = proc_state.playlist_defaults;
    p.video_fps = p.velo_fps = s.fps;
    p.mosample_enabled = s.samples > 1;
    p.mosample_mult = s.samples;
    p.mosample_exposure = s.exposure;
    p.velo_length = s.velocity;
    p.input_scale = s.key_scale;
    if (!svr_playlist_begin_clip_v2(credit, s.title_chars, s.frames, &s.style)) return false;
    proc_state.clip_frame = s.frame;
    // Recover the release trails from the source history, even on reverse seeks.
    memcpy(proc_state.key_emphasis, s.emphasis, sizeof(s.emphasis));
    return true;
}

bool svr_preview_pixels(unsigned char* bgra, unsigned capacity, unsigned* width, unsigned* height)
{
    unsigned w = proc_state.movie_width, h = proc_state.movie_height;
    if (!preview_readback || !w || !h || 4ULL * w * h > capacity) return false;
    svr_d3d11_context->CopyResource(preview_readback, proc_state.encoder_share_tex);
    D3D11_MAPPED_SUBRESOURCE pixels{};
    if (FAILED(svr_d3d11_context->Map(preview_readback, 0, D3D11_MAP_READ, 0, &pixels))) return false;
    for (unsigned y = 0; y < h; ++y)
        memcpy(bgra + y * w * 4, (unsigned char*)pixels.pData + y * pixels.RowPitch, w * 4);
    svr_d3d11_context->Unmap(preview_readback, 0);
    *width = w;
    *height = h;
    return true;
}

void svr_preview_close()
{
    svr_maybe_release(&preview_readback);
    proc_state.end();
    free_all_dynamic_svr_stuff();
}
