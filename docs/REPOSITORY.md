# Working in the TrickSurf SVR source tree

Run `./Edit-Replays` from a Linux source build or open `Edit-Replays.exe` in an extracted Windows release. Both launch [replay_editor.py](../replay_editor.py). The [downloader](../download_replays.py) has its own command line. Use [the build guide](BUILD.md) for dependencies and [the walkthrough](GUIDE.md) for editing.

## Where to change a feature

| Task | Start here | Check |
| --- | --- | --- |
| Resolve trick links, throttle requests or cache leaderboard responses | [downloads.py](../tricksurf/downloads.py) and [core.py](../tricksurf/core.py) | [Downloader fixtures](../tests/test_download_replays.py) |
| Locate Steam, verify map files or register the camera | [maps.py](../tricksurf/maps.py) and [map catalog](../maps/catalog.json) | [Map tests](../tests/test_tricksurf_maps.py) |
| Read playlists, inspect recordings or load BSP geometry | [core.py](../tricksurf/core.py), [scene.py](../tricksurf/scene.py) and [native preview](../src/editor/preview.cpp) | [Editor tests](../tests/test_editor.py) |
| Save projects, merge sidecars or recover a batch | [project.py](../tricksurf/project.py), [storage.py](../tricksurf/storage.py) and [jobs.py](../tricksurf/jobs.py) | [Project tests](../tests/test_projects.py) |
| Change a profile or an INI control | [config.py](../tricksurf/config.py), [settings.py](../tricksurf/ui/settings.py) and [config_files.py](../tricksurf/ui/config_files.py) | [Settings tests](../tests/test_settings.py) |
| Change the desktop layout, HUD designer or styling | [app.py](../tricksurf/ui/app.py), [pages.py](../tricksurf/ui/pages.py), [creative.py](../tricksurf/ui/creative.py), [widgets.py](../tricksurf/ui/widgets.py) and [style.qss](../tricksurf/ui/style.qss) | [Qt walkthrough](../tests/editor_ui.py) |
| Modify live preview, cancellation or progress | [engine.py](../tricksurf/engine.py), [game_editor.h](../src/svr_standalone/game_editor.h) and [svr_playlist_capture.h](../src/svr_common/svr_playlist_capture.h) | [Protocol tests](../tests/test_engine.py) and [Studio smoke checks](BUILD.md#studio-capture-checks) |
| Check a release or add a bundled file | [package.py](../tools/package.py) and [build_guide.py](../tools/build_guide.py) | [Layout](../tests/test_layout.py), [guide](../tests/test_guide.py) and [archive](../tests/test_package.py) tests |

## Updating a local Python script

The commands `python3 replay_editor.py` and `python3 download_replays.py` still work at the project root. Scripts that imported the former top-level modules should import their owners directly.

| Previous import | Current import |
| --- | --- |
| `import editor_core as core` | `from tricksurf import core` |
| `import editor_engine as engine` | `from tricksurf import engine` |
| `import tricksurf_maps as maps` | `from tricksurf import maps` |
| `import download_replays as downloads` | `from tricksurf import downloads` |
| `from editor_project import save_json` | `from tricksurf.storage import save_json` |
| `from editor_widgets import Worker` | `from tricksurf.ui.widgets import Worker` |
| `from replay_editor import Editor, STYLE` | `from tricksurf.ui.app import Editor, STYLE` |

## How the editor fits together

The Python package under `tricksurf/` resolves the app root once and keeps the shared modules usable without Qt. The separate C++ directory `src/tricksurf/` handles replay decoding, timing and credits. The native bridge in `src/editor/` lets Python inspect recordings through that implementation.

Each `Editor` is a Qt window with its own four controllers. It creates widgets, routes desktop events and coordinates shutdown. Use the following attributes in local scripts that work with an editor window.

| Window attribute | Owner | Responsibilities |
| --- | --- | --- |
| `editor.workspace` | [WorkspaceController](../tricksurf/ui/workspace.py) | Project location, settings, preference overrides, dirty state, undo, redo and recovery |
| `editor.playlist` | [PlaylistController](../tricksurf/ui/playlist.py) | Ordered cuts, current occurrence, source tick, playback, inspection and map loading |
| `editor.session` | [SessionController](../tricksurf/ui/session.py) | Live connection, capture, cancellation, review, copying a verified movie and switching jobs |
| `editor.production` | [ProductionController](../tricksurf/ui/production.py) | Preflight, queue journal, retries and one active batch row at a time |

For example, open a project with `editor.workspace.load(path)`, seek with `editor.playlist.seek(50)` and inspect `editor.session.job`. The editor page widget is `editor.workspace_page`. The [table view](../tricksurf/ui/playlist_view.py) displays a snapshot of the playlist. Keep edits in the controller that owns the data.

The [theme registry](../tricksurf/themes.py) defines the four HUD names, accents and native IDs. Display order and native IDs differ. The movie theme controls the desktop accent. The effective per-cut theme controls the HUD. [Profile loading](../tricksurf/config.py) applies `tricksurf.ini` over the shared SVR base, then the workspace reads preferences and project settings. The viewport retains the same profile dictionary through undo, redo and project changes.

Keep Qt imports inside `tricksurf/ui/` so the downloader and batch code can run independently. Run the [controller checks](../tests/editor_controllers.py) for independent windows, review handoffs and queue cancellation, and [workflow checks](../tests/editor_workflows.py) for editor operations. The test suite uses simulated game sessions. Real captures require a separate smoke run.

The native launcher in `src/svr_launcher/` starts a local game session. [game_tricksurf.cpp](../src/svr_standalone/game_tricksurf.cpp) coordinates the playlist and map transitions. The camera tool lives in `src/svr_tricksurf_camera/`. The game compositor in `src/svr_game/` passes frames to `src/svr_encoder/`. Shared declarations and helpers live in `src/svr_common/` and `src/svr_shared/`. Build the Windows solution from the root so its project paths stay valid.

## Files on disk

| Location | What belongs there |
| --- | --- |
| `bin/data/`, `bin/icons/`, `bin/locale/` | Source configurations, profiles and assets. The build also writes ignored binaries under `bin/` and compiled shaders under `bin/data/shaders/`. |
| `deps/`, `shaders/`, `licenses/` | Vendored sources, FFmpeg setup notes, shader sources and notices. The nested `deps/minhook/build/VC16/` contains required project files. |
| `docs/`, `docs/images/`, `examples/` | Manuals, screenshots and reusable fixtures. Regenerate [START-HERE.html](../START-HERE.html) with `python3 tools/build_guide.py` after changing guide inputs. |
| `build/` | Local compiler outputs, private Python runtimes, input wheels and scratch work. This directory can contain downloaded prerequisites. |
| `dist/`, `release-assets/` | The packager writes verified archives and checksums to `dist/`. Existing release snapshots in `release-assets/` stay separate. |
| `editor-data/offline/<stem>/` | Verified preview BSP, manifest and asset ZIP for each catalogued map. The packager includes these three files per map in both apps. Keep the binary cache out of Git and the source ZIP. |
| Other `editor-data/` files and `tricksurf-downloads/` | Private preferences, recovery files, diagnostics, BSPSource runtime and downloaded recordings. Keep these out of releases. |

## Keeping the example tour complete

The [tour](../examples/playlist.txt) follows the [map catalog](../maps/catalog.json) in order. For each map, keep one unmodified player recording or a clearly labelled local demonstration at `examples/replays/<short name>/run.replay`. The short name drops `tsurf_` from the public map name. Its sibling `record.json` supplies the BSP stem, credit, provenance and SHA-256. The [tour tests](../tests/test_examples.py) check these files, the native timing and the release manifest. The [stock fixture generator](../tests/stock_fixtures.py) creates separate inputs for repeatable smoke checks.

## Offline scene and comparison tools

[SourceUtils](https://github.com/Metapyziks/SourceUtils) provides C# readers for BSP, VPK and material data, with a WebGL viewer example. Its [compressed game lump reader](https://github.com/Metapyziks/SourceUtils/blob/e980f4f9c239c67386b820bc1a8c56c952908bb2/SourceUtils/ValveBsp/GameLump.cs) is a useful reference for static props. [srctools](https://srctools.readthedocs.io/en/stable/modules/bsp.html) can inspect BSP geometry, entities, materials and textures from Python. Studio ships srctools 2.7.0. SourceUtils is a reference for the scene readers. The renderer has no .NET dependency.

- [assets.py](../tricksurf/assets.py) manages local extraction, VPK resolution, checksums and the offline store. Opening a map performs no downloads.
- [mesh.py](../tricksurf/mesh.py), [props.py](../tricksurf/props.py) and [decals.py](../tricksurf/decals.py) build material batches, lightmaps and model instances.
- [surfaces.py](../tricksurf/surfaces.py) loads textures and shader parameters independently of Qt. [offline.py](../tricksurf/ui/offline.py) owns the per-window cache and preparation dialog. [gl_scene.py](../tricksurf/ui/gl_scene.py) owns the OpenGL resources.
- [Comparison instructions](BUILD.md#offline-preview-and-blender-comparison) cover the native camera schedule, cache-only tests and the experimental Blender renderer.

## Before packaging

Run `python3.14 tools/check.py --editor` after [building the editor](BUILD.md#2-build-the-desktop-editor). This covers offline behavior. Changes to playback or ordering also need the [stock-map smoke test](BUILD.md#stock-map-smoke-test). See [verification history](VERIFICATION.md) for previous game builds.

Use `git status --short` to inspect changes and `git ls-files` to review the source inventory. Follow the [packaging steps](BUILD.md#5-package-the-releases) for the external maps, tutorial and platform runtimes. App releases put the renderer beside the launch scripts. Source builds use `bin/`.
