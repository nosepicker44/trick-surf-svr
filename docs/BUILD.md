# Build, test and package TrickSurf SVR

These steps are for maintainers. To run a prebuilt app, open **START-HERE.html** in its extracted folder. For development, work from the Git checkout or the `source/` folder in **SourceDemoRender-TrickSurf-source.zip**. All commands start at that project root. The [repository map](REPOSITORY.md) explains where each component lives.

## 1. Build the Windows renderer

Windows x64 is the supported target. Studio uses the Windows x64 renderer for the Steam App 240 client. The optional Linux launcher starts that same Windows client through Proton. Building the renderer does not require a game installation.

1. Open a Visual Studio 2026 x64 Developer Command Prompt with MSBuild, MSVC v145, the Windows SDK and `fxc.exe`.
2. Extract the [FFmpeg 8.1 Windows x64 GPL shared build](https://github.com/BtbN/FFmpeg-Builds/releases) into `deps/ffmpeg/`. Check for headers in `include/`, `avcodec.lib`, `avformat.lib`, `avutil.lib` and `swresample.lib` in `lib/`, and their respective DLLs (majors 62, 62, 60 and 6) in `bin/`. See [build provenance](../licenses/FFmpeg-build.txt).
3. Get the [tested CS:S SDK](https://github.com/alliedmodders/hl2sdk/tree/47f0ea659bc70718f9c41a7830b6ad943a68ba09) and build the solution.

```bat
git clone --branch css https://github.com/alliedmodders/hl2sdk.git ..\hl2sdk-css
git -C ..\hl2sdk-css checkout 47f0ea659bc70718f9c41a7830b6ad943a68ba09
release.cmd
```

If you already have the SDK, skip the clone and use `release.cmd "/p:CssSdkRoot=D:\SDKs\hl2sdk-css"`. The SDK supplies the tool framework and zlib headers plus x64 `tier0.lib`, `mathlib.lib` and `libz.lib`. MinHook, json11 and stb sources are included.

`release.cmd` builds MinHook and `svr.slnx`, calls `tools/build_shaders.cmd` for five compute shaders, then copies the FFmpeg DLLs to `bin/`. Keep the game and standalone DLLs, camera and Python editor from the same build. The live preview protocol spans both languages.

## 2. Build the desktop editor

### Windows package inputs

Use Python 3.12 or newer and x64 MinGW-w64 GCC and G++. Place the [embeddable Windows x64 CPython 3.14.11 ZIP](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip) and [zlib 1.3.2 archive](https://zlib.net/fossils/zlib-1.3.2.tar.gz) in `build/editor-inputs/` as `python.zip` and `zlib.tar.gz`. Download the wheels into the same folder.

```powershell
py -3 -m pip download --platform win_amd64 --only-binary=:all: --python-version 3.14 -d build/editor-inputs PySide6-Essentials==6.10.2 av==16.1.0 numpy==2.5.5 srctools==2.7.0 attrs==26.1.0 typing_extensions==4.16.0 useful_types==0.2.1
py -3 tools/build_editor.py
```

The build checks each input against a SHA-256 digest in `tools/build_editor.py`. It writes `bin/Edit-Replays.exe`, `bin/svr_preview64.dll`, the private runtime in `build/editor/` and its manifest in `build/editor-files.txt`. Run the Windows launcher from a packaged app. On Linux, substitute `python3` for `py -3` and use the `x86_64-w64-mingw32-` compiler prefix.

The packager copies the files in that manifest into `editor-runtime/` in the Windows ZIP. Keep the directory intact when distributing or extracting the app. Its `.pyd` files are compiled Python extensions. PySide6 and Shiboken supply the desktop interface, PyAV decodes rendered frames, and CPython includes modules for TLS, SQLite, compression and other standard library features. Some load only when a feature is used. Keep these build outputs out of Git and the source ZIP.

### Linux package inputs

This optional build supports developer checks. Use x86-64 Linux, g++, zlib development headers, Python 3.14 and X11 or XWayland. PyAV requires a matching CPython wheel. In the same tree as the Windows build, run the following.

```sh
python3.14 -m pip install --target build/editor-linux PySide6-Essentials==6.10.2 av==16.1.0 numpy==2.5.5 srctools==2.7.0 attrs==26.1.0 typing_extensions==4.16.0 useful_types==0.2.1
python3.14 tools/build_editor.py --linux
./Edit-Replays
```

This builds `build/libsvr_preview.so` against the host C++ standard library. Live preview and capture additionally require the Windows CS:S client initialized through Proton Experimental. Install Gamescope for headless mode. Studio disables the Proton controller bus (`winebus.sys`) only for headless launches. The replay supplies all inputs and each job can exit without leaving a device helper running. See [setup](../START-HERE.html#start).

1. Extract the **Linux tar.gz** to a writable directory. Open the **TrickSurf** folder and run **Edit-Replays** as an executable. The bundled Qt interface and decoder need system Python 3.14, zlib and X11 or XWayland.
2. For live viewing and export, select **Proton Experimental** for CS:S in Steam, install the Windows version and start it once. Close the game and leave Steam running. The editor expects Steam under `~/.local/share/Steam` and a game library visible to the App 240 prefix.
3. Install **Gamescope** with its headless backend or turn off **Headless** in **SVR settings** and save. Proton rendering is experimental. The native Linux game cannot load the Windows replay camera.

## 3. Regenerate the offline guide

Edit [the shared walkthroughs](GUIDE.md) and [HTML template](guide.html.in). The guide also imports the [clip settings table](RENDERING.md#per-clip-settings-reference) and [map credits](MAPS.md). Use the same interpreter to generate, test and package the guide. Replace `python3` with `python3.14` for the Linux editor build or `py -3` on Windows.

```sh
python3 -m pip install markdown-it-py
python3 tools/build_guide.py
```

Keep the generated [source guide](../START-HERE.html) with the source. It works without the MP4. The packager checks that the guide matches the current documentation and creates a separate video-enabled copy for each app. No documentation build tools are required to read the guide.

## 4. Test from source

The native tests use a C++17 compiler, zlib headers and a fresh scratch directory. The Python and Qt checks below use the Linux editor build, including QtTest. Install the FFmpeg command-line tools for the decoder and movie checks.

After building the [native preview](#linux-package-inputs) and installing the [guide dependency](#3-regenerate-the-offline-guide), run the offline checks together.

```sh
python3.14 tools/check.py --editor
```

This runs the two portable C++ tests, Python discovery and five offscreen Qt scripts. The runner uses `g++` or the compiler in `CXX`, adds `build/editor-linux` on Linux and stops at the first failed command. Omit `--editor` to skip the five Qt scripts. The separate queue and live game checks below require additional setup.

To run a single suite or pass optional inputs, use the individual commands below.

```sh
scratch=$(mktemp -d)
g++ -std=c++17 tests/tricksurf_test.cpp src/tricksurf/replay.cpp -lz -o "$scratch/replay-test"
"$scratch/replay-test" "$scratch/replays"
g++ -std=c++17 tests/tricksurf_credit_test.cpp src/tricksurf/credit.cpp src/tricksurf/replay.cpp deps/json11/json11.cpp -lz -o "$scratch/credit-test"
"$scratch/credit-test" "$scratch/credits"
PYTHONPATH=build/editor-linux python3.14 -m unittest discover -s tests -p 'test_*.py'
PYTHONPATH=build/editor-linux python3.14 tests/editor_ui.py
PYTHONPATH=build/editor-linux python3.14 tests/editor_workflows.py
PYTHONPATH=build/editor-linux python3.14 tests/editor_settings_ui.py
PYTHONPATH=build/editor-linux python3.14 tests/editor_controllers.py
PYTHONPATH=build/editor-linux python3.14 tests/editor_offline.py
```

The replay test accepts an optional second argument pointing to the [reference recording](VERIFICATION.md#verification). The credit test accepts a collection directory containing `records.json` as its optional second argument. Downloader tests use simulated responses. Check test output for skipped native or decoder cases before claiming coverage.

To run Qt without a window manager, set `QT_QPA_PLATFORM=offscreen`. The workflow test uses temporary projects and simulated render failures. For the producer and encoder queue stress test use Windows x64 with assertions enabled, or a MinGW-w64 POSIX compiler and Wine. On a case-sensitive host, expose the toolchain’s `windows.h` as `Windows.h` on the include path if necessary.

```sh
printf '#include <windows.h>\n' > "$scratch/Windows.h"
x86_64-w64-mingw32-g++ -std=c++17 -O2 -static -I"$scratch" -Ideps/stb -Isrc/svr_common \
  tests/encoder_queue_test.cpp src/svr_common/svr_fifo.cpp src/svr_common/svr_alloc.cpp -o "$scratch/queue.exe"
WINEPREFIX="$scratch/wine" wine "$scratch/queue.exe"
```

Expect all 33,000 descriptors followed by the flush marker and a successful stop while blocked. For the editor control protocol, check the 192-byte header, 3,296-byte live payload and 40-byte layout against the native structures when rebuilding both sides.

### Offline preview and Blender comparison

After the Linux build, copy `editor-data/offline/` from an extracted app or prepare the cache from the verified 15-map pack and a local CS:S installation. A first preparation retrieves a pinned BSPSource release and uses its private Java runtime. Use `--no-download` to require an already installed extractor. The command also accepts `--game` and individual BSP stems.

```sh
python3.14 tools/prepare_assets.py prepare --maps-dir "/path/to/app/maps"
python3.14 tools/prepare_assets.py verify
PYTHONPATH=build/editor-linux QT_QPA_PLATFORM=xcb python3.14 tools/preview_tour.py --movie dist/previews/offline-tour.mp4
```

The GPU check samples 21 poses per map three times, measures draw and readback at 1280×720 and rejects network or game discovery. Omit `--movie` for stills only. The optional tour records the viewport and Qt HUD at 60 fps. The benchmark excludes encoding, PNG writes and the HUD.

For the separate background trial use Blender 4.5 LTS and [SourceIO 6.1.0](https://github.com/REDxEYE/SourceIO/releases/tag/6.1.0). Save the release asset `SourceIO.zip` to `build/research/SourceIO-6.1.0.zip`. Studio's source tools use a temporary Blender configuration and check the add-on hash. Supply `--blender /path/to/blender` if automatic discovery fails. [SourceOps](https://github.com/bonjorno7/SourceOps) targets export back to Source. It is unnecessary for importing compiled BSPs.

```sh
export PYTHONPATH=build/editor-linux
python3.14 tools/blender_trial.py --cached --out build/research/direct
python3.14 tools/blender_trial.py --baked --out build/research/baked
python3.14 tools/blender_trial.py --baked --playlist examples/custom.txt --movie dist/previews/blender-cuts.mp4 --timeout 3600
```

`--cached` exercises SourceIO using prepared files. `--baked` passes the same geometry and lightmaps as the viewport to EEVEE and requires only Blender and the prepared cache. Movie output is an experimental silent H.264 scene pass using the final temporal pose per frame. It omits the editor HUD, transitions and multi-sample shutter integration. A fresh background process isolates each occurrence. Use a new output filename and a separate `--out` directory for each comparison.

For matched measurements render `examples/playlist.txt` through SVR at 720p60, two temporal samples, 0.32 exposure, zero fade and all HUD components disabled. Use the same map revisions. These tools compare the resulting 9,120-frame movie with the saved poses.

```sh
QT_QPA_PLATFORM=offscreen python3.14 tools/compare_tour.py --movie clean.mp4 --blender build/research/baked
python3.14 tools/compare_landmarks.py --reference clean.mp4 --blender build/research/baked
```

## 5. Package the releases

Supply the original compressed BSPs, prepared offline cache and tutorial from a matching extracted app. **Two runs, one movie** runs for 2:40. FFmpeg encodes the tutorial as 1920×1080 H.264 at 60 fps with on-screen instructions, optional English subtitles, 14 chapter markers and no audio stream. The [Double Run project](../examples/double-run.svrproject) uses 120 fps for its own export. The source guide keeps the written chapters and [WebVTT captions](TrickSurf-SVR-Tutorial.en.vtt). The app guide embeds the captions for local playback.

When replacing the movie, keep the chapter times in the [tutorial table](GUIDE.md#tutorial), `CHAPTER_SECONDS` in `tools/build_guide.py`, the poster, captions, duration and packaging digest in sync. Inspect the movie with `ffprobe -v error -show_chapters -show_streams docs/TrickSurf-SVR-Tutorial.mp4` in a release folder.

Build the Windows and source ZIPs with the prepared map assets. The following command works with an extracted app as the input.

```sh
python3 tools/package.py --maps-dir "/path/to/app/maps" --cache-dir "/path/to/app/editor-data/offline" --tutorial "/path/to/app/docs/TrickSurf-SVR-Tutorial.mp4"
```

The default paths are `maps/`, `editor-data/offline/` and `release-assets/TrickSurf-SVR-Tutorial.mp4`. Use [asset preparation](#offline-preview-and-blender-comparison) to generate the cache locally if needed. Add `--linux` after building both editor targets to stage all three archives, including the experimental Linux package. On Windows, `publish.cmd` forwards the same options.

For each catalogued BSP the packager includes exactly `<stem>.bsp`, `manifest.json` and `content.zip` under `editor-data/offline/<stem>/`. It checks the BSP and content hashes, rejects incomplete caches and verifies the manifest against `offline_manifest_sha256` in the map catalog. The manifest hash uses UTF-8 and LF line endings. If an intentional cache update changes the hash, review the asset list and provenance before updating the catalog. Use a matching release cache to reproduce an older build. Packaging never downloads assets or copies the BSPSource runtime, user preferences, logs or other local files. It validates the staged archives before replacing the files in `dist/`.

| Output in `dist/` | Contents |
| --- | --- |
| `SourceDemoRender-TrickSurf-win64.zip` | Windows launcher, private runtime and shared app files |
| `SourceDemoRender-TrickSurf-linux-x64.tar.gz` | Linux launcher, native preview, Python dependencies and shared app files under `TrickSurf/` |
| `SourceDemoRender-TrickSurf-source.zip` | Development tree under `source/`, including project files, tests, documentation, configurations and map catalog |
| `*.sha256` | One checksum file per archive |

All three archives include the map tour, five custom cuts, camera project, Double Run project and the selected replay files with their `record.json` credits. Keep the relative paths under `examples/replays/` intact. Both apps also include the Windows renderer, editor modules, map pack, prepared offline cache, camera installer, downloader, notices, one offline guide and one copy of the MP4. The source ZIP omits prebuilt runtimes, downloaded dependencies, cache files, BSPs and video. The SDK and FFmpeg development files are separate inputs.

The source ZIP uses the paths returned by `git ls-files` and reads their current contents from disk. Stage added, renamed and removed paths before packaging. In an extracted source ZIP, edit `SOURCE_FILES.txt` to reflect those changes. Both app archives use the explicit `APP_FILES` list in `tools/package.py` for shared code and assets. Update it when moving modules, images or the stylesheet. The [layout tests](../tests/test_layout.py) check that the assembled package works outside the checkout.

## 6. Verify an extracted release

From `dist/`, run `sha256sum -c SourceDemoRender-TrickSurf-*.sha256` for the checksums you built or compare PowerShell's `Get-FileHash` results to the corresponding files. Extract each archive into a clean writable folder. Check the editor, offline chapter links and assets with a path containing spaces and Unicode. Confirm the source guide opens without the video.

With Steam and the network unavailable, open **Setup & logs → Offline assets…** in a fresh extraction. Confirm **15 of 15 cached**, run **Verify** and play the tour in **Textured** mode without running **Prepare all maps**.

### Stock-map smoke test

Use the **source tree** for the test script and the **extracted Windows app** for the runtime. The script generates its own synthetic Dust II and Train traces in a temporary directory. These fixtures are separate from the public map tour. With Steam running and CS:S closed, select the directory containing `cstrike_win64.exe`. Put `ffmpeg` and `ffprobe` on PATH and use the shipped profile.

```powershell
$app = 'D:\SVR'
& "$app\Install-TrickSurfCamera.ps1" -GameDirectory 'D:\SteamLibrary\steamapps\common\Counter-Strike Source'
Remove-Item Env:SVR_TRICKSURF_TIMED_ONLY, Env:SVR_TRICKSURF_SMOOTH_LOOK -ErrorAction SilentlyContinue
.\tests\playlist-smoke.ps1 -SvrDirectory $app
```

Expect 256 frames at 1080p120, switches to Train and back at frames 86 and 171, and black endpoints. The sidecar and override pass yields 60 + 120 + 60 frames. Inspect both movies for HUD and credit placement. The optional `-Launcher` accepts a wrapper that translates absolute paths for Proton, preserves arguments and returns the launcher exit code.

### Studio capture checks

Run `tests/studio_smoke.py` from this source tree against a matching extracted app. It installs the replay camera in the specified x64 game, starts several CS:S sessions and creates a new output directory. Keep Steam running and close the editor and game first. Prefer a test copy of the game in its own Steam library with an initialized App 240 prefix. On Linux use the extracted Linux app, Python 3.14, Proton Experimental and Gamescope.

```sh
python3.14 -B tests/studio_smoke.py "/path/to/TrickSurf" "/path/to/steamapps/common/Counter-Strike Source" "/path/to/new-output"
```

```powershell
& "$app\editor-runtime\python.exe" -B .\tests\studio_smoke.py $app 'D:\SteamLibrary\steamapps\common\Counter-Strike Source' 'D:\test-output'
```

The [fixture generator](../tests/stock_fixtures.py) creates the test recordings and timing project in `stock/` under the new output directory. Expect exact live source ticks 50 and 49, then a shutter sample between them. The fixture uses a fixed 50% HDR scale. The script compares ten live images to sampled RGB channels in a 119-frame lossless proof. A mean absolute error of 15 or more on any checked frame warrants investigation on this static scene. The proof includes a still interval and its reviewed copy must match by SHA-256. Both Stop tests must leave no movie or staging file. If the finalization test misses that short phase, run again with a new output directory and inspect the session logs. The last launch captures 120 Train frames at 1920×1080. Use `--train-runs 5` to repeat that startup check.

Add `--profiles` to exercise the INI round trip, a two-map 4:4:4 all-keyframe H.264 job and a DNxHR SQ MOV. This checks for rendered direction arrows, 120 and 60 keyframes respectively, stereo AAC and a byte-identical reviewed MOV. These jobs include game audio and need a working audio output device.

### Desktop checks

1. Choose **Start offline** and open **Home → Example / All 15 TrickSurf maps**. Check that `examples/playlist.txt` has one playable entry per catalogued BSP in order. Verify the original credits on the 14 player recordings, including *!fish* by **pls** on Concrete Jungle. Check the scripted Grid demonstration and its offline source in `examples/replays/grid/record.json`.
2. Open **Example / Five custom cuts** (`examples/custom.txt`). Select the second *Pink Ambulance* by **prog** occurrence on Appreciation. Check ticks 300–339, speed 0.5×, 100 ms holds at both ends, 75° FOV and Ember. Expect one second or 120 frames at 120 fps. Row 3 should switch to *Bingo* by **c** on Compact.
3. Scrub in both directions, set new endpoints and change the HUD. Check live speed, keys, accent, motion blur and fade bypass. Switch maps. Confirm local edits make no TrickSurf requests.
4. Export the enabled playlist and reopen it. Verify repeated entries keep their own settings. Restore the original second cut for **Final preview**. At 120 fps with eight samples, frame 48 should display tick 315. Save the unchanged MP4 with **Render clip**, then compare hashes. Editing the theme should leave review.
5. Stop a longer render after progress starts. Check that the requested destination is absent. Test the automatic Live CS:S preference in **Defaults** and both capture modes in **SVR settings**.
6. Open **Example / Camera and timing project** (`examples/first-edit.svrproject`). Verify 323 frames for the three enabled cuts joined at 120 fps. Check the speed ramp on Appreciation from tick 300 to 369, the freeze at 339, the raised camera on the second cut, the Compact cut at ticks 230–329 and the disabled last entry. Retry an interrupted output without replacing the others.
7. Reopen a project containing a missing replay. Relink it, undo and redo the change, then recover an autosave. Confirm **Start offline** never starts a game while browsing cuts.

For shared encoder changes, play an ordinary offline demo and exercise `startmovie` with audio disabled and enabled. Check both tracks with `ffprobe`. The `aac` profile prefers Media Foundation and tries FFmpeg’s software AAC when the transform cannot open. Check `encoder_log.txt` for the selected implementation. The standard TrickSurf profile remains silent.

Report the host, game version and Steam build separately. The [verification history](VERIFICATION.md) records prior Proton runs and remaining native Windows and Studio checks.
