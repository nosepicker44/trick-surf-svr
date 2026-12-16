# Bundled CS:S maps

Both app releases include the original compressed BSP for each of the 15 maps in the trick.surf catalog checked on 11 December 2026. The source ZIP provides the catalog and checksums. The public name in a trick URL selects the exact BSP stem below. The credits come from the site's map index. [TrickSurf map index](https://api.trick.surf/maps)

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

Enter the **BSP stem** in the editor’s **BSP** field. [Browse TrickSurf](../START-HERE.html#downloads) chooses the versioned stem for you. Stock Dust II and Train come from CS:S. The offline sketch reads installed or bundled BSPs. Live CS:S loads the compiled map and game assets.

Use the same stem for repeated [playlist cuts](../START-HERE.html#advanced). For example, `tsurf_concretejungle_b16|run.replay|speed=0.75` changes playback speed and keeps the same map.

## Installation

Live preview, editor exports and the downloader’s `--render` option install only the required maps. New files go in `cstrike/custom/svr_tricksurf/maps/`. Each BSP is verified against the manifest before installation. A matching loose BSP in `cstrike/maps/` or another custom maps directory can be reused. If that location contains different bytes under the same name, the command reports the path so you can resolve the conflicting build.

To install manually, decompress the appropriate `maps/<stem>.bsp.bz2` files into that custom maps directory, keeping their exact `.bsp` filenames. A future trick.surf map outside this catalog can still be downloaded. Automatic rendering accepts an already-installed loose BSP with the exact unversioned API name. For a different local build, install its assets and use its stem in a manual playlist.
