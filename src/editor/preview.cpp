// One translation unit, as in svr_standalone. Use the renderer's exact options,
// importer, smoothing, interpolation and credit resolution from the desktop UI.
#include "../tricksurf/replay.cpp"
#include "../tricksurf/credit.cpp"
#include <memory>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

namespace tricksurf
{
struct Preview
{
    Replay full;
    Entry cut;
    int first = 0;
    std::string info;
};
static thread_local std::string error_text;
API const char *preview_error() { return error_text.c_str(); }

API Preview *preview_open(const char *file, const char *overrides)
{
    try
    {
        Entry entry;
        entry.file = std::filesystem::u8path(file);
        entry.options.timed = true;
        entry.options.smooth = 100;
        auto p = std::make_unique<Preview>();
        auto &r = p->full;
        if (!read_options(entry, overrides, error_text) || !load_replay(entry.file, r, error_text))
            return nullptr;
        const auto &o = entry.options;
        const auto &s = o.style;
        if (r.ticks.size() > INT_MAX)
            throw std::runtime_error("Too many replay ticks");
        const int count = int(r.ticks.size());
        int first = o.start >= 0 ? o.start : o.timed ? r.start : 0;
        int last = o.end >= 0 ? o.end : o.timed ? r.end : count - 1;
        if (o.smooth) smooth_camera_look(r.ticks, o.smooth);
        // Keep the whole recording available for editing even with invalid trims.
        if (first <= last && last < count)
        {
            p->first = first;
            entry.first_tick = first;
            entry.replay = std::move(r);
            if (!build_clock(entry, last - first + 1, error_text)) return nullptr;
            r = std::move(entry.replay);
            entry.replay.ticks.assign(r.ticks.begin() + first, r.ticks.begin() + last + 1);
        }
        const auto &l = o.layout;
        json11::Json::array layout;
        for (int v : l.align)
            layout.emplace_back(v);
        for (int v : l.colors)
            layout.emplace_back(v);
        for (int v : l.scale)
            layout.emplace_back(v);
        for (int v : {l.opacity, l.spacing, l.font})
            layout.emplace_back(v);
        const auto credit = replay_credit(entry.file);
        auto curve = [](const std::vector<ClipOptions::Point> &points)
        {
            json11::Json::array values;
            for (const auto &p : points)
                values.emplace_back(json11::Json::array{p.tick, p.value});
            return values;
        };
        const char *names[] = {"classic", "glacier", "mono", "ember"};
        p->info = json11::Json(json11::Json::object{{"count", count},
                                                    {"timed_start", r.start},
                                                    {"timed_end", r.end},
                                                    {"variable_ms", entry.motion_ms},
                                                    {"layout", layout},
                                                    {"camera", o.cinematic ? "cinematic" : "recorded"},
                                                    {"camera_x", curve(o.camera_x)},
                                                    {"camera_y", curve(o.camera_y)},
                                                    {"camera_z", curve(o.camera_z)},
                                                    {"camera_pitch", curve(o.camera_pitch)},
                                                    {"camera_yaw", curve(o.camera_yaw)},
                                                    {"fov_keys", curve(o.fov_keys)},
                                                    {"speed_keys", curve(o.speed_keys)},
                                                    {"freeze", curve(o.freezes)},
                                                    {"start", first},
                                                    {"end", last},
                                                    {"speed", o.speed_milli / 1000.0},
                                                    {"smooth", o.smooth},
                                                    {"fov", o.fov},
                                                    {"hold_in_ms", o.hold_in_ms},
                                                    {"hold_out_ms", o.hold_out_ms},
                                                    {"fade_in_ms", s.fade_in_ms},
                                                    {"fade_out_ms", s.fade_out_ms},
                                                    {"accent", s.accent},
                                                    {"hud_theme", s.theme < 0 ? "" : names[s.theme]},
                                                    {"title_enabled", s.title_enabled},
                                                    {"input_enabled", s.input_enabled},
                                                    {"velo_enabled", s.velo_enabled},
                                                    {"title", o.title.empty() ? credit.title : o.title},
                                                    {"player", o.player.empty() ? credit.player : o.player}})
                      .dump();
        p->cut = std::move(entry);
        return p.release();
    }
    catch (const std::exception &e) { error_text = e.what(); return nullptr; }
}
API void preview_close(Preview *p) { delete p; }
API const char *preview_info(Preview *p) { return p->info.c_str(); }
API void preview_sample(Preview *p, double tick, bool cut, Pose *out)
{
    if (!std::isfinite(tick)) tick = 0;
    *out = cut && !p->cut.replay.ticks.empty() ? sample_entry(p->cut, tick - p->first)
                                               : camera_pose(p->cut.options, sample(p->full, tick), tick);
}
API double preview_tick(Preview *p, double ms)
{
    return p->first + tick_at_ms(p->cut, ms);
}
API double preview_time(Preview *p, double tick)
{
    return ms_at_tick(p->cut, tick - p->first);
}
API int preview_fov(Preview *p, double tick)
{
    return fov_at(p->cut.options, tick);
}
API double preview_exposure(Preview *p, int64_t index, int rate, bool last, Pose *out)
{
    if (rate <= 0 || p->cut.replay.ticks.empty()) return p->first;
    double x = exposure_sample(p->cut, index, rate, last).tick;
    if (out) *out = sample_entry(p->cut, x);
    return p->first + x;
}
API uint32_t preview_freezes(Preview *p, int64_t first, int rate, int count, bool last)
{
    if (rate <= 0 || count < 1 || count > 32 || p->cut.replay.ticks.empty()) return 0;
    uint32_t mask = 0;
    for (int i = 0; i < count; ++i)
        if (exposure_sample(p->cut, first + i, rate, last && i + 1 == count).frozen) mask |= uint32_t(1) << i;
    return mask;
}

API void preview_schedule(const double *rows, int n, int fps, int64_t *ends)
{
    FrameClock clock;
    for (int i = 0; i < n; ++i, rows += 4)
        ends[i] = clock.add(int(rows[0]), int(rows[1]), int(rows[2]), rows[3], fps);
}
API void preview_tracks(Preview *p, uint32_t *keys, uint8_t *hull)
{
    for (const auto &tick : p->full.ticks)
    {
        *keys++ = tick.buttons;
        *hull++ = tick.crouched != 0;
    }
}
API void preview_graph(Preview *p, float *out)
{
    for (const auto &tick : p->full.ticks)
    {
        *out++ = tick.position[0];
        *out++ = tick.position[1];
        *out++ = tick.position[2];
        *out++ = std::hypot(tick.velocity[0], tick.velocity[1]);
    }
}
}
