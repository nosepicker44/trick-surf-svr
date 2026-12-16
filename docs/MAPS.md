# Bundled CS:S maps

Open **Home → Example / All 15 TrickSurf maps** to play [one timed recording per map](../examples/playlist.txt) in the order below. Fourteen recordings have their original trick and player credits. The Grid entry, *Grid · Bonus ramp*, is a scripted offline CS:S demonstration with no leaderboard rank. All 17 Grid leaderboards were empty when the examples were selected.

Both app releases include the compressed BSPs and the [prepared offline assets](../START-HERE.html#offline-assets) for all 15 maps. The source ZIP includes the replay examples, catalog and checksums. The BSP stem is the exact map filename without `.bsp`. Map authors are credited separately from replay players, using the [TrickSurf map index](https://api.trick.surf/maps) checked on 11 December 2026.

| TrickSurf map | BSP stem written to the playlist | Map author credited by TrickSurf |
| --- | --- | --- |
| `tsurf_appreciation` | `tsurf_appreciation_b09` | Lucy |
| `tsurf_buck-wild` | `tsurf_buck-wild` | Buck Nasty, Leesriize |
| `tsurf_compact` | `tsurf_compact_b04` | owen608 |
| `tsurf_concretejungle` | `tsurf_concretejungle_b16` | pretzL, william |
| `tsurf_greatriver_xdre4m` | `tsurf_greatriver_xdre4m_b07fix` | monkeydie, Black |
| `tsurf_grid` | `tsurf_grid_b01` | Gorange Ninja |
| `tsurf_innovation` | `tsurf_innovation_b01` | Masog |
| `tsurf_instantdeath` | `tsurf_instantdeath_b08` | Hardex |
| `tsurf_japan_ptad` | `tsurf_japan_ptad_b05` | monkeydie, ptad |
| `tsurf_machine` | `tsurf_machine_b07` | z-machine, paper-cut |
| `tsurf_parc_colore` | `tsurf_parc_colore_b06` | Exither |
| `tsurf_shimmer` | `tsurf_shimmer_b01` | scaz.zaf |
| `tsurf_ski_2` | `tsurf_ski_2_gxds06_fix` | supermario, KapoNNiK |
| `tsurf_skyworld` | `tsurf_skyworld_fix` | Unknown |
| `tsurf_strafes` | `tsurf_strafes_b02` | Curuba |

## Playlists and custom cuts

Enter the **BSP stem** in the editor’s **BSP** field. [Browse TrickSurf](../START-HERE.html#downloads) chooses the versioned stem for you. The textured preview reads the bundled cache without launching the game. Live CS:S loads the compiled map and game assets.

In a playlist saved inside `examples/`, the line `tsurf_concretejungle_b16|replays/concretejungle/run.replay|speed=0.75` slows down *!fish* by **pls**. Repeat the same stem and path on another line to make an [independent cut](../START-HERE.html#advanced). Keep each `record.json` beside its own `run.replay` when moving files.

## Installation

Live preview, editor exports and the downloader’s `--render` option install only the required maps. New files go in `cstrike/custom/svr_tricksurf/maps/`. Each BSP is verified against the manifest before installation. A matching loose BSP in `cstrike/maps/` or another custom maps directory can be reused. If that location contains different bytes under the same name, the command reports the path so you can resolve the conflicting build.

The native `svr_launcher64.exe` checks for installed maps. Before launching the full tour directly, install all 15 through the editor or decompress each `maps/<stem>.bsp.bz2` into `cstrike/custom/svr_tricksurf/maps/` under your CS:S installation. Keep the exact `.bsp` filenames.

A future trick.surf map outside this catalog can still be downloaded. Automatic rendering accepts an already-installed loose BSP with the exact unversioned API name. For a different local build, install its assets and use its stem in a manual playlist.
