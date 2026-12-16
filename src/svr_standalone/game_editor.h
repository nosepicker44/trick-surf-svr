// Private desktop protocol. The editor creates a fresh, sized file for each
// session. One writer per cache line. See tricksurf/engine.py for the peer.
struct EditorControl
{
    UINT32 magic, live;
    volatile LONG stop, heartbeat, request;
    LONG fov;
    HudLayout layout;
    volatile LONG state, frame, total, entry, entries, image, shown, width, height;
    LONG padding[23];
};
static_assert(offsetof(EditorControl, state) == 64 && sizeof(EditorControl) == 192);

struct EditorRequest
{
    SvrPreviewStyle hud;
    wchar_t credit[1024];
    tricksurf::Pose poses[32];
};
static_assert(sizeof(EditorRequest) == 3296 && sizeof(tricksurf::Pose) == 36);
constexpr unsigned editor_capacity = 2560 * 1440 * 4;

struct EditorSession
{
    EditorControl *data{};
    DWORD last_pulse{};
    ULONGLONG last_contact{};
    LONG requested{};
    ULONGLONG settle_until{}, next_sample{};
    EditorRequest current{};
    tricksurf::Pose held_pose{};
    int held_fov = -1;
    HudLayout layout;
    int sub = -1, fov = 0;
    bool live{}, ready{};

    void release()
    {
        if (ready) svr_preview_close();
        ready = false;
        if (data) UnmapViewOfFile(data);
        data = nullptr;
    }

    bool open(const std::wstring &path)
    {
        if (path.empty()) return true;
        HANDLE file = CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE,
                                  FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, 0, nullptr);
        if (file == INVALID_HANDLE_VALUE) return false;
        const DWORD size = GetFileSize(file, nullptr);
        const DWORD preview_size = sizeof(EditorControl) + sizeof(EditorRequest) + editor_capacity;
        HANDLE mapping = (size == sizeof(EditorControl) || size == preview_size)
                             ? CreateFileMappingW(file, nullptr, PAGE_READWRITE, 0, 0, nullptr) : nullptr;
        CloseHandle(file);
        if (!mapping) return false;
        data = static_cast<EditorControl *>(MapViewOfFile(mapping, FILE_MAP_ALL_ACCESS, 0, 0, size));
        CloseHandle(mapping);
        if (!data) return false;
        live = data->live == 1;
        if (data->magic != 0x32525653 || live != (size == preview_size))
        {
            release();
            return false;
        }
        last_contact = GetTickCount64();
        return true;
    }

    bool stopped()
    {
        if (!data) return false;
        if (DWORD(data->heartbeat) != last_pulse)
        {
            last_contact = GetTickCount64();
            last_pulse = data->heartbeat;
        }
        return data->stop || GetTickCount64() - last_contact > 60000;
    }

    bool read_request()
    {
        LONG seq = data->request;
        if (!seq || (seq & 1) || seq == requested) return false;
        MemoryBarrier();
        EditorRequest candidate;
        memcpy(&candidate, data + 1, sizeof(candidate));
        int angle = data->fov;
        HudLayout next = data->layout;
        MemoryBarrier();
        if (seq != data->request) return false;
        auto& h = candidate.hud;
        auto& style = h.style;
        candidate.credit[1023] = 0;
        if (h.samples < 1 || h.samples > 32 || h.frame >= h.frames || h.fps < 1 || h.fps > 1000 ||
            h.velocity < 0 || h.velocity > 2 || h.key_scale < 50 || h.key_scale > 500 ||
            !(h.exposure >= 0 && h.exposure <= 1) || h.title_chars > wcslen(candidate.credit) ||
            style.theme < HUD_CLASSIC || style.theme > HUD_EMBER || style.accent < -1 || style.accent > 0xffffff ||
            style.fade_in_ms < 0 || style.fade_in_ms > 2000 || style.fade_out_ms < 0 || style.fade_out_ms > 2000)
            throw std::runtime_error("Invalid live frame settings");
        for (float k : h.emphasis)
            if (!(k >= 0 && k <= 1)) throw std::runtime_error("Invalid live key history");
        for (int i = 0; i < h.samples; ++i)
        {
            auto& pose = candidate.poses[i];
            for (float v : pose.eye)
                if (!std::isfinite(v) || std::abs(v) > 1000000) throw std::runtime_error("Invalid camera origin");
            for (float v : pose.velocity)
                if (!std::isfinite(v)) throw std::runtime_error("Invalid camera velocity");
            if (!std::isfinite(pose.pitch) || !std::isfinite(pose.yaw)) throw std::runtime_error("Invalid camera angle");
        }
        fov = angle >= 30 && angle <= 140 ? angle : 0;
        if (!next.valid()) throw std::runtime_error("Invalid HUD layout");
        layout = next;
        current = candidate;
        requested = seq;
        settle_until = GetTickCount64() + 1200;
        return true;
    }

    // Finish a complete shutter exposure before taking the newest request.
    // Combining subframes from different seeks would leave trails across cuts.
    bool advance()
    {
        if (sub >= 0)
        {
            if (!job.view_applied) return true;
            if (!ready)
            {
                ready = svr_preview_start(game_state.video_desc->get_game_texture());
                if (!ready) return false;
            }
            if (sub == first_sample() &&
                (!svr_playlist_set_layout(&layout) || !svr_preview_prepare(&current.hud, current.credit)))
                return false;
            const bool frozen = (layout.frozen_samples & (1U << sub)) != 0;
            const bool reuse_scene = frozen && fov == held_fov && !memcmp(&job.pose, &held_pose, sizeof(held_pose));
            if (!svr_playlist_frame_v3(game_state.video_desc->get_game_texture(), job.pose.velocity.data(),
                                       game_decode_buttons(job.pose.buttons), sub, true, reuse_scene))
                return false;
            held_pose = job.pose;
            held_fov = frozen ? fov : -1;
            if (++sub < current.hud.samples)
            {
                job.pose = current.poses[sub];
                job.view_applied = false;
                return true;
            }
            auto dest = reinterpret_cast<unsigned char*>(data + 1) + sizeof(EditorRequest);
            unsigned w = 0, h = 0;
            InterlockedIncrement(&data->image);
            if (!svr_preview_pixels(dest, editor_capacity, &w, &h)) return false;
            data->width = w;
            data->height = h;
            data->shown = requested;
            InterlockedIncrement(&data->image);
            sub = -1;
            next_sample = GetTickCount64() + 80;
        }
        // Revisit a stationary camera briefly while CS:S streams visible props.
        const auto now = GetTickCount64();
        if (read_request() || (requested && now <= settle_until && now >= next_sample))
        {
            if (job.set_fov) job.set_fov(fov);
            sub = first_sample();
            job.pose = current.poses[sub];
            job.view_applied = false;
        }
        else Sleep(now > settle_until ? 8 : 2);
        return true;
    }

    int first_sample() const
    {
        // Skip only samples the SVR shader would discard before the shutter opens.
        int i = 0;
        while (i + 1 < current.hud.samples &&
               float(i + 1) / current.hud.samples <= 1.0f - current.hud.exposure) ++i;
        return i;
    }
} editor;
