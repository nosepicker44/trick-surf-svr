// Windowed bootstrap for the private, relocatable Python distribution.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <string>

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR command_line, int)
{
    wchar_t path[32768]{};
    DWORD length = GetModuleFileNameW(nullptr, path, 32768);
    if (!length || length >= 32768) return 1;
    std::wstring root(path, length);
    root.resize(root.find_last_of(L"\\/"));
    std::wstring executable = root + L"\\editor-runtime\\pythonw.exe";
    std::wstring args = L"\"" + executable + L"\" -X utf8 -B \"" + root + L"\\replay_editor.py\"";
    // Keep Windows quoting intact when a project is dropped on the launcher.
    if (command_line && *command_line)
    {
        args += L" ";
        args += command_line;
    }
    STARTUPINFOW start{sizeof(start)};
    PROCESS_INFORMATION process{};
    if (!CreateProcessW(executable.c_str(), args.data(), nullptr, nullptr, FALSE, 0, nullptr, nullptr, &start,
                        &process))
    {
        MessageBoxW(nullptr, L"Extract the full Windows ZIP, including editor-runtime, before opening the editor.",
                    L"SVR TrickSurf", MB_ICONERROR);
        return 1;
    }
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return 0;
}
