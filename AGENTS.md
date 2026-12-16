# Working on the TrickSurf fork

## Source map

| Path | Responsibility |
| --- | --- |
| `src/tricksurf/` | UTF-8 playlists, text/gzip decoding, camera sampling, cumulative frame boundaries, and attribution |
| `src/svr_tricksurf_camera/` | Source SDK engine tool for the local replay camera and map visibility |
| `src/svr_standalone/game_tricksurf.cpp` | Playlist preflight, map loading, timed capture and movie publication |
| `src/svr_game/`, `src/svr_encoder/` | Scene sampling, HUD composition, and media encoding |
| `bin/data/` | Tracked runtime configs and default profiles. Compiled shaders go to `bin/data/shaders/`. |
| `download_replays.py` | Resolve public trick links, collect current CS:S leaderboard replays, and write SVR credits and an ordered playlist |
| `examples/`, `tests/` | Stock-map fixtures, portable and Qt checks, guide and archive tests, and the smoke script run from source against an extracted app |
| `maps/catalog.json`, `tricksurf_maps.py` | Verified BSP names and hashes, Steam discovery, map installation and handoff to the renderer |
| `replay_editor.py`, `editor_*.py` | Desktop Qt UI, playlist handling, API selection, BSP geometry and render jobs |
| `editor_engine.py`, `src/svr_standalone/game_editor.h` | SVR2 live camera requests, D3D11 composited readback, heartbeat, progress and cancellation. Keep the 192-byte header and 3,296-byte live payload in sync with `svr_playlist_capture.h`. |
| `editor_pages.py`, `editor_session.py` | Navigation, local preferences, live session handoff and encoded review |
| `src/editor/`, `tools/build_editor.py` | C++ camera bridge, software preview, Windows bootstrap and private runtime |
| `docs/GUIDE.md`, `docs/guide.html.in`, `tools/build_guide.py` | Shared guide content, offline template and generator. Keep the section IDs used by editor Help and F1 stable. |
| `tools/package.py` | App and source manifests, tutorial and map checks, ZIP and tar.gz creation, integrity checks and checksums |

## Playback contracts

Preserve playlist order and repeated entries. Treat the map as an explicit input. The capture clock advances only when a sample is rendered. Replay ticks occur at 100 Hz. Playlist rendering defaults to timed clips and smoothed look angles. The portable loader still accepts full recordings. Timed cuts include both recorded endpoints. Sample buttons on their original tick and derive physical crouch from the hull where recorded. Keep UTF-8 trick and player names intact.

Preserve the conventional demo and Studio code paths when changing shared overlays. Recheck the portable tests and use the source smoke script for changes affecting capture or ordering. Build prerequisites, commands and the tested SDK revision are in [the build guide](docs/BUILD.md). Historical game test results are in [the verification record](TRICKSURF_PLAN.md).

## Documentation and distribution

After editing the guide or template, run `python3 tools/build_guide.py` and include `START-HERE.html` in the source tree. The app guide adds the video during packaging. Keep the tutorial, map binaries, local preferences and downloads out of the source inventory. Use `python3 tools/package.py --linux` to stage all three distributions after building both editor targets.
