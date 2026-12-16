#pragma once

// Local CS:S engine tool and SVR live in the same process. The tool is optional for
// ordinary demos. Calls are made on the game thread, including the view callback.
struct TrickSurfCamera
{
    bool (*valid_map)(const char *);
    const char *(*current_map)();
    bool (*in_game)();
};
using TrickSurfView = bool (*)(float *eye, float *angles);
using TrickSurfConnect = const TrickSurfCamera *(*)(TrickSurfView view);
// Optional on pre-FOV installations. Zero restores the engine's current view.
using TrickSurfSetFov = void (*)(int degrees);
