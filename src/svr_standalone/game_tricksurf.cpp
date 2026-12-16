// The engine tool supplies the view during the normal client render. SVR's next
// capture callback consumes that view once. Map loads never advance the clock.
#define NOMINMAX
#include "../tricksurf/replay.h"
#include "../tricksurf/credit.h"
#include "../tricksurf/camera_api.h"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <stdexcept>
#include <string>
#include "game_priv.h"
#include "svr_playlist_capture.h"
#include "encoder_shared.h"

namespace
{
namespace fs = std::filesystem;
enum class Phase
{
    idle,
    connect,
    map,
    probe,
    starting,
    playing,
    preview,
    stopping,
    done
};
struct Job
{
    Phase phase = Phase::idle;
    std::vector<tricksurf::Entry> entries;
    size_t index = 0;
    const TrickSurfCamera *camera = nullptr;
    TrickSurfSetFov set_fov = nullptr;
    tricksurf::Pose pose{};
    bool view_applied = false, reuse_scene = false;
    int frozen_tick = -1;
    bool probed = false;
    ULONGLONG deadline = 0;
    std::int64_t frame = 0, end = 0;
    int subsample = 0, samples_per_frame = 1, fps = 0;
    fs::path output, staging;
    std::string encoder_path;
} job;

#include "game_editor.h"
std::wstring env(const wchar_t *name);

void signal_done()
{
    HANDLE event = OpenEventW(EVENT_MODIFY_STATE, FALSE, env(L"SVR_TRICKSURF_EVENT").c_str());
    if (event)
    {
        SetEvent(event);
        CloseHandle(event);
    }
    game_engine_client_command("quit\n");
}

std::wstring env(const wchar_t *name)
{
    DWORD length = GetEnvironmentVariableW(name, nullptr, 0);
    if (!length)
        return {};
    std::wstring value(length, L'\0');
    DWORD read = GetEnvironmentVariableW(name, value.data(), length);
    if (!read || read >= length)
        return {};
    value.resize(read);
    return value;
}
void enter(Phase phase)
{
    if (job.phase == Phase::preview && phase != Phase::preview)
        game_run_cfgs_for_event("end");
    job.phase = phase;
    job.view_applied = false;
    job.deadline = GetTickCount64() + 60000;
}
void fail(const std::string &error)
{
    if (job.phase == Phase::done)
        return;
    enter(Phase::done);
    if (job.index < job.entries.size())
    {
        const auto &e = job.entries[job.index];
        svr_console_msg_and_log("TrickSurf: playlist line %u (%s)\n", e.line, tricksurf::utf8_path(e.file).c_str());
    }
    svr_console_msg_and_log("TrickSurf: %s\n", error.c_str());
    if (svr_movie_active())
        game_rec_end_movie();
    if (!job.staging.empty())
        DeleteFileW(job.staging.c_str());
    if (editor.data) editor.data->state = 6;
    editor.release();
    game_engine_client_command("quit\n");
}
bool view(float *eye, float *angles)
{
    if (job.phase != Phase::probe && job.phase != Phase::playing && job.phase != Phase::preview)
        return false;
    std::copy(job.pose.eye.begin(), job.pose.eye.end(), eye);
    angles[0] = job.pose.pitch;
    angles[1] = job.pose.yaw;
    angles[2] = 0;
    job.view_applied = true;
    return true;
}
bool on_map()
{
    if (!job.camera->in_game())
        return false;
    const char *map = job.camera->current_map();
    if (!map)
        return false;
    return !_stricmp(fs::path(map).stem().string().c_str(), job.entries[job.index].map.c_str());
}
void select_entry()
{
    enter(Phase::map);
    if (editor.data)
    {
        editor.data->entry = LONG(job.index + 1);
        editor.data->entries = LONG(job.entries.size());
        editor.data->state = 1;
    }
    const auto &e = job.entries[job.index];
    svr_console_msg_and_log("TrickSurf: loading line %u, map %s\n", e.line, e.map.c_str());
    if (job.set_fov)
        job.set_fov(e.options.fov);
    if (!on_map())
        game_engine_client_command(svr_va("map %s\n", e.map.c_str()));
}
bool prepare_output(std::string &error)
{
    job.output = env(L"SVR_TRICKSURF_OUTPUT");
    if (!job.output.is_absolute() || GetFileAttributesW(job.output.c_str()) != INVALID_FILE_ATTRIBUTES)
    {
        error = "expected a new absolute output path: " + tricksurf::utf8_path(job.output);
        return false;
    }
    // FFmpeg selects the muxer from the staging suffix, before publication.
    const auto ext = job.output.extension().wstring();
    if (_wcsicmp(ext.c_str(), L".mp4") && _wcsicmp(ext.c_str(), L".mov"))
    {
        error = "playlist movies require an MP4 or MOV destination";
        return false;
    }
    fs::path file = job.output.parent_path() / (L".svr-" + std::to_wstring(GetCurrentProcessId()) + L"-" +
                                                std::to_wstring(GetTickCount64()) + L".partial" + ext);
    job.encoder_path = tricksurf::utf8_path(file);
    if (job.encoder_path.size() >= sizeof(EncoderSharedMovieParams::dest_file))
    {
        error = "encoder output path is too long: " + job.encoder_path;
        return false;
    }
    HANDLE h = CreateFileW(file.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE)
    {
        DWORD code = GetLastError();
        error = "cannot create staging file " + job.encoder_path + " (Windows error " + std::to_string(code) + ")";
        return false;
    }
    CloseHandle(h);
    job.staging = std::move(file);
    return true;
}
void connect()
{
    HMODULE module = GetModuleHandleW(L"svr_tricksurf_camera64.dll");
    if (!module)
        return;
    auto setup = reinterpret_cast<TrickSurfConnect>(GetProcAddress(module, "svr_connect_camera"));
    if (!setup || !(job.camera = setup(view)))
        return;
    std::string error;
    job.set_fov = reinterpret_cast<TrickSurfSetFov>(GetProcAddress(module, "svr_set_camera_fov"));
    if (!tricksurf::load_playlist(env(L"SVR_TRICKSURF_PLAYLIST"), job.entries, error,
                                 env(L"SVR_TRICKSURF_TIMED_ONLY") != L"0",
                                 env(L"SVR_TRICKSURF_SMOOTH_LOOK") != L"0"))
    {
        fail(error);
        return;
    }
    for (size_t i = 0; i < job.entries.size(); ++i)
    {
        const auto &entry = job.entries[i];
        if ((entry.options.fov || !entry.options.fov_keys.empty()) && !job.set_fov)
        {
            job.index = i;
            fail("this clip requires FOV control. Reinstall the camera DLL from this release.");
            return;
        }
        if (!job.camera->valid_map(entry.map.c_str()))
        {
            job.index = i;
            fail("missing or invalid BSP: " + entry.map);
            return;
        }
    }
    if (!editor.live && !prepare_output(error))
    {
        fail(error);
        return;
    }
    select_entry();
}
void update_pose()
{
    const auto &entry = job.entries[job.index];
    auto local_sample = (job.frame - entry.first_frame) * job.samples_per_frame + job.subsample;
    const auto exposure =
        tricksurf::exposure_sample(entry, local_sample, job.fps * job.samples_per_frame,
                                   job.frame + 1 == job.end && job.subsample + 1 == job.samples_per_frame);
    job.reuse_scene = exposure.frozen && job.frozen_tick == exposure.tick;
    job.frozen_tick = exposure.frozen ? int(exposure.tick) : -1;
    // Keep the lens fixed during one exposure. Match the preview's final
    // sample, including the inclusive endpoint on the last frame.
    if (job.subsample == 0 && job.set_fov && !entry.options.fov_keys.empty())
    {
        const auto last = local_sample + job.samples_per_frame - 1;
        const double at =
            tricksurf::exposure_sample(entry, last, job.fps * job.samples_per_frame, job.frame + 1 == job.end).tick;
        job.set_fov(tricksurf::fov_at(entry.options, entry.first_tick + at));
    }
    job.pose = tricksurf::sample_entry(entry, exposure.tick);
    job.view_applied = false;
}
std::wstring credit_text(const std::string &utf8)
{
    if (utf8.empty())
        return {};
    const int bytes = static_cast<int>(utf8.size());
    const int chars = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, utf8.data(), bytes, nullptr, 0);
    std::wstring text(chars, L'\0');
    if (!chars || !MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, utf8.data(), bytes, text.data(), chars))
        throw std::runtime_error("invalid UTF-8 in replay credit");
    return text;
}
void begin_entry()
{
    const auto &entry = job.entries[job.index];
    const auto &o = entry.options;
    auto credit = tricksurf::replay_credit(entry.file);
    if (!o.title.empty()) credit.title = o.title;
    if (!o.player.empty()) credit.player = o.player;
    std::wstring text = credit_text(credit.title);
    const auto title_chars = static_cast<unsigned>(text.size());
    if (!credit.player.empty())
        text += L"\nby " + credit_text(credit.player);
    job.end = entry.past_last_frame;
    job.frozen_tick = -1;
    svr_console_msg_and_log("TrickSurf: line %u, ticks %d..%d at %.3fx, frames %lld..%lld\n", entry.line,
                            entry.first_tick, entry.first_tick + int(entry.replay.ticks.size()) - 1,
                            o.speed_milli / 1000.0, entry.first_frame, job.end - 1);
    if (!svr_playlist_set_layout(&o.layout) ||
        !svr_playlist_begin_clip_v2(text.c_str(), title_chars, job.end - job.frame, &o.style))
    {
        fail("could not prepare the clip HUD");
        return;
    }
    if (editor.data)
    {
        editor.data->total = LONG(job.entries.back().past_last_frame);
        editor.data->state = 3;
    }
    enter(Phase::playing);
    update_pose();
}
void finish()
{
    enter(Phase::stopping);
    if (editor.data) editor.data->state = 4;
    game_rec_end_movie();
    if (!svr_playlist_encode_ok())
    {
        fail("encoder could not finalize movie");
        return;
    }
    if (editor.stopped())
    {
        fail("capture cancelled during finalization");
        return;
    }
    if (!MoveFileExW(job.staging.c_str(), job.output.c_str(), MOVEFILE_WRITE_THROUGH))
    {
        fail("could not publish completed movie (Windows error " + std::to_string(GetLastError()) + ")");
        return;
    }
    job.staging.clear();
    enter(Phase::done);
    svr_console_msg_and_log("TrickSurf: finished %lld movie frames\n", job.frame);
    if (editor.data) editor.data->state = 5;
    editor.release();
    signal_done();
}
bool advance()
{
    if (job.phase == Phase::done)
        return false;
    if (editor.stopped())
    {
        if (!editor.live)
            fail("capture cancelled by the editor");
        else
        {
            enter(Phase::done);
            editor.data->state = 7;
            editor.release();
            signal_done();
        }
        return false;
    }
    if (job.phase == Phase::preview)
    {
        if (!editor.advance())
            fail("could not composite the live CS:S frame. Check the video profile and SVR log.");
        return false;
    }
    if (GetTickCount64() > job.deadline)
    {
        fail(job.phase == Phase::connect
                 ? "camera tool did not connect. Check Install-TrickSurfCamera.ps1 and the -tools launch."
                 : "timed out waiting for map, recording, or camera callback");
        return false;
    }
    if (job.phase == Phase::connect)
    {
        connect();
        return false;
    }
    if (job.phase == Phase::map)
    {
        if (!on_map())
            return false;
        game_engine_client_command("sv_cheats 1; hideconsole; hidepanel all; spectate; r_drawviewmodel 0; cl_drawhud 0\n");
        job.pose = tricksurf::sample_entry(job.entries[job.index], 0);
        job.pose.eye[2] += 8; // Probe both camera positions before allowing any frames into the movie.
        job.probed = false;
        enter(Phase::probe);
        return false;
    }
    if (job.phase == Phase::probe)
    {
        if (!job.view_applied || !on_map())
            return false;
        if (!job.probed)
        {
            job.pose = tricksurf::sample_entry(job.entries[job.index], 0);
            job.view_applied = false;
            job.probed = true;
        }
        else if (editor.live)
        {
            // Use the same synchronous material queue as movie capture. With
            // queued rendering the previous camera can still own the target.
            game_run_cfgs_for_event("start");
            enter(Phase::preview);
            editor.data->state = 2;
            svr_log("TrickSurf: live CS:S preview ready\n");
        }
        else if (svr_movie_active())
        {
            begin_entry();
        }
        else
        {
            enter(Phase::starting);
            game_engine_client_command(!_wcsicmp(job.output.extension().c_str(), L".mov")
                                           ? "startmovie svr-playlist.mov profile=tricksurf autostop=0 nowindupd=1\n"
                                           : "startmovie svr-playlist.mp4 profile=tricksurf autostop=0 nowindupd=1\n");
        }
        return false;
    }
    if (job.phase == Phase::starting)
    {
        if (!svr_movie_active())
            return false;
        job.fps = svr_get_video_frame_rate();
        job.samples_per_frame = svr_get_game_rate() / job.fps;
        std::string error;
        if (!tricksurf::schedule(job.entries, job.fps, error))
        {
            fail(error);
            return false;
        }
        begin_entry();
        return false;
    }
    if (job.phase != Phase::playing || !job.view_applied)
        return false;
    if (!on_map())
    {
        fail("unexpected map change during capture");
        return false;
    }
    bool first = job.subsample == 0 && job.frame == job.entries[job.index].first_frame;
    game_audio_frame();
    if (!svr_playlist_frame_v3(game_state.video_desc->get_game_texture(), job.pose.velocity.data(),
                               game_decode_buttons(job.pose.buttons), job.subsample, first, job.reuse_scene))
    {
        fail("capture failed at frame " + std::to_string(job.frame) + ", sample " + std::to_string(job.subsample + 1));
        return false;
    }
    ++game_state.rec_num_frames;
    job.deadline = GetTickCount64() + 60000;
    if (++job.subsample == job.samples_per_frame)
    {
        job.subsample = 0;
        ++job.frame;
        if (editor.data) editor.data->frame = LONG(job.frame);
        if (job.frame == job.end)
        {
            if (++job.index == job.entries.size())
                finish();
            else
                select_entry();
            return true;
        }
    }
    update_pose();
    return true;
}
} // namespace

