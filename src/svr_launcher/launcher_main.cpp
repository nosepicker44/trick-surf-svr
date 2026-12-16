#include "launcher_priv.h"
#include <shellapi.h>
#include "../tricksurf/clip.h"

static void playlist_help(FILE* stream)
{
    fputs("SVR TrickSurf | Counter-Strike: Source x64, Steam App 240\n"
          "svr_launcher64.exe cstrike_steam.ini --playlist list.txt --output new-file.mp4 [--theme NAME]\n"
          "Use .mov for DNxHR or .mp4 for H.264. The video encoder comes from the selected profile.\n"
          "Themes: glacier, mono, ember, classic. Set the default in data/profiles/tricksurf.ini.\n"
          "Open Edit-Replays.exe to preview runs, set cut points and render movies.\n"
          "Example: tsurf_appreciation_b09|replays/appreciation/run.replay|start=300|end=339|speed=0.5|hud_theme=ember\n"
          "Save reusable settings in run.replay.ini. See docs/RENDERING.md.\n", stream);
}

LauncherState launcher_state;

int main(int argc, char** argv)
{
#ifdef SVR_DEBUG
    _set_error_mode(_OUT_TO_MSGBOX); // Must be called so we can actually use assert because Microsoft messed it up in console builds.
#endif

    // Enable this to generate the machine code for remote_func (see comments at that function).
#if 0
    void ipc_generate_bytes();
    ipc_generate_bytes();
    return 0;
#endif

    if (argc == 2 && (!strcmp(argv[1], "--help") || !strcmp(argv[1], "-h")))
    {
        playlist_help(stdout);
        return 0;
    }

    // For standalone mode, the launcher creates the log file that the game then appends to.
    svr_init_log("data\\svr_log.txt", false);

    if (argc > 2)
    {
        int count = 0;
        wchar_t** args = CommandLineToArgvW(GetCommandLineW(), &count);
        if (!args) return 1;
        const bool with_theme = count == 8 && argc == 8 && !wcscmp(args[6], L"--theme") &&
                                tricksurf_theme_index(argv[7]) >= 0;
        bool valid = (count == 6 || with_theme) && !_wcsicmp(args[1], L"cstrike_steam.ini") &&
            !wcscmp(args[2], L"--playlist") && !wcscmp(args[4], L"--output") &&
            (!_wcsicmp(PathFindExtensionW(args[5]), L".mp4") || !_wcsicmp(PathFindExtensionW(args[5]), L".mov"));
        wchar_t playlist[MAX_PATH], output[MAX_PATH], event_name[96];
        if (valid)
        {
            DWORD a = GetFullPathNameW(args[3], MAX_PATH, playlist, NULL);
            DWORD b = GetFullPathNameW(args[5], MAX_PATH, output, NULL);
            valid = a && a < MAX_PATH && b && b < MAX_PATH &&
                GetFileAttributesW(playlist) != INVALID_FILE_ATTRIBUTES &&
                GetFileAttributesW(output) == INVALID_FILE_ATTRIBUTES;
        }
        LocalFree(args);
        if (!valid)
        {
            playlist_help(stderr);
            return 1;
        }
        if (!SetEnvironmentVariableA("SVR_TRICKSURF_THEME", with_theme ? argv[7] : ""))
            return 1;
        swprintf_s(event_name, L"Local\\SVR-TrickSurf-%lu", GetCurrentProcessId());
        launcher_state.playlist_done = CreateEventW(NULL, TRUE, FALSE, event_name);
        if (!launcher_state.playlist_done || !SetEnvironmentVariableW(L"SVR_TRICKSURF_EVENT", event_name) ||
            !SetEnvironmentVariableW(L"SVR_TRICKSURF_PLAYLIST", playlist) ||
            !SetEnvironmentVariableW(L"SVR_TRICKSURF_OUTPUT", output)) return 1;
        launcher_state.init();
        return launcher_state.autostart_game("cstrike_steam.ini");
    }

    launcher_state.init();

    // Autostarting a game works by giving the game ini.
    if (argc == 2)
    {
        const char* id = argv[1];
        return launcher_state.autostart_game(id);
    }

    return launcher_state.show_start_menu();
}
