"""Built-in TrickSurf HUD themes shared by the editor and live camera."""

# Display order is independent of the HudTheme enum in src/tricksurf/clip.h.
# The accents match ProcState::hud_accent in src/svr_game/proc_video.cpp.
_BUILTINS = (
    ('glacier', 1, '#91e4ff'),
    ('mono', 2, '#ffffff'),
    ('ember', 3, '#ffc078'),
    ('classic', 0, '#d6f5e8'),
)
DEFAULT_THEME = 'glacier'
THEMES = {name: color for name, _, color in _BUILTINS}
NATIVE_THEME_IDS = {name: code for name, code, _ in _BUILTINS}


def accent_color(theme, accent=-1):
    """An explicit RGB accent, including black, overrides the selected theme."""
    return THEMES[theme] if accent < 0 else f'#{accent:06x}'
