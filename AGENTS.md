# Working on the TrickSurf fork

## Source map

| Path | Responsibility |
| --- | --- |
| `src/tricksurf/` | UTF-8 playlists, text/gzip decoding, camera sampling, cumulative frame boundaries, and attribution |
| `src/svr_tricksurf_camera/` | Source SDK engine tool for the local replay camera and map visibility |
| `src/svr_standalone/game_tricksurf.cpp` | Playlist preflight, map loading, timed capture and movie publication |
| `src/svr_game/`, `src/svr_encoder/` | Scene sampling, HUD composition, and media encoding |
| `bin/data/` | Tracked runtime configs and default profiles. Compiled shaders go to `bin/data/shaders/`. |
| `download_replays.py`, `tricksurf/downloads.py` | Resolve public trick links, collect current CS:S leaderboard replays, and write SVR credits and an ordered playlist |
| `examples/`, `tests/` | One replay and credit per catalog map, custom cuts and a sample project. Stock data is generated under temporary test directories by `tests/stock_fixtures.py`. |
| `maps/catalog.json`, `tricksurf/maps.py` | Verified BSP names and hashes, Steam discovery, map installation and handoff to the renderer |
| `replay_editor.py`, `tricksurf/ui/` | Desktop entry point, Qt controls, stylesheet and editor workflows |
| `tricksurf/` | Qt-free playlist, project, storage, configuration, BSP and job modules. See the [repository map](docs/REPOSITORY.md). |
| `tricksurf/engine.py`, `src/svr_standalone/game_editor.h` | SVR2 live camera requests, D3D11 composited readback, heartbeat, progress and cancellation. Keep the 192-byte header and 3,296-byte live payload in sync with `svr_playlist_capture.h`. |
| `tricksurf/ui/app.py` | Window and widgets. Each window creates its own workspace, playlist, session and production controllers. |
| `tricksurf/ui/workspace.py`, `tricksurf/ui/playlist.py` | Project settings, undo and recovery, ordered occurrences, selection and playback |
| `tricksurf/ui/session.py`, `tricksurf/ui/production.py` | Live handoff, review, preflight, export and render queue |
| `tricksurf/themes.py`, `tricksurf/config.py` | Four built-in themes, fixed native IDs and the TrickSurf profile layered over the shared SVR defaults |
| `src/editor/`, `tools/build_editor.py` | C++ camera bridge, software preview, Windows bootstrap and private runtime |
| `docs/GUIDE.md`, `docs/guide.html.in`, `tools/build_guide.py` | Shared guide content, offline template and generator. Keep the section IDs used by editor Help and F1 stable. |
| `tools/package.py` | App and source manifests, tutorial and map checks, ZIP and tar.gz creation, integrity checks and checksums |

## Playback contracts

Preserve playlist order and repeated entries. Treat the map as an explicit input. The capture clock advances only when a sample is rendered. Replay ticks occur at 100 Hz. Playlist rendering defaults to timed clips and smoothed look angles. The portable loader still accepts full recordings. Timed cuts include both recorded endpoints. Sample buttons on their original tick and derive physical crouch from the hull where recorded. Keep UTF-8 trick and player names intact.

Preserve the conventional demo and Studio code paths when changing shared overlays. Run `python3.14 tools/check.py --editor` for the portable, Python and Qt tests after building the preview. Use the source smoke script for changes affecting capture or ordering. Build prerequisites, commands and the tested SDK revision are in [the build guide](docs/BUILD.md). Historical game test results are in [the verification record](docs/VERIFICATION.md).

## Documentation and distribution

After editing the guide or template, run `python3 tools/build_guide.py` and include `START-HERE.html` in the source tree. The app guide adds the video during packaging. Keep the tutorial, map binaries, local preferences and downloads out of the source inventory. Keep each curated sample at `examples/replays/<map without tsurf_>/run.replay` with its own `record.json`. Track new source paths in Git or list them in `SOURCE_FILES.txt` for an exported tree. Add shared app files to `APP_FILES` in `tools/package.py`. Use `python3 tools/package.py --linux` to stage all three distributions after building both editor targets.
