# TrickSurf Studio · Windows interface review

**17 December 2026** · Baseline `6956491` · Studio 49 preview

The highest-impact issues were losing unsaved settings, displaying a simulated scene during encoded review, and hiding controls on scaled displays. All three had reproducible cases. The editor keeps the original seven sections, dark palette, TrickSurf profile and four HUD themes.

## What changed on screen

The two images show **End Credits by Mason**, row 12 of the map tour, at source tick **1175**. Both use a 1280 × 720 client and the default splitter position at 100% scale. Open either image at full size to compare the key labels and the cut range.

| Before | After |
| --- | --- |
| [![Shimmer in a small preview above the playlist, with a horizontal scrollbar under the inspector](images/ui-before.png)](images/ui-before.png) | [![Larger Shimmer preview, complete cut interval, three full playlist rows and a single vertical inspector scrollbar](images/ui-after.png)](images/ui-after.png) |
| 282 × 158 picture | 376 × 211 picture |

The preview has **78% more image area** at this size. The tradeoff is fewer playlist rows at tall window sizes. Drag the divider to rebalance the panes. Choose **↕** for a full playlist or **Hide playlist** to get a **734 × 412** picture while keeping the timeline and inspector.

![Shimmer with the playlist hidden, showing the preview, timeline and inspector](images/ui-preview.png)

### Display measurements

These are **logical pixels inside the Qt client**, excluding the title bar and taskbar. The image dimensions describe the 16∶9 picture inside the viewport. The exported resolution is independent of the editor size.

| Requested client | Before | After | Playlist after |
| --- | --- | --- | --- |
| 1920 × 1080 | 691 × 388 | 885 × 497 | 4 full rows |
| 1536 × 864 | 446 × 250 | 583 × 327 | 3 full rows |
| 1366 × 768 | 337 × 189 | 412 × 231 | 3 full rows |
| 1280 × 720 | 282 × 158 | 376 × 211 | 3 full rows |
| 1280 × 650 | 204 × 114 | 304 × 171 | 2 full rows |
| 1093 × 614 | Window grew to 1211 × 633 | 240 × 135 | 2 full rows |
| 1024 × 576 | Window grew to 1211 × 633 | 224 × 126 | 1 full row |
| 960 × 540 | Below previous minimum | 419 × 235 | Switch panes |

At 150% scale, a 1280 × 720 client occupies 1920 × 1080 device pixels. The picture measured 373 × 209 logical pixels. At 200% scale, the 1920 × 1080 test display exposed a 960 × 540 work area. The initial window fit at 940 × 492. **Pages** replaces the sidebar on compact windows. Below 560 logical pixels of client height, **Show playlist** and **Show preview** switch panes so the timeline stays clear of the transport controls. The minimum client is 940 × 480.

## Priority findings and fixes

| Priority | Reproduction at the baseline | Result after the change |
| --- | --- | --- |
| High | Enter 144 fps in SVR settings, leave it unapplied, edit a clip’s speed and undo. FPS returned to 120. | [Settings and history](../tricksurf/ui/workspace.py) preserve unapplied fields, including incomplete values. Shared HUD controls mirror each other. Changing projects or closing warns about unapplied settings. |
| High | Review Pink Ambulance at frame 60 and select Route. A path and simulated HUD replaced the movie. Play all could then leave the old frame number on another clip. | [Review state](../tricksurf/ui/session.py) hides offline controls during live and encoded viewing. [Drawing](../tricksurf/ui/widgets.py) gives native frames priority. The offline mode and label return on exit. |
| High | A short window hid controls on every page. In review, the 138-pixel cut label received only 35 pixels at 1280 × 720. | [Navigation](../tricksurf/ui/pages.py) and [editor layout](../tricksurf/ui/app.py) adapt to the client. Frame moves above the picture. The cut label now has 192 pixels. The HUD designer keeps its actions outside the scrolling area. |
| High | Filter the playlist to hide the active cut, or render row 3 of Five custom cuts. The dialog could say Clip 1 for Bingo. | [Preflight](../tricksurf/ui/production.py) carries the original occurrence through [planning](../tricksurf/jobs.py) and retries. Hidden targets are identified and disabled cuts give instructions before a file picker opens. Repeated entries retain their order. |
| High | Apply the HUD designer on row 5 without changing anything. It pinned six inherited choices. | [HUD edits](../tricksurf/ui/creative.py) preserve untouched controls and merge edited layout components across selections. Explicit presets still apply a complete look. Reset layout keeps the chosen theme and visibility. |
| Medium | Space on Snap started playback. Right on the inspector tabs advanced a tick. Ctrl+Z inside Speed could create a second project edit. | Focused controls receive their keys. Timeline shortcuts operate in the preview and timeline. Inspector edits use project history, including Redo. |
| Medium | Toggle a favorite, filter to zero matches, open an empty render queue or change output mode twice. | [Downloads](../tricksurf/ui/library.py) keeps visible selections and explains empty results. Queue commands reflect available jobs and files. Each output mode remembers its own folder and filename while preflight is open. |

