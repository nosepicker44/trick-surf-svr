# Playlist and rendering reference

For editor controls and walkthroughs, open the [offline guide](../START-HERE.html#editing). This reference covers the file formats and Windows command line used by the editor and renderer.

## Render a playlist directly

The [map tour](../examples/playlist.txt) plays one timed recording on each of the 15 [bundled maps](MAPS.md) in catalog order. Fourteen runs have the original trick and player credits. The Grid entry, *Grid · Bonus ramp*, is a scripted offline CS:S demonstration with no leaderboard rank.

**Install the maps first.** The native launcher checks for each BSP before capture. An editor render of the tour installs all 15 maps. To install manually, decompress the supplied `maps/*.bsp.bz2` files into `cstrike/custom/svr_tricksurf/maps/` in your CS:S installation, preserving each `.bsp` filename. Only Appreciation and Compact are required for [Five custom cuts](../examples/custom.txt).

With Steam running and CS:S closed, run these commands in PowerShell from the extracted Windows app. Replace the game folder with the one containing `cstrike_win64.exe`. Install the camera once per release, then choose a new output filename for each run.

```powershell
.\Install-TrickSurfCamera.ps1 -GameDirectory 'D:\SteamLibrary\steamapps\common\Counter-Strike Source'
.\svr_launcher64.exe cstrike_steam.ini --playlist ".\examples\playlist.txt" --output ".\tour.mp4"
.\svr_launcher64.exe cstrike_steam.ini --playlist ".\examples\custom.txt" --output ".\cuts.mp4" --theme mono
```

The command for `custom.txt` uses **Mono** as the movie theme. The first four cuts keep their own theme choices, and the fifth inherits Mono. The two opening cuts use *Pink Ambulance* by **prog** on Appreciation. The third changes maps for *Bingo* by **c** on Compact. The last two cuts return to Appreciation.

Use UTF-8 text with one `map|replay-path` entry per line. Append `|key=value` for each override. Resolve relative replay paths from the playlist directory. Leave spaces unquoted inside the file. Map names accept 1–127 ASCII letters, digits, underscores or hyphens. Omit the `.bsp` extension. Blank lines and lines beginning with `#` are ignored. Repeated entries are kept in order.

For a small playlist, save these lines in `examples/my-cuts.txt`. The first row uses the recorded timed interval. The second turns 40 ticks from the same file into a one-second shot. The third switches to Compact and plays at 1.25× speed.

```text
tsurf_appreciation_b09|replays/appreciation/run.replay
tsurf_appreciation_b09|replays/appreciation/run.replay|start=300|end=339|speed=0.5|hold_in_ms=100|hold_out_ms=100|smooth=0|fov=75|hud_theme=ember|fade_in_ms=0|fade_out_ms=0
tsurf_compact_b04|replays/compact/run.replay|speed=1.25|hud_theme=mono|accent=#A6FFBD|fade_in_ms=0
```

The editor also opens version 1 `.svrproject` JSON files, including [the bundled project](../examples/first-edit.svrproject). Projects keep marker names, disabled occurrences, the editing position and output settings. Save incomplete edits in a project. Use **File → Export enabled playlist** to create a `.txt` for the launcher. Apply equivalent profile settings if you need the same output as the project.

## Choose where settings apply

**From the editor**, set the movie theme in **Defaults → TrickSurf HUD** or **SVR settings → Keys & credits**. Click **Save settings**. The editor stages a private TrickSurf profile for each live session and export. With a project open, save the project to carry its movie settings with the cuts. Without a project, Studio remembers overrides in the local preferences. See [review and export](../START-HERE.html#rendering).

New replay entries copy nonstandard speed, FOV, smoothing and range defaults unless a sidecar already supplies those keys. Existing playlists keep their edits. A queued job keeps the settings you chose when you added it.

**For a whole movie at the command line**, edit `data/profiles/tricksurf.ini` in the release or `bin/data/profiles/tricksurf.ini` in the source tree. A launch option such as `--theme mono` temporarily changes the theme. Place it after the output filename.

**For one replay file**, append `.ini` to the full filename. The renderer reads `run.replay.ini` beside `run.replay` each time it opens the file. Use UTF-8, one option per line and no section headers. This example slows the timed run and holds the last camera pose for half a second.

```ini
# run.replay.ini
range=timed
speed=0.75
hold_out_ms=500
hud_theme=ember
accent=#FFB25E
```

**For one appearance**, add options after the path, separated by pipes. Values on a playlist line take priority over the matching file settings. The second entry below restores normal speed, clears the hold and inherits the movie’s theme and accent.

```text
tsurf_appreciation_b09|replays/appreciation/run.replay
tsurf_appreciation_b09|replays/appreciation/run.replay|speed=1|hold_out_ms=0|hud_theme=auto|accent=auto
```

Omit a key to inherit it. Set a key to `auto` to bypass the file setting and restore its underlying default. For example, `speed=auto` selects 1× and `start=auto|end=auto` clears both saved endpoints. The editor reads sidecars automatically. **Import .ini** merges settings into selected cuts. **Export overrides** writes a separate file. **Update file defaults** backs up an existing sidecar and merges only the active cut’s overrides. **Clear overrides** restores inheritance.

Each key can appear once in the sidecar and once on each playlist line. Empty fields, trailing pipes, duplicate keys within one layer, invalid values and impossible cuts produce a line-specific error in `data/svr_log.txt`.

## Per-clip settings reference

| Key | Values | Effect and default |
| --- | --- | --- |
| `range` | `timed`, `full` | Start with the header’s timed run or all rows including approach and landing. Default is timed. |
| `start`, `end` | Whole ticks from 0 | Replace either endpoint. Tick 0 is the first row after the header. Both endpoints are included. A single tick can be held. |
| `speed` | 0.1–4, up to 3 decimal places | Playback multiplier. Default 1. Use 0.5 for half speed, 2 for double speed. |
| `hold_in_ms`, `hold_out_ms` | 0–60000 each | Hold the first or last replay pose, buttons and speed for extra movie time. Default 0. Map animation can continue. |
| `smooth` | 0–100 | Strength of the centered three-tick look filter. 100 is the stock filter. 0 keeps the recorded angles. Interpolation still operates between ticks. |
| `fov` | 30–140 degrees | Set the Source tool view angle. Default leaves the game’s field of view unchanged. Reinstall the current camera for this option. |
| `fade_in_ms`, `fade_out_ms` | 0–2000 each | Override one edge of the clip. Both inherit `playlist_fade_ms` (240). Set both to 0 for hard cuts. |
| `hud_theme` | `glacier`, `mono`, `ember`, `classic`, `auto` | Overrides the theme for this entry. Use `auto` to skip the recording’s theme and use the movie theme. |
| `accent` | `#RRGGBB` or `auto` | Sets the accent and pressed key fill. A fixed key color in `hud_layout` still wins. Use `auto` to clear the clip accent, including any sidecar accent. |
| `title_enabled`, `velo_enabled`, `input_enabled` | 0 or 1 | Hide or show the credit, speed and keys independently. The stock profile shows all three. |
| `title`, `player` | UTF-8 text, up to 512 bytes each | Replace the automatic credit fields independently. SVR adds “by” before the player. Omit pipes and line breaks. |
| `hud_layout` | 15 comma-separated integers | Positions, colors, sizes, opacity, spacing and font. See below. |
| `speed_keys` | Tick and multiplier pairs, 0.1–4 | A linear speed ramp in source time. Overrides constant speed. |
| `fov_keys` | Tick and angle pairs, 30–140 | Vary FOV, rounded to whole degrees. Overrides constant FOV. |
| `freeze` | Tick and duration pairs, 1–60000 whole ms | Add stationary scene time at specific ticks. Fades continue. |
| `camera` | `recorded` or `cinematic` | Use the recorded path by default. Enable cinematic mode to apply offsets. |
| `camera_x`, `camera_y`, `camera_z` | Tick and offset pairs, −4096 to 4096 | World-axis displacement in Source units. |
| `camera_pitch`, `camera_yaw` | Tick and offset pairs, ±180° pitch, ±360° yaw | Angular offsets relative to recorded look. |

Use whole numbers for static settings except speed. The field delimiter is a literal pipe. Keep option names and theme names lowercase. A comment starts with `#` on its own line. For a clean shot set `title_enabled=0|velo_enabled=0|input_enabled=0`. Encoding, resolution, frame rate and motion sampling stay fixed for the whole movie.

### Keyframes and layout in a playlist

A track contains up to 4096 `tick:value` pairs separated by commas. Use unique, strictly increasing ticks in the original recording. Each line or sidecar sets the whole track. Rate, FOV and offsets interpolate linearly and hold the nearest value outside the points. A freeze adds time only if its tick lies within the cut. Set `speed_keys=auto` or `fov_keys=auto` to remove an inherited curve before using a constant.

```text
tsurf_appreciation_b09|replays/appreciation/run.replay|start=300|end=369|speed_keys=300:0.5,330:1,369:2|fov_keys=300:85,339:65,369:85|freeze=339:300
tsurf_appreciation_b09|replays/appreciation/run.replay|start=300|end=369|camera=cinematic|camera_z=300:0,339:18,369:0|camera_yaw=300:0,339:17,369:0
```

Use **Design HUD & presets** to generate `hud_layout`. The component order is credit, speed and keys. For example, `-65,-85,-85,85,85,85,-1,-1,-1,120,120,110,95,110,2` sets the following fields.

1. Three horizontal and vertical pairs, each from −100 to 100. Use −101 for the default.
2. Three decimal RGB colors, from 0 to 16777215 or −1 for the default.
3. Three component sizes, from 50 to 200 percent.
4. Overall opacity from 0 to 100 percent and spacing from 50 to 200 percent.
5. Font number. Use 0 for the profile, 1 for Arial, 2 for Segoe UI, 3 for Verdana or 4 for Courier New.

### How long is a cut?

At a constant speed and 100 recorded ticks per second, duration in seconds is `(end - start + 1) / (100 × speed) + (hold_in_ms + hold_out_ms) / 1000`. Ticks 300–339 at 0.5× with two 100 ms holds take exactly one second. Playback speed changes how quickly the camera advances. The HUD still reports recorded velocity and the button mask from the source tick. Turning and strafing remain independent.

With speed keyframes, SVR integrates the time spent between successive source ticks at the changing rate. Each freeze adds its duration once. The editor and renderer use the same native calculation.

SVR rounds each cumulative frame boundary up once. This keeps long queues of fractional-speed clips in sync. Fades and map loading add no frames. If a cut receives zero output frames, increase the output rate, extend the range, add a hold or reduce speed. The log lists each entry’s zero-based source and output intervals. The editor shows the rounded frame totals before capture.

## Playlists, maps and credits

For a file of trick links, run `.\editor-runtime\python.exe download_replays.py examples/trick-links.txt --render film.mp4` from the extracted Windows release. This contacts the public API. The downloader writes the active BSP stem for each [bundled map](MAPS.md), installs only the builds used by that playlist and installs the camera before starting CS:S. The separate `--output` option controls where replays and playlists are stored. Omit `--render` to download only.

The raw launcher produces one MP4 or MOV per playlist. The editor also offers separate clips and grouping by map in **Batch**. The raw launcher checks installed maps before capturing. For custom recordings, use plain or gzip-compressed text. The first row contains timed start, timed end, duration and entry velocity. Each following row stores X, Y, Z, pitch, yaw and a decimal button mask. Separate fields with pipes. Additional fields are supported.

Use the map stem that CS:S can load with its `map` command. For example, a collection indexed under `tsurf_shimmer` can use the installed BSP `tsurf_shimmer_b01.bsp`. Install uncompressed BSPs under `cstrike/maps/` or `cstrike/custom/<pack>/maps/`, along with any map-specific materials and models.

For the bundled examples and downloaded collections, a sibling `record.json` supplies the trick and player when the basename in `replay_path` matches the replay file. Keep each replay in its own folder so that files named `run.replay` have distinct credits. For the Appreciation example, the relevant fields look like this.

```json
{"trick":"Pink Ambulance","player":"prog","replay_path":"replays/appreciation/run.replay"}
```

A missing sidecar also permits folder attribution for a 32-hex-digit replay ID under `Tier N/Trick [id]/Player [id]/`. Otherwise the renderer uses the replay filename stem. Credits and paths support UTF-8.

## Playlist defaults

Live preview and playlist exports use the **TrickSurf profile**. SVR reads `default.ini` as a shared base, then applies `tricksurf.ini`. The shipped TrickSurf profile selects Glacier, enables credits, speed and the keypad, and produces a silent 1920×1080 H.264 movie at 120 fps.

CS:S renders at 2560×1440 with 16× anisotropic filtering and its own screen-space motion blur disabled. SVR samples camera motion at 960 Hz. The 0.32 exposure blends the last 2.67 ms of each output frame. SVR downsamples the scene in linear light, draws the overlays at output resolution, then fades the complete picture.

Studio’s optional **HDR scale** fixes scene brightness independently of the motion shutter. Zero leaves CS:S in control. A nonzero `hdr_percent` in a project adds `mat_force_tonemap_scale` to a temporary copy of the movie startup configuration. A value of 50 sets a scale of 0.50. This affects Live and encoded sessions on HDR maps. The command-line playlist and ordinary demo defaults remain unchanged.

The launcher uses the resolution in `data/games/cstrike_steam.ini` if you specify one with `-w` and `-h`. Use `-windowed -w 1920 -h 1080` to reduce GPU work. The 1440p resolve applies only to a 2560×1440 surface with motion sampling enabled. Set `playlist_downsample=0` to keep its native dimensions. Other resolutions pass through unchanged.

Edit `data/profiles/tricksurf.ini` in a release or `bin/data/profiles/tricksurf.ini` in a checkout. The following values ship in the TrickSurf profile.

```ini
video_fps=120
video_encoder=libx264
video_x264_crf=13
video_x264_preset=fast
velo_fps=120
motion_blur_enabled=1
motion_blur_fps_mult=8
motion_blur_exposure=0.32
playlist_downsample=1
playlist_fade_ms=240
hud_theme=glacier
```

### Editor and standalone configuration

Open [SVR settings](GUIDE.md#svr-settings) to inspect, import or export a movie profile. Every shipped profile option is represented in the editor. The AAC encoder is fixed and `lagcomp_override` applies to conventional demos only. TrickSurf uses original 100 Hz input ticks. A speed display with a lower `velo_fps` holds the last number between refreshes while the camera and buttons keep their own timing.

The built-in H.264 options `libx264` and `libx264_444` use `.mp4`. Set `video_x264_intra=1` for independent keyframes. For editing, use `video_encoder=dnxhr` with `video_dnxhr_profile=lb`, `sq` or `hq` and an output ending in `.mov`. Enable stereo game sound with `audio_enabled=1` and `audio_encoder=aac`. Leave `-nosound` out of a standalone audio launch.

Studio stores project-specific overrides in `.svrproject` and stages a temporary profile for each capture. The `# studio_size` and `# studio_hdr_percent` comments round-trip Studio-only settings. Standalone resolution still comes from `cstrike_steam.ini`. Use **INI & CFG files** to change installed defaults explicitly. The editor backs up the previous bytes and checks for conflicting edits.

Add local Source commands to `data/cfg/svr_movie_start_user.cfg` or `data/cfg/svr_movie_end_user.cfg`. Standalone SVR runs each required CFG first and its optional user CFG second. Launch arguments and user commands stay out of shared projects. Queued jobs record a digest of the local launch and command files, and need to be queued again if those files change.

Each end of a clip fades over 29 frames at 120 fps. For short tricks, each fade is limited to one quarter of the clip. Use `playlist_fade_ms=0` for hard cuts. Changing the fades never changes the playlist duration.

By default playback includes the timed start and finish ticks. The camera smooths small changes in look angle using neighboring ticks. These PowerShell variables change the command-line defaults for the current session. Remove a variable or set it to `1` to restore the default. The editor sets both to `1` and uses the clip options for these choices.

```powershell
$env:SVR_TRICKSURF_TIMED_ONLY = '0'   # Include the entire approach and landing
$env:SVR_TRICKSURF_SMOOTH_LOOK = '0'  # Use the original look angles
```

## Configure the HUD

Use the same four theme buttons in the settings pages, **Theme & HUD** and **Design HUD & presets**. In the editor, the highlighted button shows the effective theme for the active cut. The inspector’s **Inherit** option follows the recording’s sidecar when available. **Auto** uses the movie theme.

For the standalone launcher, the playlist entry takes priority over its sidecar, then `--theme`, then `hud_theme` in the profile. For example, with `--theme mono`, a cut with `hud_theme=ember` uses Ember. A second occurrence with `hud_theme=auto` uses Mono even if the file’s sidecar specifies Ember. Theme choices leave recorded input timing unchanged.

| Value | Accent | Appearance |
| --- | --- | --- |
| `glacier` (default) | `#91E4FF` | Floating two-line credit, ice-blue speed marks and a compact dark keypad |
| `mono` | `#FFFFFF` | Light lettering, white highlights and an open keypad with fine row dividers |
| `ember` | `#FFC078` | Amber highlights, separate dark keys and a single line for short credits |
| `classic` | `#D6F5E8` | Graphite panels and larger mint keys |

Glacier, Mono and Ember reserve four speed digits to keep the units steady. Key fills change immediately. A small underline recedes over 90 ms after release and resets on each cut.

**Pressed key color** follows the first available choice in this list.

1. The key color in `hud_layout`, if set. Use `-1` for that component to remove it.
2. The cut’s `accent`, including an inherited sidecar accent. Use `accent=auto` to clear it.
3. A fixed `input_active_color` in the profile, such as `145 228 255 255` for opaque ice blue. For automatic color, keep `hud_theme` and omit or comment out `input_active_color` in `tricksurf.ini`.
4. The active theme’s accent.

| Display | Settings |
| --- | --- |
| Trick and surfer, top center | `title_enabled=1` shows the credit. Set it to `0` to hide it. |
| Velocity, bottom left | `velo_enabled`, `velo_font_size` and `velo_fps` control visibility, size and update rate. `velo_length` accepts `xy` (horizontal), `z` (vertical) or `xyz` (3D). |
| Showkeys, bottom right | `input_enabled`, `input_scale`, `input_active_color` and `input_inactive_color` control the keypad. The rows are **+left · W · +right**, **A · S · D**, and **Walk · Duck · Jump**. |

![Rendered speed, title and key treatments for the four themes](images/themes.jpg)

For the keypad, set `input_scale` to 50–500 percent. For speed, use `velo_font_size` from 16 to 192. Position either with `input_align` or `velo_align` using X and Y from −100 (left or top) to 100 (right or bottom). Traditional demo profiles can keep `input_style=arrows` and `velo_style=classic`.

The Duck tile follows the recorded key. The camera follows the physical crouch state when present, so it can stay low after the key is released on a ramp. Older six-field recordings estimate that state from movement.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The launcher prints its usage line | Start it from the folder containing the executable and `data/`. Check the playlist path, the argument order and that the output is a new `.mp4` or `.mov` in an existing folder. Quote shell arguments containing spaces. |
| The game updated and capture fails | Compare the separate App 240 build and ClientVersion in the launcher log to the [verification record](VERIFICATION.md). Check that the launcher and DLLs came from the same ZIP. |
| A clip setting seems to persist | Check for a file ending in `.replay.ini` next to the recording. Use `auto` on the playlist line to ignore a single saved setting. |
| A map or replay fails preflight | Open `data/svr_log.txt` for the playlist line and reason. Check the installed BSP stem and resolve the replay path from the playlist's folder. |
| Windows reports that the manual PowerShell camera installer is unsigned | Open Properties on the downloaded ZIP, select **Unblock** if Windows offers it, and extract it again before running the command. |
| The camera fails to appear or FOV control is unavailable | Close CS:S and rerun the installer from this release. It copies the DLL into the game's `bin/x64` and registers it in `sdkenginetools.txt`. It preserves existing entries and backs up the manifest when changing it. |
| Encoding stops before publication | Check `data/encoder_log.txt` alongside the SVR log. An interrupted process may leave a `.svr-*.partial.mp4` or `.svr-*.partial.mov` next to the requested output. |
| Unicode paths fail under Proton | The tested setup used Proton Experimental, an initialized Steam prefix, a UTF-8 host locale, `proton runinprefix` and `WINEDLLOVERRIDES=dxgi,d3d11,d3d9=n,b`. |

## Other SVR workflows

To record a conventional Source demo, launch `.\svr_launcher64.exe cstrike_steam.ini`, load the demo and use `startmovie movie.mp4 profile=tricksurf` and `endmovie` in the game console. Interactive recordings go to `movies/` beside the launcher. Replay-based attribution and key data come from the TrickSurf playlist. SVR Studio's binary ReplayViewer workflow is a separate upstream integration. Local TrickSurf playlists require only the standalone release, the installed camera, CS:S and the referenced maps.