void game_tricksurf_init()
{
    if (!env(L"SVR_TRICKSURF_PLAYLIST").empty())
    {
        if (!editor.open(env(L"SVR_EDITOR_CONTROL")))
            game_init_error("Could not open editor control file.");
        if (editor.live) svr_preview_enable();
        enter(Phase::connect);
    }
}
bool game_tricksurf_preview()
{
    return job.phase == Phase::preview;
}
bool game_tricksurf_active()
{
    return job.phase != Phase::idle;
}
bool game_tricksurf_update()
{
    try
    {
        return advance();
    }
    catch (const std::exception &ex)
    {
        fail(ex.what());
        return false;
    }
}
bool game_start_capture(const char *name, const char *profile, SvrStartMovieData *data)
{
    if (job.phase == Phase::starting && (!strcmp(name, "svr-playlist.mp4") || !strcmp(name, "svr-playlist.mov")))
        return svr_playlist_start(job.encoder_path.c_str(), profile, data);
    return svr_start(name, profile, data);
}
void game_tricksurf_start_failed()
{
    if (job.phase == Phase::starting)
        fail("could not start capture. Check the profile and encoder log.");
}
void game_tricksurf_interrupted()
{
    if (job.phase == Phase::playing || job.phase == Phase::map || job.phase == Phase::probe ||
        job.phase == Phase::starting)
    {
        // Called inside game_rec_end_movie. Let the caller close its encoder before exiting.
        enter(Phase::done);
        svr_console_msg_and_log("TrickSurf: recording interrupted. Partial movie at %s\n",
                                job.encoder_path.c_str());
        game_engine_client_command("quit\n");
    }
}
