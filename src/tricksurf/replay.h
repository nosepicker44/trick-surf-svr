#pragma once
#include "clip.h"
#include <array>
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace tricksurf
{
constexpr int tick_rate = 100;
using Vec3 = std::array<float, 3>;
struct Tick
{
    Vec3 position{}, velocity{};
    float pitch{}, yaw{};
    std::uint32_t buttons{};
    int crouched = -1; // The physical hull, when present in the recording.
    float eye_offset = 64;
};
struct Replay
{
    int start{}, end{};
    double time{}, enter_velocity{};
    std::vector<Tick> ticks;
};
struct ClipOptions
{
    bool timed = false;
    int start = -1, end = -1; // Absolute, inclusive source tick overrides.
    int speed_milli = 1000, smooth = 0, fov = 0;
    int hold_in_ms = 0, hold_out_ms = 0;
    std::string title, player;
    ClipStyle style;
    HudLayout layout;
    struct Point
    {
        int tick;
        double value;
    };
    std::vector<Point> fov_keys, speed_keys, freezes;
    bool cinematic = false;
    std::vector<Point> camera_x, camera_y, camera_z, camera_pitch, camera_yaw;
};
struct Entry
{
    std::string map;
    std::filesystem::path file;
    unsigned line{};
    Replay replay;
    ClipOptions options;
    int first_tick = 0;
    std::int64_t first_frame = 0, past_last_frame = 0;
    struct Segment
    {
        double x, time, rate, slope, hold;
    };
    std::vector<Segment> clock;
    double motion_ms = 0;
};
struct Pose
{
    Vec3 eye{}, velocity{};
    float pitch{}, yaw{};
    std::uint32_t buttons{};
};
bool load_replay(const std::filesystem::path &path, Replay &out, std::string &error);
std::string utf8_path(const std::filesystem::path &path);
bool load_playlist(const std::filesystem::path &path, std::vector<Entry> &out, std::string &error,
                   bool timed_only = false, bool smooth_look = false);
Pose sample(const Replay &replay, double tick);
Pose camera_pose(const ClipOptions &options, Pose pose, double absolute_tick);
Pose sample_entry(const Entry &entry, double tick);
struct ExposureSample
{
    double tick;
    bool frozen;
};
ExposureSample exposure_sample(const Entry &entry, std::int64_t sample, int rate, bool last);
bool schedule(std::vector<Entry> &entries, int fps, std::string &error);
struct FrameClock
{
    double total = 0, compensation = 0;
    std::int64_t add(int count, int speed_milli, int holds, double variable_ms, int fps);
};
bool build_clock(Entry &e, int count, std::string &error);
double tick_at_ms(const Entry &e, double ms);
double ms_at_tick(const Entry &e, double tick);
int fov_at(const ClipOptions &options, double absolute_tick);
double source_tick(const Entry &entry, std::int64_t local_sample, int samples_per_second);
// Quantize cumulative boundaries once, so hundreds of short clips cannot accumulate rounding error.
std::int64_t end_frame(std::int64_t total_ticks, int fps);
} // namespace tricksurf
