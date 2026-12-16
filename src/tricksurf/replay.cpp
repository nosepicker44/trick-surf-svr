#include "replay.h"
#include <algorithm>
#include <charconv>
#include <cmath>
#include <climits>
#include <set>
#include <limits>
#include <fstream>
#include <string_view>
#include <zlib.h>

namespace tricksurf
{
namespace
{
using View = std::string_view;
View trim(View s)
{
    auto first = s.find_first_not_of(" \t\r");
    return first == View::npos ? View{} : s.substr(first, s.find_last_not_of(" \t\r") - first + 1);
}
View field(View &row)
{
    auto sep = row.find('|');
    auto value = trim(row.substr(0, sep));
    row = sep == View::npos ? View{} : row.substr(sep + 1);
    return value;
}
template <class T> bool number(View s, T &value)
{
    if (s.empty())
        return false;
    if (s.front() == '+')
        s.remove_prefix(1);
    if (s.empty())
        return false;
    auto result = std::from_chars(s.data(), s.data() + s.size(), value);
    return result.ec == std::errc{} && result.ptr == s.data() + s.size() && std::isfinite(double(value));
}
bool tick_marker(View value, int &tick)
{
    // Some TrickSurf exports serialize integral tick markers as e.g. "300.0".
    const auto dot = value.find('.');
    if (dot != View::npos)
    {
        if (dot + 1 == value.size() || value.find_first_not_of('0', dot + 1) != View::npos)
            return false;
        value = value.substr(0, dot);
    }
    return number(value, tick);
}
bool parse_row(View row, bool header, Replay &r)
{
    if (header)
    {
        return tick_marker(field(row), r.start) && tick_marker(field(row), r.end) && number(field(row), r.time) &&
               number(field(row), r.enter_velocity);
    }
    Tick t;
    for (auto &value : t.position)
        if (!number(field(row), value))
            return false;
    if (!number(field(row), t.pitch) || !number(field(row), t.yaw) || !number(field(row), t.buttons))
        return false;
    // Extended TrickSurf rows append four booleans. The third is the player's
    // crouched hull. The Duck command can be released while a ramp blocks standing.
    auto flag = [](View v) { return v == "0" || v == "1"; };
    auto extra1 = field(row), extra2 = field(row), hull = field(row), extra4 = field(row);
    if (flag(extra1) && flag(extra2) && flag(hull) && flag(extra4))
        t.crouched = hull == "1";
    r.ticks.push_back(t);
    return true;
}
double distance(const Vec3 &a, const Vec3 &b)
{
    return std::hypot(double(b[0]) - a[0], double(b[1]) - a[1], double(b[2]) - a[2]);
}
bool teleport(const Tick &a, const Tick &b)
{
    return distance(a.position, b.position) > 7000.0 / tick_rate;
}
void derive_velocity(std::vector<Tick> &ticks)
{
    std::vector<double> dz(ticks.size());
    for (size_t i = 1; i < ticks.size(); ++i)
        dz[i] = double(ticks[i].position[2]) - ticks[i - 1].position[2];
    // The client suppresses the one-tick vertical shift associated with changing hull height.
    for (size_t i = 2; i + 1 < ticks.size(); ++i)
    {
        if (std::abs(dz[i] - dz[i - 1]) < 4 || std::abs(dz[i + 1] - dz[i - 1]) > 1)
            continue;
        for (size_t j = i > 3 ? i - 3 : 1; j <= i; ++j)
        {
            if ((ticks[j].buttons ^ ticks[j - 1].buttons) & 4)
            {
                dz[i] = (dz[i - 1] + dz[i + 1]) * 0.5;
                break;
            }
        }
    }
    for (size_t i = 1; i < ticks.size(); ++i)
    {
        const auto &prev = ticks[i - 1];
        auto &cur = ticks[i];
        double dx = double(cur.position[0]) - prev.position[0], dy = double(cur.position[1]) - prev.position[1];
        cur.velocity = std::hypot(dx, dy, dz[i]) * tick_rate > 7000
                           ? prev.velocity
                           : Vec3{float(dx * tick_rate), float(dy * tick_rate), float(dz[i] * tick_rate)};
    }
    if (ticks.size() > 1)
        ticks[0].velocity = ticks[1].velocity;
}
double spline(double a, double b, double c, double d, double t)
{
    return b + 0.5 * t * ((c - a) + t * ((2 * a - 5 * b + 4 * c - d) + t * (3 * (b - c) + d - a)));
}
double angle_delta(double a, double b)
{
    return b - a - 360 * std::floor((b - a + 180) / 360);
}
double angle(double a, double b, double c, double d, double t)
{
    return b + spline(angle_delta(b, a), 0, angle_delta(b, c), angle_delta(b, d), t);
}
void derive_camera(std::vector<Tick> &ticks)
{
    // In the air a hull change also moves the recorded foot origin by 8.5 units.
    // Ease only the resulting change in eye height. Jumps, ramps and turns retain
    // their recorded positions and times.
    constexpr int ease_ticks = 12;
    constexpr double air_hull_shift = 8.5;
    bool crouched = (ticks.front().buttons & 4) != 0;
    int level_ticks = 0;
    for (size_t i = 0; i < ticks.size(); ++i)
    {
        Tick &cur = ticks[i];
        const bool requested = (cur.buttons & 4) != 0;
        const bool cut = !i || teleport(ticks[i - 1], cur);
        const bool previous = crouched;
        const double dz = cut ? 0 : double(cur.position[2]) - ticks[i - 1].position[2];
        double shift = 0;
        if (!cut && i >= 2 && i + 1 < ticks.size() && !teleport(ticks[i - 2], ticks[i - 1]) &&
            !teleport(cur, ticks[i + 1]))
        {
            double before = double(ticks[i - 1].position[2]) - ticks[i - 2].position[2];
            double after = double(ticks[i + 1].position[2]) - cur.position[2];
            double impulse = dz - (before + after) * 0.5;
            if (std::abs(std::abs(impulse) - air_hull_shift) < 1.25 && std::abs(before - after) < 1.5)
                shift = std::copysign(air_hull_shift, impulse);
        }
        level_ticks = !cut && std::abs(dz) < 0.025 ? level_ticks + 1 : 0;
        if (cur.crouched >= 0)
            crouched = cur.crouched != 0;
        else if (cut || level_ticks >= 6)
            crouched = requested;
        else if (shift > 0 && (requested || (ticks[i - 1].buttons & 4)))
            crouched = true;
        else if (shift < 0 && (!requested || !(ticks[i - 1].buttons & 4)))
            crouched = false;

        cur.crouched = crouched;
        cur.eye_offset += crouched ? -18.0f : 0.0f;
        if (cut || previous == crouched)
            continue;
        double eye_step = (crouched ? -18.0 : 18.0) + ((crouched == (shift > 0)) ? shift : 0);
        for (int j = 0; j < ease_ticks && i + j < ticks.size(); ++j)
        {
            if (j && teleport(ticks[i + j - 1], ticks[i + j]))
                break;
            double t = double(j) / ease_ticks;
            ticks[i + j].eye_offset -= float(eye_step * (1 - t * t * (3 - 2 * t)));
        }
    }
}
void smooth_camera_look(std::vector<Tick> &ticks, int strength)
{
    // A centered three-tick filter preserves constant turn rate and adds no
    // time shift. Never blend across teleports or abrupt recorded camera cuts.
    if (ticks.size() < 3)
        return;
    Tick left = ticks.front();
    for (size_t i = 1; i + 1 < ticks.size(); ++i)
    {
        Tick center = ticks[i];
        const auto &right = ticks[i + 1];
        if (!teleport(left, center) && !teleport(center, right))
        {
            auto filtered = [strength](float a, float b, float c) {
                double before = angle_delta(b, a), after = angle_delta(b, c);
                return std::abs(before) < 45 && std::abs(after) < 45 ? float(b + (before + after) * strength / 400) : b;
            };
            ticks[i].pitch = filtered(left.pitch, center.pitch, right.pitch);
            ticks[i].yaw = filtered(left.yaw, center.yaw, right.yaw);
        }
        left = center;
    }
}

using Keys = std::set<std::string>;

bool read_option(View pair, ClipOptions &o, const ClipOptions &defaults, Keys &seen, std::string &error)
{
    const auto eq = pair.find('=');
    const auto key = trim(pair.substr(0, eq));
    if (eq == View::npos || key.empty() || pair.find_first_of("|\r\n") != View::npos || pair.find('\0') != View::npos)
    {
        error = "expected key=value";
        return false;
    }
    if (!seen.emplace(key).second)
    {
        error = "duplicate option " + std::string(key);
        return false;
    }
    const auto value = trim(pair.substr(eq + 1));
    error = "invalid " + std::string(key) + " value '" + std::string(value) + "'";
    if (value.empty())
        return false;
    const bool reset = value == "auto";
    auto integer = [&](int &dest, int low, int high, int fallback) {
        if (reset)
        {
            dest = fallback;
            return true;
        }
        return number(value, dest) && dest >= low && dest <= high;
    };
    if (key == "range")
    {
        o.timed = reset ? defaults.timed : value == "timed";
        return reset || value == "timed" || value == "full";
    }
    if (key == "start") return integer(o.start, 0, INT_MAX, -1);
    if (key == "end") return integer(o.end, 0, INT_MAX, -1);
    if (key == "smooth") return integer(o.smooth, 0, 100, defaults.smooth);
    if (key == "fov") return integer(o.fov, 30, 140, 0);
    if (key == "hold_in_ms") return integer(o.hold_in_ms, 0, 60000, 0);
    if (key == "hold_out_ms") return integer(o.hold_out_ms, 0, 60000, 0);
    if (key == "hud_layout")
    {
        o.layout = {};
        if (reset) return true;
        View rest = value;
        auto next = [&](auto &v, bool last = false)
        {
            auto comma = rest.find(',');
            if ((comma == View::npos) != last || !number(trim(rest.substr(0, comma)), v)) return false;
            if (!last) rest.remove_prefix(comma + 1);
            return true;
        };
        for (auto &v : o.layout.align)
            if (!next(v)) return false;
        for (auto &v : o.layout.colors)
            if (!next(v)) return false;
        for (auto &v : o.layout.scale)
            if (!next(v)) return false;
        return next(o.layout.opacity) && next(o.layout.spacing) && next(o.layout.font, true) && o.layout.valid();
    }
    if (key == "camera")
    {
        o.cinematic = value == "cinematic";
        return reset || o.cinematic || value == "recorded";
    }
    struct Track
    {
        View name;
        std::vector<ClipOptions::Point> &points;
        double low, high;
    };
    Track tracks[] = {{"fov_keys", o.fov_keys, 30, 140},
                      {"speed_keys", o.speed_keys, .1, 4},
                      {"freeze", o.freezes, 1, 60000},
                      {"camera_x", o.camera_x, -4096, 4096},
                      {"camera_y", o.camera_y, -4096, 4096},
                      {"camera_z", o.camera_z, -4096, 4096},
                      {"camera_pitch", o.camera_pitch, -180, 180},
                      {"camera_yaw", o.camera_yaw, -360, 360}};
    for (auto &track : tracks)
    {
        if (key != track.name) continue;
        auto &points = track.points;
        points.clear();
        if (reset) return true;
        View rest = value;
        for (;;)
        {
            auto comma = rest.find(',');
            auto pair = trim(rest.substr(0, comma));
            auto colon = pair.find(':');
            ClipOptions::Point point{};
            if (colon == View::npos || !number(pair.substr(0, colon), point.tick) || point.tick < 0 ||
                (!points.empty() && point.tick <= points.back().tick) || !number(pair.substr(colon + 1), point.value) ||
                points.size() >= 4096)
                return false;
            const auto v = point.value;
            if (v < track.low || v > track.high || (key == "freeze" && std::floor(v) != v)) return false;
            points.push_back(point);
            if (comma == View::npos) break;
            rest.remove_prefix(comma + 1);
        }
        return true;
    }
    if (key == "speed")
    {
        if (reset)
        {
            o.speed_milli = 1000;
            return true;
        }
        const auto dot = value.find('.');
        if (value.find_first_not_of("0123456789.") != View::npos ||
            (dot != View::npos && (dot + 1 == value.size() || value.size() - dot > 4)))
            return false;
        double speed;
        if (!number(value, speed) || speed < 0.1 || speed > 4)
            return false;
        o.speed_milli = int(std::round(speed * 1000));
        return true;
    }
    if (key == "title" || key == "player")
    {
        if (value.size() > 512)
            return false;
        (key == "title" ? o.title : o.player) = reset ? View{} : value;
        return true;
    }
    auto &style = o.style;
    if (key == "title_enabled") return integer(style.title_enabled, 0, 1, -1);
    if (key == "velo_enabled") return integer(style.velo_enabled, 0, 1, -1);
    if (key == "input_enabled") return integer(style.input_enabled, 0, 1, -1);
    if (key == "fade_in_ms") return integer(style.fade_in_ms, 0, 2000, -1);
    if (key == "fade_out_ms") return integer(style.fade_out_ms, 0, 2000, -1);
    if (key == "hud_theme")
    {
        style.theme = tricksurf_theme_index(value);
        return reset || style.theme >= 0;
    }
    if (key == "accent")
    {
        if (reset)
        {
            style.accent = -1;
            return true;
        }
        if (value.size() != 7 || value.front() != '#' || value.find_first_not_of("0123456789abcdefABCDEF", 1) != View::npos)
            return false;
        return std::from_chars(value.data() + 1, value.data() + 7, style.accent, 16).ec == std::errc{};
    }
    error = "unknown clip option " + std::string(key);
    return false;
}

View clean_line(View line, unsigned n)
{
    if (n == 1 && line.substr(0, 3) == "\xef\xbb\xbf")
        line.remove_prefix(3);
    return trim(line);
}

bool read_options(Entry &entry, View overrides, std::string &error)
{
    auto sidecar = entry.file;
    sidecar += ".ini";
    const ClipOptions defaults = entry.options;
    std::error_code ec;
    if (std::filesystem::exists(sidecar, ec))
    {
        std::ifstream input(sidecar);
        std::string line;
        unsigned n = 0;
        Keys keys;
        while (std::getline(input, line))
        {
            auto row = clean_line(line, ++n);
            if (row.empty() || row.front() == '#')
                continue;
            if (!read_option(row, entry.options, defaults, keys, error))
            {
                error = utf8_path(sidecar) + " line " + std::to_string(n) + ": " + error;
                return false;
            }
        }
        if (input.bad() || !input.is_open())
        {
            error = "cannot read " + utf8_path(sidecar);
            return false;
        }
    }
    if (ec)
    {
        error = "cannot check " + utf8_path(sidecar) + ": " + ec.message();
        return false;
    }

    Keys keys;
    // Each override begins with its own separator, including an invalid trailing pipe.
    while (!overrides.empty())
    {
        overrides.remove_prefix(1);
        auto next = overrides.find('|');
        if (!read_option(trim(overrides.substr(0, next)), entry.options, defaults, keys, error))
            return false;
        if (next == View::npos)
            break;
        overrides.remove_prefix(next);
    }
    return true;
}

bool prepare_clip(Entry &e, View overrides, std::string &error)
{
    if (!read_options(e, overrides, error) || !load_replay(e.file, e.replay, error))
        return false;
    auto &r = e.replay;
    const auto &o = e.options;
    if (r.ticks.size() > INT_MAX)
    {
        error = "too many ticks";
        return false;
    }
    const int first = o.start >= 0 ? o.start : o.timed ? r.start : 0;
    const int last = o.end >= 0 ? o.end : o.timed ? r.end : int(r.ticks.size()) - 1;
    if (last < first || last >= int(r.ticks.size()))
    {
        error = "invalid inclusive range " + std::to_string(first) + ".." + std::to_string(last) +
                " for " + std::to_string(r.ticks.size()) + " recorded ticks";
        return false;
    }
    if (o.smooth)
        smooth_camera_look(r.ticks, o.smooth);
    e.first_tick = first;
    if (!build_clock(e, last - first + 1, error)) return false;
    if (o.timed || o.start >= 0 || o.end >= 0)
    {
        r.ticks.resize(size_t(last) + 1);
        r.ticks.erase(r.ticks.begin(), r.ticks.begin() + first);
        r.end = last - first;
        r.start = 0;
    }
    return true;
}
} // namespace

bool load_replay(const std::filesystem::path &path, Replay &out, std::string &error)
{
    std::ifstream input(path, std::ios::binary);
    if (!input)
    {
        error = "cannot open replay";
        return false;
    }
    unsigned char signature[2]{};
    input.read(reinterpret_cast<char *>(signature), 2);
    input.clear();
    input.seekg(0);
    bool gzip = signature[0] == 0x1f && signature[1] == 0x8b;
    z_stream stream{};
    if (gzip && inflateInit2(&stream, 16 + MAX_WBITS) != Z_OK)
    {
        error = "cannot initialize gzip";
        return false;
    }
    struct Cleanup
    {
        z_stream *s;
        ~Cleanup()
        {
            if (s)
                inflateEnd(s);
        }
    } cleanup{gzip ? &stream : nullptr};
    Replay parsed;
    std::string pending;
    size_t line = 1;
    auto consume = [&](const char *data, size_t count) {
        View block(data, count);
        while (!block.empty())
        {
            auto newline = block.find('\n');
            pending.append(block.substr(0, newline));
            if (pending.size() > 65536)
            {
                error = "oversized row " + std::to_string(line);
                return false;
            }
            if (newline == View::npos)
                break;
            if (!parse_row(pending, line == 1, parsed))
            {
                error = "invalid replay row " + std::to_string(line);
                return false;
            }
            ++line;
            pending.clear();
            block.remove_prefix(newline + 1);
        }
        return true;
    };
    unsigned char bytes[16384], expanded[16384];
    bool finished = false;
    while (input.read(reinterpret_cast<char *>(bytes), sizeof(bytes)) || input.gcount())
    {
        const auto count = static_cast<unsigned>(input.gcount());
        if (!gzip)
        {
            if (!consume(reinterpret_cast<char *>(bytes), count))
                return false;
            continue;
        }
        stream.next_in = bytes;
        stream.avail_in = count;
        while (stream.avail_in)
        {
            if (finished)
            {
                error = "trailing data after gzip replay";
                return false;
            }
            stream.next_out = expanded;
            stream.avail_out = sizeof(expanded);
            int result = inflate(&stream, Z_NO_FLUSH);
            if (result != Z_OK && result != Z_STREAM_END)
            {
                error = "invalid gzip replay";
                return false;
            }
            finished = result == Z_STREAM_END;
            if (!consume(reinterpret_cast<char *>(expanded), sizeof(expanded) - stream.avail_out))
                return false;
        }
    }
    if (input.bad() || (gzip && !finished))
    {
        error = "incomplete replay stream";
        return false;
    }
    if (!pending.empty() && !parse_row(pending, line == 1, parsed))
    {
        error = "invalid replay row " + std::to_string(line);
        return false;
    }
    if (parsed.ticks.empty())
    {
        error = "replay has no ticks";
        return false;
    }
    if (parsed.start < 0 || parsed.end < parsed.start || parsed.time < 0)
    {
        error = "invalid timing in replay row 1";
        return false;
    }
    derive_velocity(parsed.ticks);
    derive_camera(parsed.ticks);
    out = std::move(parsed);
    return true;
}

std::string utf8_path(const std::filesystem::path &path)
{
    const auto bytes = path.u8string();
    return std::string(bytes.begin(), bytes.end());
}

bool load_playlist(const std::filesystem::path &path, std::vector<Entry> &out, std::string &error,
                   bool timed_only, bool smooth_look)
{
    std::ifstream input(path);
    if (!input)
    {
        error = "cannot open playlist";
        return false;
    }
    std::vector<Entry> entries;
    std::string line;
    unsigned n = 0;
    while (std::getline(input, line))
    {
        ++n;
        View row = clean_line(line, n);
        if (row.empty() || row.front() == '#')
            continue;
        Entry e;
        e.line = n;
        e.map = field(row);
        const auto sep = row.find('|');
        auto file = trim(row.substr(0, sep));
        if (e.map.empty() || e.map.size() > 127 ||
            e.map.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") !=
                std::string::npos ||
            file.empty() || file.find('\0') != View::npos)
        {
            error = "playlist line " + std::to_string(n) + ": expected map|replay-path[|key=value ...]";
            return false;
        }
        e.file = path.parent_path() / std::filesystem::u8path(file.begin(), file.end());
        e.options.timed = timed_only;
        e.options.smooth = smooth_look ? 100 : 0;
        std::string reason;
        if (!prepare_clip(e, sep == View::npos ? View{} : row.substr(sep), reason))
        {
            error = "playlist line " + std::to_string(n) + " (" + utf8_path(e.file) + "): " + reason;
            return false;
        }
        entries.push_back(std::move(e));
    }
    if (input.bad() || entries.empty())
    {
        error = "empty or unreadable playlist";
        return false;
    }
    out = std::move(entries);
    return true;
}

static double interpolate(const std::vector<ClipOptions::Point> &keys, double x, double fallback)
{
    if (keys.empty()) return fallback;
    auto next = std::upper_bound(keys.begin(), keys.end(), x, [](double t, auto &p) { return t < p.tick; });
    if (next == keys.begin()) return next->value;
    const auto &prev = *(next - 1);
    if (next == keys.end()) return prev.value;
    return prev.value + (next->value - prev.value) * (x - prev.tick) / (next->tick - prev.tick);
}

int fov_at(const ClipOptions &o, double tick)
{
    return int(std::round(interpolate(o.fov_keys, tick, o.fov)));
}

// Camera offsets are opt-in and never edit the physical path, inputs or velocity.
Pose camera_pose(const ClipOptions &o, Pose pose, double tick)
{
    if (!o.cinematic) return pose;
    pose.eye[0] += float(interpolate(o.camera_x, tick, 0));
    pose.eye[1] += float(interpolate(o.camera_y, tick, 0));
    pose.eye[2] += float(interpolate(o.camera_z, tick, 0));
    pose.pitch = std::clamp(pose.pitch + float(interpolate(o.camera_pitch, tick, 0)), -89.f, 89.f);
    pose.yaw = std::remainder(pose.yaw + float(interpolate(o.camera_yaw, tick, 0)), 360.f);
    return pose;
}

Pose sample_entry(const Entry &entry, double tick)
{
    return camera_pose(entry.options, sample(entry.replay, tick), entry.first_tick + tick);
}

// Speeds interpolate linearly in source ticks. Integrate 10/speed to map
// ticks to movie milliseconds, and invert the same curve for every consumer.
static double travel(const Entry::Segment &s, double dx)
{
    return 10 * (std::abs(s.slope) < 1e-12 ? dx / s.rate : std::log1p(s.slope * dx / s.rate) / s.slope);
}
bool build_clock(Entry &e, int count, std::string &error)
{
    const auto &o = e.options;
    for (auto keys : {&o.fov_keys, &o.speed_keys, &o.freezes, &o.camera_x, &o.camera_y, &o.camera_z, &o.camera_pitch,
                      &o.camera_yaw})
        if (!keys->empty() && size_t(keys->back().tick) >= e.replay.ticks.size())
        {
            error = "Keyframe outside the recording";
            return false;
        }
    e.clock.clear();
    e.motion_ms = 0;
    if (o.speed_keys.empty() && o.freezes.empty()) return true;
    std::set<int> edges{0, count};
    for (auto keys : {&o.speed_keys, &o.freezes})
        for (auto p : *keys)
            if (p.tick >= e.first_tick && p.tick - e.first_tick < count) edges.insert(p.tick - e.first_tick);
    for (int x : edges)
    {
        int t = e.first_tick + x;
        double rate = interpolate(o.speed_keys, t, o.speed_milli / 1000.);
        if (!e.clock.empty())
        {
            auto &prev = e.clock.back();
            prev.slope = (rate - prev.rate) / (x - prev.x);
            e.motion_ms = prev.time + prev.hold + travel(prev, x - prev.x);
        }
        auto it = std::lower_bound(o.freezes.begin(), o.freezes.end(), t, [](auto &p, int v) { return p.tick < v; });
        double hold = x < count && it != o.freezes.end() && it->tick == t ? it->value : 0;
        e.clock.push_back({double(x), e.motion_ms, rate, 0, hold});
    }
    return true;
}
double tick_at_ms(const Entry &e, double ms)
{
    const double t = std::max(0., ms - e.options.hold_in_ms);
    double tick = t * e.options.speed_milli / 10000.;
    if (!e.clock.empty())
    {
        auto it = std::upper_bound(e.clock.begin(), e.clock.end(), t, [](double v, auto &s) { return v < s.time; });
        const auto &s = *(it - 1);
        const double dt = std::max(0., t - s.time - s.hold) / 10;
        tick = s.x + s.rate * (std::abs(s.slope) < 1e-12 ? dt : std::expm1(s.slope * dt) / s.slope);
    }
    // Subtracting a long hold can leave very few significant digits near the
    // first moving tick. Bound roundoff by the original timestamp, not the
    // small difference. Even at 4x, a millisecond spans only 0.4 source ticks.
    const double nearest = std::round(tick);
    const double tolerance = 8 * std::numeric_limits<double>::epsilon() * std::max(1., ms);
    return std::abs(tick - nearest) <= tolerance ? nearest : tick;
}
double ms_at_tick(const Entry &e, double tick)
{
    if (e.clock.empty()) return e.options.hold_in_ms + tick * 10000. / e.options.speed_milli;
    auto it =
        std::upper_bound(e.clock.begin(), e.clock.end(), std::max(0., tick), [](double v, auto &s) { return v < s.x; });
    const auto &s = *(it - 1);
    return e.options.hold_in_ms + s.time + (tick > s.x ? s.hold + travel(s, tick - s.x) : 0);
}
std::int64_t FrameClock::add(int count, int speed_milli, int holds, double variable_ms, int fps)
{
    const double duration =
        (variable_ms ? variable_ms * fps / 1000. : double(count) * (1000 * fps / tick_rate) / speed_milli) +
        double(holds) * fps / 1000.;
    const double increment = duration - compensation;
    const double next = total + increment;
    compensation = (next - total) - increment;
    total = next;
    const double nearest = std::round(total);
    return std::int64_t(
        std::abs(total - nearest) <= 2 * std::numeric_limits<double>::epsilon() * total ? nearest : std::ceil(total));
}

bool schedule(std::vector<Entry> &entries, int fps, std::string &error)
{
    if (fps < 1 || fps > 1000 || entries.empty())
    {
        error = "expected a nonempty playlist at 1..1000 fps";
        return false;
    }
    // Accumulate unrounded frame durations with compensated summation. Only
    // quantize the cumulative boundaries, including for mixed fractional rates.
    FrameClock clock;
    std::int64_t boundary = 0;
    for (auto &e : entries)
    {
        const auto &o = e.options;
        e.first_frame = boundary;
        boundary = clock.add(int(e.replay.ticks.size()), o.speed_milli, o.hold_in_ms + o.hold_out_ms, e.motion_ms, fps);
        if (boundary == e.first_frame)
        {
            error = "clip at line " + std::to_string(e.line) +
                    " is shorter than one available output frame; raise video_fps or reduce speed";
            return false;
        }
        e.past_last_frame = boundary;
    }
    return true;
}

double source_tick(const Entry &e, std::int64_t local_sample, int samples_per_second)
{
    const auto &o = e.options;
    // Delay in movie time, then map to 100 Hz source time. A single division
    // keeps buttons on the correct side of exact integer tick boundaries.
    const double elapsed = double(local_sample) * 1000 - double(o.hold_in_ms) * samples_per_second;
    const double tick = e.clock.empty() ? elapsed * o.speed_milli / (10000.0 * samples_per_second)
                                        : tick_at_ms(e, local_sample * 1000. / samples_per_second);
    return std::clamp(tick, 0.0, double(e.replay.ticks.size() - 1));
}

ExposureSample exposure_sample(const Entry &e, std::int64_t index, int rate, bool last)
{
    const double tick = last && index ? double(e.replay.ticks.size() - 1) : source_tick(e, index, rate);
    if (e.options.freezes.empty() || e.clock.empty()) return {tick, false};
    const double ms = index * 1000. / rate - e.options.hold_in_ms;
    if (ms < 0) return {tick, false};
    const auto it = std::upper_bound(e.clock.begin(), e.clock.end(), ms,
                                     [](double v, const auto &segment) { return v < segment.time; });
    const auto &s = *(it - 1);
    return {tick, tick == s.x && ms < s.time + s.hold};
}

Pose sample(const Replay &r, double tick)
{
    const auto &v = r.ticks;
    tick = std::clamp(tick, 0.0, double(v.size() - 1));
    size_t i = static_cast<size_t>(tick), j = std::min(i + 1, v.size() - 1);
    const Tick &b = v[i];
    const Tick &c = v[j];
    const Tick &prev = v[i ? i - 1 : i];
    const Tick &next = v[std::min(j + 1, v.size() - 1)];
    const Tick &a = teleport(prev, b) ? b : prev;
    const Tick &d = teleport(c, next) ? c : next;
    double t = teleport(b, c) || i == j ? 0 : tick - i;
    Pose p;
    for (int k = 0; k < 3; ++k)
        p.eye[k] = float(spline(a.position[k], b.position[k], c.position[k], d.position[k], t));
    p.eye[2] += float(spline(a.eye_offset, b.eye_offset, c.eye_offset, d.eye_offset, t));
    p.pitch = float(angle(a.pitch, b.pitch, c.pitch, d.pitch, t));
    p.yaw = float(angle(a.yaw, b.yaw, c.yaw, d.yaw, t));
    p.velocity = b.velocity;
    p.buttons = b.buttons;
    return p;
}
std::int64_t end_frame(std::int64_t ticks, int fps)
{
    return (ticks / 100) * fps + ((ticks % 100) * fps + 99) / 100;
}
} // namespace tricksurf
