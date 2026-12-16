# TrickSurf SVR

Turn a TrickSurf replay into a slow-motion shot, a multi-map compilation or a set of clips for your video editor. **Start offline with 15 textured maps and 15 replays** in the Windows app. When you're ready to export, Studio drives the replay camera in Counter-Strike: Source and records the result with Source Video Render.

**[Watch the render](#finished-playlist)** · **[Video tutorial](#video-tutorial)** · **[Install](#install-and-start-offline)** · **[Make your first clip](#make-your-first-clip)** · **[Camera moves](#animate-the-camera)** · **[Batch rendering](#render-a-playlist-or-a-batch)** · **[Troubleshooting](#troubleshooting)**

![The TrickSurf editor showing the sunset ramps of Shimmer, the replay timeline, the selected playlist row and the Playback inspector](docs/images/editor.png)

*End Credits by Mason, on Shimmer. To see this view, open the map tour, select row 12 and go to tick 1175.*

## Finished playlist

**Double Run** · 11.675 seconds · 1080p120

Watch *Bingo* by **c** on Compact with the Ember HUD, followed by *Pink Ambulance* by **prog** on Appreciation with Glacier. Studio rendered both runs as one MP4 in CS:S.

https://github.com/user-attachments/assets/5572692a-aaf7-45ea-b554-00edc97138c6

[Watch how to build this playlist](#video-tutorial) · [Open the example project](examples/double-run.svrproject)

## What you can do

| Task | Studio tools |
| --- | --- |
| Find a run | Browse trick.surf records, paste a trick link or open local replay files. Keep the original trick and player credits. |
| Cut a shot | Scrub a 100 Hz timeline with speed, key presses, crouch and timed-run boundaries. Mark turns, trim either end and loop a section. |
| Build a sequence | Duplicate a run for a second angle, reorder or disable cuts, and mix maps in one playlist. |
| Change the camera | Animate speed, field of view, camera position, pitch and yaw. Freeze on a particular tick. |
| Style the HUD | Choose Glacier, Mono, Ember or Classic. Position the credit, speed and keys, then save a reusable layout. |
| Check and deliver | Inspect the live game camera, step through the encoded movie and queue H.264 MP4 or DNxHR MOV exports. |

## Install and start offline

In [GitHub Releases](https://github.com/nosepicker44/trick-surf-svr/releases/latest), download **SourceDemoRender-TrickSurf-win64.zip** for Windows x64. Right-click the ZIP, choose **Extract All** and select a writable folder such as `C:\TrickSurf`. Keep `editor-data/offline/` beside the launcher. It contains about 1.2 GiB of prepared map assets.

| Download | Launch | Requirements |
| --- | --- | --- |
| `SourceDemoRender-TrickSurf-win64.zip` | Double-click **Edit-Replays.exe**. | 64-bit Windows. The app includes Python and Qt. |
| `SourceDemoRender-TrickSurf-source.zip` | Follow the [build guide](docs/BUILD.md). | Developer files and example replays. Supply the runtimes, maps, cache and tutorial separately. |

1. On **Setup & logs**, select **Start offline**. The bundled examples work without Steam, CS:S, BSPSource or a network connection.
2. On **Home**, click **Open map tour**. Select a row and press **Space**. Choose **Play all** to watch all 15 runs in order.
3. Drag the speed graph to scrub. Choose **Textured** for the 3D view, **Sketch** for lightweight geometry or **Route** to study the path from above.

![Studio Home with Open map tour, local replay and project controls, three examples and the current session](docs/images/home.png)

**On a smaller screen**, use **Pages** to switch sections when the sidebar is hidden. Choose **Hide playlist** for a larger picture with the timeline still visible. On very short windows, use **Show playlist** and **Show preview** to switch between them. Press **F11** for full screen and **Esc** to return.

**Textured** requires desktop OpenGL 3.3. Studio can show the sketch while textures load. The offline view uses baked lighting and stationary scenery. Check animated objects, water, reflections, exposure and final HUD placement in **Live CS:S**.

## Video tutorial

**Two runs, one movie** · 2:40 · 1080p60 · Silent with on-screen instructions

Follow along from Windows installation through downloading two TrickSurf replays, arranging the clips and rendering [Double Run](#finished-playlist).

https://github.com/user-attachments/assets/0fbdeb39-ee58-43ea-aabc-a43cfcaa764c

[Written walkthrough](docs/GUIDE.md#tutorial) · [English captions](docs/TrickSurf-SVR-Tutorial.en.vtt) · [Download the MP4 for offline viewing](https://github.com/nosepicker44/trick-surf-svr/releases/download/v49.0.0-preview.2/TrickSurf-SVR-Tutorial.mp4)

Open **START-HERE.html → Tutorial** in the extracted app, or press **F1** in Studio and choose **Tutorial**. Click a timestamp to jump to any of the 14 chapters. The app also includes the video at `docs/TrickSurf-SVR-Tutorial.mp4`.

| Time | Follow along |
| --- | --- |
| 0:06 | Download and extract the Windows ZIP. Launch **Edit-Replays.exe** and choose **Start offline**. |
| 0:34 | In **Browse TrickSurf**, paste the [Pink Ambulance link](https://trick.surf/maps/tsurf_appreciation/tricks/pink-ambulance) and download the run by **prog**. |
| 0:56 | Browse `tsurf_compact`, find **Bingo** and add the run by **c**. |
| 1:16 | Move Bingo to the top, give it the **Ember** HUD, then preview and save the playlist. |
| 1:44 | Prepare CS:S and check the movie settings. |
| 1:57 | Choose **Render playlist → Joined playlist → Render now** and follow the job in **Render queue**. |
| 2:24 | Watch `Double Run.mp4` go from Compact to Appreciation. |

**Try it offline.** Press **Ctrl+O** and open the bundled [Double Run project](examples/double-run.svrproject). Press **Ctrl+Shift+S** to save your own copy before editing. You can preview both runs without downloading anything. Export requires [CS:S and Steam](#5-connect-the-game).

## Make your first clip

In this separate editing exercise, you'll turn **Pink Ambulance by prog** on Appreciation into a **one-second replay**. The first four steps work offline. To inspect the finished settings immediately, open **Home → Example / Five custom cuts** and select row 2.

### 1. Keep the original run

Open the map tour and select row 1. Click **Duplicate** below the playlist. Studio selects the copy. Check that **Clip 02** appears above the inspector. Both rows reference the same replay, and each has its own settings.

### 2. Choose the moment

1. Enter **300** in **Tick**, then click **Set in**.
2. Enter **339** and click **Set out**.
3. Click **Zoom to cut**, enable **Loop**, then click **Play**. Drag either end of the selection to adjust it. **Snap** helps align the handles with markers and input changes.

A source tick lasts 10 milliseconds. Both endpoints count, so ticks 300 through 339 give you 40 ticks, or **0.400 seconds** at normal speed.

### 3. Make it last one second

In the **Playback** inspector, enter the values below. Leave the playback menu beside **Play** at **1×**. That menu changes how fast you watch the preview. **Speed ×** in the inspector changes the exported movie.

| Playback control | Value | Effect |
| --- | --- | --- |
| First tick / Last tick | 300 / 339 | Keep the selected turn. |
| Speed × | 0.5 | Stretch 0.400 seconds to 0.800 seconds. |
| Hold first / Hold last | 100 ms each | Add 0.200 seconds across the two ends. |
| Fade in / Fade out | 0 ms each | Keep both endpoints visible. |
| Look smoothing | 0% | Follow the recorded look angles. |
| Field of view | 75° | Narrow the lens for the close-up. |

Check the label beside **Tick**. It should read **300 – 339 · 1.000 s**. At 120 fps, that's exactly **120 frames**.

![Pink Ambulance duplicated in row 2, with the timeline zoomed to ticks 300 through 339, half speed and two 100 ms holds](docs/images/trim.png)

### 4. Style the shot and save

Open **Theme & HUD** and choose **Ember**. Press **Ctrl+Shift+S** and save a new project such as `Pink Ambulance.svrproject`. Keep the replay and its adjacent `record.json` together. A project remembers their locations, the cuts, markers, disabled rows, movie settings and playhead position.

To match row 2 of **Five custom cuts**, leave the HUD layout at its defaults. For a different look, try the [HUD designer](#customize-the-hud).

### 5. Connect the game

**Live CS:S, Final preview and movie export require the 64-bit Windows version of Counter-Strike: Source** (Steam App 240).

Launch CS:S once, close the game and leave Steam running. Capture requires Windows 10 version 1909 or later, the x64 Visual C++ runtime and a Direct3D 11.3 adapter supporting feature level 12_0.

Choose **Live CS:S** to check the shot with game graphics. Studio installs the replay camera and the required maps. Wait for **Live SVR** before judging the image. You can also go straight to **Final preview**.

### 6. Review and export

1. In **SVR settings → Video & audio**, keep H.264 4:2:0 and 120 fps for this example. If you change anything, choose **Save settings** and save your project again in **Editor**.
2. Select the duplicate. Choose **Final preview → Render preview**. Check that preflight reports one second and 120 frames.
3. After encoding, use **Frame** to inspect frames **0 through 119**. At frame 60, the source is near tick 320. The frame counter includes the holds.
4. Choose **Render clip** and an unused name such as `pink-ambulance.mp4`. Studio can reuse the reviewed movie byte for byte while the cut, source and render settings remain unchanged. Choose **Open movie** to play it.

For a direct export, skip Final preview and choose **Render clip → filename → Render now**.

![Encoded review showing Frame 60 and source Tick 320, the Ember HUD and the selected cut](docs/images/review.png)

## Customize the HUD

Choose the movie theme under **Defaults → TrickSurf HUD**. A theme chosen in **Editor → Theme & HUD** applies only to the selected cut. Try switching the movie theme while [Five custom cuts](examples/custom.txt) is open. Row 5 inherits the change and the first four rows keep their own themes.

![The same shot rendered in Glacier and Mono on the top row, Ember and Classic on the bottom row](docs/images/themes.jpg)

| Glacier | Mono | Ember | Classic |
| --- | --- | --- | --- |
| Ice blue with a glass keypad. The default. | White text with open keys. | Amber highlights and compact credits. | Mint accents and graphite tiles. |

Open **Theme & HUD → Design HUD & presets**. Drag the credit, speed and keys, or enter their positions and sizes. Turn on **Safe area** to check the edges. **Show before** compares the old and new layouts. Choose **Apply** to change only the settings you edited across the selection. **Save preset** stores the complete look for reuse.

![Ember HUD designer with a larger credit and keypad, safe-area guides and individual visibility, position, size and color controls](docs/images/hud.png)

For clean footage, set **Show credit**, **Show speed** and **Show keys** to **Hide**. For a custom color, enter a hex accent such as `#A6FFBD`. The [customization guide](docs/GUIDE.md#customization) explains how clip colors, presets and file defaults interact.

## Animate the camera

Open **Home → Example / Camera and timing project**. The [example project](examples/first-edit.svrproject) opens on the **Freeze** marker at tick 339. It contains three enabled cuts totaling **323 frames at 120 fps** and a disabled repeat.

| Cut 1 · Speed ramp | Cut 2 · Camera height |
| --- | --- |
| ![Speed track rising from 0.5 to 1 to 2](docs/images/curves.png) | ![Cinematic Camera Z rising to 18 units at tick 339 and returning to zero](docs/images/camera.png) |

1. Select cut 1 and open **Playback → Camera, speed & freezes**. In **Speed · multiplier**, inspect 0.5× at tick 300, 1× at 330 and 2× at 369.
2. Switch to **Field of view**. The lens moves from 85° to 65° and back. **Freeze frame** holds the scene at tick 339 for 300 ms. Fades continue during a freeze.
3. Select cut 2. In **Cinematic offsets**, inspect **Camera Z** and **Camera yaw**. The view rises 18 map units and turns 17° at tick 339 before returning to the recorded path.
4. To change a move, select the track, enter a tick and value, and click **Set point**. A point at the same tick replaces the old value. Choose **Apply to clip** and check the entire move in Live CS:S for walls or clipped geometry.

A keyed speed or field of view takes precedence over its constant value. **Clear track** restores the corresponding Playback field.

## Use your own replays

| Starting point | What to do |
| --- | --- |
| A trick.surf link | Choose **Browse TrickSurf**, paste `https://trick.surf/maps/tsurf_concretejungle/tricks/fish` and click **Find replays**. Select the records you want and choose **Download & preview**. |
| Local replay files | Choose **+ Local replay**. For files without map metadata, enter the exact BSP stem, such as `tsurf_shimmer_b01`. Import one map at a time. Plain and gzip files are supported. |
| Previously downloaded runs | In **Downloads**, search by trick, player or map. Star favorites, find duplicates or select several and click **Add to editor**. |
| A project or playlist | Use **Ctrl+O** to open it. **File → Append project or playlist** adds its cuts while keeping the current movie settings. |

The 15-map [example playlist](examples/playlist.txt) includes 14 credited public recordings and one scripted Grid demonstration. The [map catalog](docs/MAPS.md) lists exact BSP names and authors.

### Write a playlist

Save the following as `examples/my-cuts.txt` in UTF-8. Paths are relative to the playlist. Each line describes a separate cut, so the same file can appear more than once.

```text
tsurf_appreciation_b09|replays/appreciation/run.replay|hud_theme=glacier|fade_out_ms=0
tsurf_appreciation_b09|replays/appreciation/run.replay|start=300|end=339|speed=0.5|hold_in_ms=100|hold_out_ms=100|smooth=0|fov=75|hud_theme=ember|fade_in_ms=0|fade_out_ms=0
tsurf_compact_b04|replays/compact/run.replay|speed=1.25|hud_theme=mono|accent=#A6FFBD|fade_in_ms=0
```

A playlist value overrides the matching `run.replay.ini` beside a recording. A blank editor field inherits the file setting. Enter `auto` to skip that file setting. **Update file defaults** changes the sidecar for every use that inherits it, including other projects. For a single shot, edit just its playlist row.

Use **File → Export enabled playlist** to write a text playlist from Studio. Keep the `.svrproject` for markers, disabled shots and movie settings. See the [per-clip reference](docs/RENDERING.md#per-clip-settings-reference) for every option.

## Choose render settings

![SVR Video and audio settings showing the H.264 encoder, supersampled 1080p, 120 fps and eight motion samples](docs/images/output.png)

| Goal | Settings |
| --- | --- |
| Check a cut quickly | 720p, 60 fps, one sample. One sample disables motion blur. |
| Use the shipped TrickSurf profile | Supersampled 1080p, 120 fps, eight samples, 0.32 exposure, 240 ms fades, H.264 4:2:0, CRF 13, fast preset. |
| Preserve fine color detail | H.264 4:4:4 MP4. Try [arrows-444.ini](examples/arrows-444.ini) for all-keyframe video, classic arrows and green speed digits. |
| Edit in another application | DNxHR 4:2:2 MOV in LB, SQ or HQ. Try [editing-dnxhr.ini](examples/editing-dnxhr.ini) for SQ with a keypad. |

Load either example through **SVR settings → Import INI**. Both examples use 720p60 and stereo AAC. The shipped profile is silent. **AAC stereo** captures sound produced by the game during rendering. Studio’s frame viewer is silent, so use **Open movie** to check the audio.

Supersampling downsizes a 1440p scene to 1080p and requires at least two samples. Under **Capture**, a fixed **HDR scale** can help keep lighting consistent. Try 50% against Auto before committing to a long batch.

## Render a playlist or a batch

Drag rows to reorder them. The **On** checkboxes determine what plays and renders. Search only filters the view. Choose **Render playlist** for a single movie in playlist order or **Batch** for more options.

| Output mode | Result with [Five custom cuts](examples/custom.txt) |
| --- | --- |
| Joined playlist | One movie with all five cuts, including the repeats. |
| Separate clips | Five movies. Use `{index:03d} - {trick} - {player}.mp4` to keep repeated names distinct. |
| Group by map | Two movies. Appreciation contains cuts 1, 2, 4 and 5. Compact contains cut 3. |

![Group by map preflight showing two MP4s, the contributing clip numbers and a total of 2,862 frames](docs/images/batch.png)

Preflight checks files, maps, settings, output names and available space. Choose **Render now** or **Add to queue → Render queue → Run queued**. Completed files remain in place if you stop. **Retry selected** rechecks an interrupted job and restarts the unfinished movie from its first frame.

## Keyboard shortcuts

Click the timeline before using editing shortcuts. When a button or checkbox has keyboard focus, Space activates that control.

| Keys | Action |
| --- | --- |
| Space · Left / Right · Shift + Left / Right | Play or pause · Step one tick · Step ten ticks |
| I / O | Set the first and last tick |
| M | Add or rename a marker. Use **Go to** to revisit it. |
| Scroll · Shift + drag | Zoom the graph · Pan the graph |
| Ctrl+Z / Ctrl+Shift+Z | Undo / redo |
| Ctrl+O · Ctrl+S · Ctrl+Shift+S | Open · Save · Save a copy |
| F11 / Esc · F1 | Enter or leave full screen · Open help for the current page |

## Troubleshooting

| Symptom | First check |
| --- | --- |
| The map stays in Sketch or Route | Select **Textured**, hover over the status and check OpenGL 3.3. In **Setup & logs → Offline assets**, expect **15 of 15 cached**. Click **Verify**. |
| The cache was cleared or damaged | Close Studio and restore `editor-data/offline/` from the matching app archive. **Prepare all maps** and **Rebuild** use installed game files and may download BSPSource. |
| A cut is black at its edges | Check the cut’s fades. Turn off **Fades** while trimming in Live CS:S to see the endpoints without changing the export. |
| A project cannot find its recordings | Choose **File → Relink missing recordings**. For an interrupted edit, use **Setup & logs → Recover draft** and save a new copy. |
| Export fails before capture | Start Steam, close other CS:S sessions and resolve the reported map or filename conflicts. Try windowed capture by disabling **Headless**. Check the session under **Setup & logs**. |

## Reference and development

- [Full guide](docs/GUIDE.md) · [Map names and authors](docs/MAPS.md) · [Rendering and command line](docs/RENDERING.md)
- [Download multiple trick links](docs/GUIDE.md#download-a-batch) using the supplied [URL list](examples/trick-links.txt)
- [Build and package](docs/BUILD.md) · [Repository map](docs/REPOSITORY.md) · [Verification results](docs/VERIFICATION.md) · [Windows UI review](docs/UI-REVIEW.md)
- [Experimental Blender comparison](docs/BUILD.md#offline-preview-and-blender-comparison) runs from source. Studio uses CS:S for live review and final export.

TrickSurf Studio 49 preview builds on [Source Video Render v48](https://github.com/crashfort/SourceDemoRender/tree/48) by Crashfort. [Credits and third-party notices](THIRD_PARTY.md)