## Visual and interaction review

- **Setup and Home.** Starting offline is the prominent first action. Setup explains the effect of connecting live on future opens. Home keeps the map tour, examples and session details together. Its content scrolls independently when a recovery prompt appears.
- **Editor and playlist.** The dark surround keeps bright ramp edges easy to follow. The ruler separates source time from the encoded frame control. The graph now says **XY speed** because it always measures horizontal motion. On narrow tables the thumbnail gives way to text. Long map names can still be abbreviated. Hover over a row for details or expand the playlist.
- **Downloads and browser.** A zero-result filter gives a recovery action. A long leaderboard title wraps, and the player column has a usable initial width. Some detailed leaderboard columns require horizontal scrolling at laptop widths.
- **Defaults and SVR settings.** Both pages keep independent edits outside the six shared HUD controls. Field labels, color controls and checkboxes have descriptive names. The four SVR tabs separate encoding, speed, keys and capture. A pending dot signals unapplied edits.
- **HUD and camera.** Glacier and Mono gain soft backing on bright maps. Short Ember credits fit inline. Classic uses larger key tiles. Key text adapts to small tiles and saturated accents. The camera dialog and designer respect the available screen height. [HUD example](images/hud.png) · [Encoded example](images/review.png)
- **Preflight, Render queue and logs.** Clip identity and output conflicts appear before committing to an export. Long messages wrap. An empty queue points to Add batch. Stop, retry, diagnostics and file actions depend on the job state.
- **Contrast and focus.** Using relative luminance of the solid style colors, normal text is 16.25∶1 and muted text 8.92∶1 against the window. Primary button labels range from 10.02∶1 in Ember to 16.11∶1 in Mono. The input outline rose from 1.84∶1 to 3.67∶1 against the field. Scroll handles rose from 1.93∶1 to 3.60∶1. Focus borders and underlines supplement color. These measurements exclude moving scenery and translucent overlays.

## Verification and remaining checks

The comparison used the Windows x64 package’s private Python, PySide6 and preview DLL under Wine on a headless 1920 × 1080 display. The patched run used the same runtime and bundled map cache. Qt reported scale factors of 1, 1.25, 1.5 and 2 with DejaVu Sans fallback. Captures covered the seven pages, all four settings tabs, textured, sketch and route views, the four clip themes, the designer, camera controls, preflight and encoded playback. Additional offscreen Qt tests exercised keyboard focus, project history, library filtering, invalid input, retries and simulated live handoffs.

For encoded review the test used a previously captured 120-frame MP4, requested frame 60, switched the stored offline choice to Route and compared the screenshots byte for byte. The picture stayed identical. Play all restored the offline label and started row 1 at tick 186. No new CS:S capture was made.

Before a native Windows release, repeat the small-window checks with Segoe UI, Windows text scaling, a visible taskbar and mixed-DPI monitors. Check keyboard focus with Narrator, then run the [game smoke test](BUILD.md) to compare live, encoded and offline HUDs. Offline typography, long credits, speed update cadence and key releases remain approximations. The Windows game compositor and replay timing code were unchanged.
