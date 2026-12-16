// Build with C++17 and zlib. Pass a temp directory and optionally the documented public replay.
#include "../src/tricksurf/replay.h"
#include <cassert>
#include <cmath>
#include <fstream>
#include <iostream>
#include <zlib.h>

namespace fs = std::filesystem;
using namespace tricksurf;

int main(int argc, char **argv)
{
    assert(argc >= 2);
    fs::path dir = argv[1];
    fs::create_directories(dir);
    std::string data = "1|3|0.02|500\r\n0|0|0|0|179|0|1|2|3|4\r\n3|4|0|0|-179|263070\r\n"
                       "6|8|0|0|-177|0\r\n1000|0|0|0|10|0";
    const fs::path plain = dir / "local file.replay", compressed = dir / "packed.replay";
    std::ofstream(plain, std::ios::binary) << data;
    gzFile gz = gzopen(compressed.string().c_str(), "wb");
    assert(gz && gzwrite(gz, data.data(), unsigned(data.size())) == int(data.size()) && gzclose(gz) == Z_OK);
    std::ofstream(dir / "playlist.txt")
        << "# test\nmap_b|local file.replay\nmap_a|packed.replay\nmap_b|local file.replay";
    std::vector<Entry> entries;
    std::string error;
    assert(load_playlist(dir / "playlist.txt", entries, error));
    assert(entries.size() == 3 && entries[0].map == "map_b" && entries[1].map == "map_a" &&
           entries[2].file == plain);
    for (const auto &e : entries)
    {
        const auto &r = e.replay;
        assert(r.ticks.size() == 4 && r.start == 1 && r.end == 3 && r.ticks[0].velocity == r.ticks[1].velocity);
        auto first = sample(r, 0), between = sample(r, .5), down = sample(r, 1), prewarp = sample(r, 2.75);
        assert(first.eye[2] == 64 && down.eye[2] == 64 && down.buttons == 263070);
        assert(std::hypot(down.velocity[0], down.velocity[1]) == 500);
        assert(between.buttons == 0 && std::abs(between.yaw - 180) < 1 && between.eye[2] == 64);
        assert(prewarp.eye == sample(r, 2).eye && sample(r, 3).eye[0] == 1000);
        assert(sample(r, 3).velocity == down.velocity);
    }
    // On a ramp the key can go up long before the standing hull fits. Older
    // recordings expose the two actual hull changes through their foot positions.
    for (bool extended : {false, true})
    {
        auto path = dir / "crouch.replay";
        std::ofstream file(path);
        file << "25|75|0.5|100\n";
        for (int i = 0; i < 90; ++i)
        {
            bool hull = i >= 12 && i < 59;
            bool key = (i >= 11 && i < 23) || (i >= 26 && i < 29);
            file << i << "|0|" << (-0.5 * i + (hull ? 8.5 : 0)) << "|0|0|" << (key ? 4 : 0);
            if (extended) file << "|0|0|" << int(hull) << "|0";
            file << "\n";
        }
        file.close();
        Replay crouch;
        assert(load_replay(path, crouch, error));
        for (int i = 1; i < 90; ++i)
        {
            assert(crouch.ticks[i].crouched == (i >= 12 && i < 59));
            assert(std::abs(sample(crouch, i).eye[2] - sample(crouch, i-1).eye[2] + 0.5) < 1.3);
        }
        assert(!sample(crouch, 25).buttons && crouch.ticks[25].eye_offset == 46);
        std::ofstream(dir / "timed.txt") << "map_a|crouch.replay\n";
        std::vector<Entry> cut;
        assert(load_playlist(dir / "timed.txt", cut, error, true));
        assert(cut[0].replay.ticks.size() == 51 && sample(cut[0].replay, 0).eye == sample(crouch, 25).eye);
    }
    std::ofstream(dir / "look.replay") << "0|4|0.04|0\n0|0|0|0|179|0\n0|0|0|0|179|0\n"
                                       "0|0|0|0|-173|0\n0|0|0|0|179|0\n0|0|0|0|179|0\n"
                                       "1000|0|0|0|45|0\n";
    std::ofstream(dir / "look.txt") << "map_a|look.replay\n";
    std::vector<Entry> look;
    assert(load_playlist(dir / "look.txt", look, error, false, true));
    const auto &angles = look[0].replay.ticks;
    assert(angles[1].yaw == 181 && angles[2].yaw == -177 && angles[3].yaw == 181);
    assert(angles[4].yaw == 179 && angles[5].yaw == 45);
    // Sidecar settings apply to every occurrence. A playlist override lasts one cut.
    std::ofstream(dir / "look.replay.ini", std::ios::binary)
        << "\xef\xbb\xbf# replay defaults\r\nrange=full\r\nspeed=0.5\r\nsmooth=50\r\n"
           "hud_theme=ember\naccent=#AaBb03\nplayer=Zoë\nfov=85\n";
    std::ofstream(dir / "edits.txt")
        << "map_a|look.replay|start=1|end=3|hold_in_ms=10|hold_out_ms=30|title=First = test|input_enabled=0\n"
           "map_a|look.replay|range=timed|speed=1.25|smooth=0|hud_theme=classic|accent=auto|fov=auto|fade_in_ms=20|fade_out_ms=0\n"
           "map_a|look.replay\nmap_a|packed.replay|range=full|speed=2|title_enabled=0|velo_enabled=0\n";
    std::vector<Entry> edits;
    assert(load_playlist(dir / "edits.txt", edits, error, true, true) && edits.size() == 4);
    const auto &first = edits[0];
    assert(first.first_tick == 1 && first.replay.ticks.size() == 3 && first.replay.ticks[1].yaw == -175);
    assert(first.options.speed_milli == 500 && first.options.fov == 85 && first.options.style.theme == HUD_EMBER);
    assert(first.options.style.accent == 0xaabb03 && first.options.style.input_enabled == 0);
    assert(first.options.title == "First = test" && first.options.player == "Zoë");
    assert(source_tick(first, 9, 1000) == 0 && source_tick(first, 20, 1000) == .5);
    assert(source_tick(first, 30, 1000) == 1 && source_tick(first, 99, 1000) == 2);
    const auto &second = edits[1];
    assert(second.replay.ticks.size() == 5 && second.replay.ticks[2].yaw == -173);
    assert(second.options.speed_milli == 1250 && second.options.fov == 0 && second.options.style.theme == HUD_CLASSIC);
    assert(second.options.style.accent == -1 && second.options.style.input_enabled == -1);
    assert(second.options.style.fade_in_ms == 20 && second.options.style.fade_out_ms == 0);
    assert(edits[2].replay.ticks.size() == 6 && edits[2].options.style.theme == HUD_EMBER);
    assert(edits[2].options.title.empty() && edits[2].options.speed_milli == 500);
    assert(edits[3].options.style.theme == -1 && edits[3].options.style.velo_enabled == 0);
    assert(edits[3].options.style.title_enabled == 0 && edits[3].options.player.empty());
    assert(sample(edits[3].replay, source_tick(edits[3], 5, 1000)).buttons == 263070);
    assert(schedule(edits, 120, error));
    assert(first.first_frame == 0 && first.past_last_frame == 12);
    assert(second.first_frame == 12 && second.past_last_frame == 17);
    assert(edits[2].first_frame == 17 && edits[2].past_last_frame == 32);
    assert(edits[3].first_frame == 32 && edits[3].past_last_frame == 34);
    assert(!schedule(edits, 1, error) && error.find("line 2") != error.npos);
    std::vector<Entry> long_list(3000, edits[3]);
    for (auto &e : long_list) e.options.speed_milli = 1500;
    assert(schedule(long_list, 100, error) && long_list.back().past_last_frame == 8000);
    assert(schedule(entries, 120, error) && entries.back().past_last_frame == end_frame(12, 120));
    // Timing points live on the full source clock, including after a trim.
    std::ofstream(dir / "curves.txt")
        << "map_a|packed.replay|start=1|end=3|fov_keys=0:60,2:90|speed_keys=1:0.5,3:1.5|freeze=2:200"
           "|camera=cinematic|camera_z=1:0,3:20|camera_yaw=1:0,2:10|camera_pitch=2:-3"
           "|hud_layout=-101,-101,-70,30,60,48,16764020,1516984,16721445,155,125,135,78,145,1\n"
           "map_a|packed.replay|range=full|camera_z=2:40|camera=recorded\n";
    std::vector<Entry> curves;
    assert(load_playlist(dir / "curves.txt", curves, error, true, true));
    const auto& c = curves[0];
    assert(c.first_tick == 1 && c.options.layout.opacity == 78 && c.options.layout.font == 1);
    assert(fov_at(c.options, 1) == 75 && fov_at(c.options, 3) == 90);
    assert(std::abs(c.motion_ms - (200 + 20 * std::log(3.) + 10 / 1.5)) < 1e-8);
    assert(std::abs(ms_at_tick(c, 1) - 20 * std::log(2.)) < 1e-8);
    assert(exposure_sample(c, 14, 1000, false).frozen && !exposure_sample(c, 214, 1000, false).frozen);
    assert(exposure_sample(c, 80, 1000, false).tick == 1 && exposure_sample(c, 240, 1000, true).tick == 2);
    for (double t : {0., .3, 1., 1.1, 2.})
        assert(std::abs(tick_at_ms(c, ms_at_tick(c, t)) - t) < 1e-10);
    const auto original = sample(c.replay, 1);
    const auto shifted = sample_entry(c, 1);
    assert(shifted.eye[2] == original.eye[2] + 10 && shifted.pitch == original.pitch - 3);
    assert(shifted.velocity == original.velocity && shifted.buttons == original.buttons);
    assert(sample_entry(curves[1], 2).eye == sample(curves[1].replay, 2).eye);
    assert(schedule(curves, 120, error) && curves[0].past_last_frame == 28 && curves[1].past_last_frame == 33);

    Entry held;
    held.options.hold_in_ms = 200;
    held.options.speed_milli = 3456;
    held.replay.ticks.resize(4);
    for (int mode = 0; mode < 3; ++mode)
    {
        if (mode == 1) held.options.speed_keys = {{0, 3.456}};
        if (mode == 2)
        {
            held.options.hold_in_ms = 60000;
            held.options.speed_keys = {{0, 4.}, {3, .1}};
            held.options.freezes = {{1, 60000.}};
        }
        assert(build_clock(held, 4, error));
        for (int tick = 1; tick <= 3; ++tick)
        {
            const double boundary = ms_at_tick(held, tick);
            assert(tick_at_ms(held, boundary) == tick);
            assert(tick_at_ms(held, boundary - .00001) < tick);
            assert(tick_at_ms(held, boundary + .00001) >= tick);
        }
    }

    std::ofstream(dir / "too-short.txt")
        << "map_a|packed.replay|start=1|end=1|speed=4\nmap_a|packed.replay|start=1|end=1|speed=4\n";
    std::vector<Entry> short_clips;
    assert(load_playlist(dir / "too-short.txt", short_clips, error) && !schedule(short_clips, 120, error));
    assert(short_clips[0].past_last_frame == 1 && error.find("line 2") != error.npos);
    for (auto bad : {"",
                     "start=2|end=1",
                     "start=-1",
                     "end=4",
                     "speed=0",
                     "speed=nan",
                     "speed=4.001",
                     "speed=0.1234",
                     "speed=2|speed=1",
                     "range=bad",
                     "smooth=101",
                     "instant=1",
                     "title=",
                     "fov=29",
                     "input_enabled=2",
                     "accent=#XYZXYZ",
                     "hud_theme=weird",
                     "hold_out_ms=60001",
                     "fov_keys=1:29",
                     "speed_keys=1:1,1:2",
                     "freeze=2:0",
                     "freeze=4:30",
                     "freeze=1:1.5",
                     "camera_x=3:4097",
                     "camera=active",
                     "camera_pitch=1:181",
                     "camera_z=3:0,2:0",
                     "hud_layout=1,2",
                     "hud_layout=0,0,0,0,0,0,0,0,0,100,100,100,101,100,0",
                     "hold_in_ms=-1",
                     "fade_in_ms=2001",
                     "fade_out_ms=-1",
                     "range=full|"})
    {
        std::ofstream(dir / "edits.txt") << "# invalid\nmap_a|packed.replay|" << bad << "\n";
        assert(!load_playlist(dir / "edits.txt", edits, error));
        assert(error.find("line 2") != error.npos && edits.size() == 4);
    }
    std::ofstream(dir / "look.replay.ini") << "# invalid\nspeed=1\nspeed=2";
    assert(!load_playlist(dir / "look.txt", edits, error));
    assert(error.find("look.replay.ini line 3") != error.npos && error.find("duplicate") != error.npos);
    fs::remove(dir / "look.replay.ini");
    // A failed import cannot replace a previously valid queue or silently lose the last row.
    std::ofstream(dir / "bad.replay") << "0|1|1|1\n0|0|0|0|0|0\n0|oops|0|0|0|0";
    std::ofstream(dir / "bad.txt") << "\nmap_a|bad.replay\n";
    assert(!load_playlist(dir / "bad.txt", entries, error) && entries.size() == 3);
    assert(error.find("line 2") != error.npos && error.find("row 3") != error.npos);
    std::ofstream(dir / "bad.txt") << "map;quit|local file.replay\n";
    assert(!load_playlist(dir / "bad.txt", entries, error));
    fs::resize_file(compressed, fs::file_size(compressed) - 3);
    Replay r;
    std::ofstream(dir / "decimal.replay") << "300.0|3760.00|34.59965|1611.0135\n0|0|0|0|0|648\n";
    assert(load_replay(dir / "decimal.replay", r, error) && r.start == 300 && r.end == 3760);
    assert(!load_replay(compressed, r, error));
    std::ofstream(dir / "one.replay") << "0|0|0|0\n0|0|0|0|0|0\n";
    assert(load_replay(dir / "one.replay", r, error) && sample(r, 99).velocity == Vec3{});
    assert(end_frame(1449, 60) == 870 && end_frame(2898, 60) == 1739);
    if (argc > 2)
    {
        assert(load_replay(argv[2], r, error));
        assert(r.start == 70 && r.end == 1148 && r.ticks.size() == 1449);
        assert(std::abs(r.time - 10.7769844532) < 1e-8);
        // Output the complete telemetry for independent comparison with the TypeScript client.
        std::ofstream trace(dir / "telemetry.txt");
        trace.precision(10);
        for (const auto &t : r.ticks)
            trace << t.buttons << " " << std::hypot(t.velocity[0], t.velocity[1]) << " "
                  << std::hypot(t.velocity[0], t.velocity[1], t.velocity[2]) << "\n";
    }
    std::cout << "Passed replay, playlist, and timeline checks\n";
}
