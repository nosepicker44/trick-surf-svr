# TrickSurf SVR · Replay to MP4

## Start

**New here?** Follow [Two runs, one movie](#tutorial) to install Studio, download replays and render a playlist. For a shorter exercise, [tour all 15 maps and make a one-second movie](#first-render) with the bundled replays.

### Windows

1. Extract the **entire Windows ZIP** to a short, writable path such as `C:\TrickSurf`. Keep the launcher, DLLs, `data`, `maps`, `examples`, `tricksurf`, `docs` and `editor-runtime` together. The release includes Python, Qt and the video decoder.
2. For offline editing, keep the bundled `editor-data/offline/` folder in place. For live viewing and export, install **Counter-Strike: Source** in Steam (App 240). Launch the 64-bit game once, close it and leave Steam running. Capture requires Windows 10 version 1909 or later, the x64 Visual C++ runtime and a Direct3D 11.3 adapter with feature level 12_0.
3. Double-click **Edit-Replays.exe**. On first launch, choose **Start offline** or **Connect Live CS:S**. Home shows recent files, two example playlists and a project with keyframes. **Help & Tutorials** or **F1** opens this guide alongside the editor.

If the sidebar is hidden, **Pages** opens the same sections and the guide. In the editor, choose **Hide playlist** for more room to scrub. Short windows show one pane at a time. Choose **Show playlist** to select a different run and **Show preview** to return to the timeline.

### Choose a startup mode

**Setup & logs** opens on the first launch. Each row checks a prerequisite, including the Steam library, Windows game, build ID, ClientVersion, camera, map archives, renderer files, graphics device and writable output folder. Hover over a row for details. **Check again** refreshes the results.

- Choose **Start offline** to trim, arrange clips and save projects. The app includes the [prepared assets](#offline-assets) for all 15 maps. You can preview the tour even if the Steam or CS:S checks fail.
- Choose **Connect Live CS:S** to install the replay camera and required maps, then load the current shot. This also turns on automatic startup for future opens. Keep Steam running and close other CS:S sessions first.
- **Defaults → Start Live CS:S on open** changes that preference. **Stop CS:S** keeps the current project offline across clip and map changes. Reconnect with **Live CS:S**, or open another project to use the saved preference again.

A green check for the renderer confirms prerequisites. Try a short export to test the complete game and encoder path.

Check **Current session** on Home for the movie’s HUD theme, size and frame rate. The shipped **TrickSurf profile** starts with **Glacier**, credits, speed and a keypad. It exports silent H.264 at 1080p120. Saved preferences and projects can change these settings.

![Home with recent files and bundled projects](images/home.png)

## First render

**Explore the tour.** On **Home**, click **Open map tour** or choose **Example / All 15 TrickSurf maps** under Recent files. This opens [examples/playlist.txt](../examples/playlist.txt), with one timed recording per map in catalog order. The full tour runs for about 2 minutes 32 seconds. Click **Play all** to follow the route through the maps. Choose **Start offline** at setup to explore without launching the game. The examples need no TrickSurf download.

Fourteen runs include their original trick and player credits. The first row follows your movie theme. Buck-Wild, Compact and Concrete Jungle demonstrate Mono, Ember and Classic overrides. Row 6, *Grid · Bonus ramp*, is a scripted offline CS:S demonstration. All 17 Grid leaderboards were empty when the tour was assembled.

**Make a one-second movie.** The [five-cut playlist](../examples/custom.txt) shows how to use a recording more than once. Different cuts can have their own endpoints, speed, camera and theme.

1. On **Home**, choose **Example / Five custom cuts**. The first two rows both use *Pink Ambulance* by **prog** on Appreciation. Select **row 2**. The first row keeps the timed run and the second isolates a short section.
2. Click **Live CS:S** if you started offline. Wait for **Live SVR**. The editor installs the replay camera and the Appreciation map. Drag on the speed graph and press **Space** to play the cut.
3. Check **Playback**. The first tick is **300**, the last is **339**, speed is **0.5×** and FOV is **75°**. The 40 ticks take 0.8 seconds at half speed. A 100 ms hold at each end brings the clip to **1.000 s**.
4. Open **Theme & HUD**. Switch from **Ember** to **Glacier** and check that the player credit stays **prog**. Scrub to see the new HUD in the live image.
5. Choose **Render clip**, select an existing folder and enter a new name such as `first-turn.mp4`. Check the preflight summary and choose **Render now**. Watch the footer, then choose **Open movie**. At the default 120 fps, this cut has **120 frames**.

![Pink Ambulance in the Playback inspector with the one-second timeline and two holds](images/trim.png)

**Join several maps.** Return to **Example / All 15 TrickSurf maps** and choose **Render playlist**. Each enabled row contributes one cut in the listed order. To try a smaller batch, uncheck entries in the **On** column. Filtering the table alone leaves the render order and selection intact. Check the total frames and duration in preflight and choose a new filename.

**Try a project.** Open **Home → Example / Camera and timing project** or [examples/first-edit.svrproject](../examples/first-edit.svrproject). Choose **Zoom to cut** and go to the **Freeze** marker at tick **339** on Appreciation. The second cut raises the camera over the same section. The third switches to Compact. The last entry is disabled. The three enabled cuts total **323 frames** at 120 fps. Save your own copy with **Ctrl+Shift+S**.

## Tutorial

**Two runs, one movie** takes you from the Windows ZIP to a single MP4 with two credited runs on different maps. This 2:40 tutorial is silent. All instructions appear on screen. You can also read the [English captions](../docs/TrickSurf-SVR-Tutorial.en.vtt).

**To follow along offline**, press **Ctrl+O** in Studio and open [examples/double-run.svrproject](../examples/double-run.svrproject). Save a copy with **Ctrl+Shift+S**. Both replays are included, in the finished order, so you can skip to **Preview and save**. The project also works if the online leaderboards change.

| Time | Chapter | Follow along |
| --- | --- | --- |
| 0:00 | Two runs, one movie | See how *Bingo* and *Pink Ambulance* will fit together in one movie. |
| 0:06 | Get the Windows ZIP | On the GitHub release page, expand **Assets** and download `SourceDemoRender-TrickSurf-win64.zip`. |
| 0:14 | Extract and launch | Right-click the ZIP, choose **Extract All** and use a writable folder such as `C:\TrickSurf`. Double-click **Edit-Replays.exe** in the extracted folder. |
| 0:24 | Start offline | Choose **Start offline** to keep CS:S closed while editing. From a fresh session, go straight to **Home → Browse TrickSurf**. Browsing and downloading require an internet connection. |
| 0:34 | Find a trick link | Paste `https://trick.surf/maps/tsurf_appreciation/tricks/pink-ambulance` into the link field. Click **Find replays**. |
| 0:45 | Download Pink Ambulance | Select the run by **prog** and choose **Download & preview**. Check that the first row shows *Pink Ambulance* on Appreciation. |
| 0:56 | Browse by map | Click **Browse TrickSurf** again. Choose `tsurf_compact` in the map list, type `Bingo` in the trick filter and click the matching trick. |
| 1:07 | Add Bingo | Select the run by **c** and choose **Download & preview**. Studio appends *Bingo* as row 2. |
| 1:16 | Order and style the clips | Select *Bingo* and click **↑** below the playlist. Choose **Theme & HUD → Ember** for this clip. Leave *Pink Ambulance* in Glacier and check **On** for both rows. |
| 1:31 | Preview and save | Choose **Play all** to check the order. Click **Save** and name the project `Double Run.svrproject`. Keep the recordings and their `record.json` files together. |
| 1:44 | Prepare CS:S and video settings | Launch Windows x64 CS:S once, close the game and leave Steam running. In **SVR settings → Video & audio**, check H.264, supersampled 1080p and 120 fps. Choose **Save settings** if you changed anything. |
| 1:57 | Render playlist | Return to **Editor → Render playlist**. Choose an unused filename such as `Double Run.mp4`. Keep **Joined playlist**, check that both clips appear in the right order and click **Render now**. |
| 2:12 | Check the render queue | Follow the progress in Studio. In **Render queue**, select the job when it shows **Complete** and click **Open movie**. |
| 2:24 | Watch Double Run | Look for *Bingo* by **c** on Compact with the Ember HUD, followed by *Pink Ambulance* by **prog** on Appreciation with Glacier. |

**Check your result.** With the bundled project, preflight shows **1 MP4**, **1,401 frames** and **0:11.675** at 120 fps. The tutorial plays at 60 fps and shortens the wait for rendering. Studio leaves out the time spent loading the second map.

## Downloads

### Get a run from TrickSurf

1. Choose **Browse TrickSurf**, pick a map and filter the trick list. Alternatively, paste a trick page link such as `https://trick.surf/maps/tsurf_concretejungle/tricks/fish` and choose **Find replays**.
2. Select a time or speed record by player, rank, style and repetition. Use Ctrl-click or Shift-click for several rows. **Select all** queues every distinct recording shown.
3. Choose **Download & preview**. The first batch replaces the untouched starter example. Later batches append to the queue. The first new clip opens with its map and credits.

### Reopen a download

**Downloads** searches local recordings by trick, player, map and run details. Click a column to sort by time, rank, entry speed, style, repetition or download date. For a recording shared by both leaderboards, values appear in time / speed order. Identical values appear once. A dash marks missing data. Click the star for a favorite. **Duplicates** finds matching decompressed recordings, including plain and gzip copies. It never removes files.

Double-click a row or select several and choose **Add to editor**. **Rescan files** reads disk in the background. **Refresh selected** checks the current online leaderboards for those files and fills in missing metadata on older downloads if the run still matches. In the browser, **Refresh runs** checks the displayed leaderboard. Both refresh commands respect the shared cooldown. **Open folder** opens the library. Keep each `record.json` beside its replay in `tricksurf-downloads/replays/` to preserve the map, title, surfer and checksum.

**File → Append last download** appends the last complete `tricksurf-downloads/editor.txt` batch, falling back to `playlist.txt`. **Stop download** finishes the current file. The downloader checks every row and repairs damaged cached files on a successful download. An empty or failed batch preserves the last complete playlist. A partial batch with playable files goes to `editor.partial.txt`. Save your own cuts under a separate name before downloading again.

### API traffic

Online browsing, leaderboard refresh and downloading use the TrickSurf API. The browser footer counts network attempts and cached lookups. Filtering loaded data, Help, local files, scrubbing and rendering make **zero TrickSurf requests**.

The editor and command-line downloader share a per-user SQLite cache. Request starts are spaced at least three seconds apart, including retries. Map and trick metadata last one hour and leaderboard results last one minute. Verified replay downloads are reused. The cache lives in `tricksurf-svr/api.sqlite3` under Windows Local AppData.

A 401, 403 or 429 stops the batch. Wait for the indicated cooldown. The downloader honors a server retry delay and otherwise pauses for ten minutes on those three responses. Transient connection errors and 502, 503 or 504 responses without a delay can trigger up to two spaced retries. Other applications and accounts have separate traffic.

## Editing

### Open your own recording

Use **Open replay** on Home or **+ Local replay** in Editor for plain or gzip recordings. Check **BSP** above Playback. Enter the installed map filename without `.bsp`, including its version, for example `tsurf_shimmer_b01`. Select several files to import them together. Studio asks for one map for all recordings without matching metadata. Leave the answer blank for an unresolved draft, then use **Edit selected → Assign map** before rendering. Import different maps in separate groups. **Replace** keeps the selected cut’s settings.

**File → Open project or playlist** accepts a Studio project or a UTF-8 text playlist. You can also drop a project on the launcher. On first use, choose a startup mode to continue at the saved tick. **Append project or playlist** adds its cuts to the current project, keeping the current movie settings. The editor prompts before discarding unsaved edits. **Continue editing** returns from Home to your current queue.

### Offline assets

The Windows app includes a prepared cache under `editor-data/offline/` (about 1.2 GiB). Open **Setup & logs → Offline assets…** to see the 15 cached maps. **Verify** checks them locally. Optional missing textures are listed separately and do not block the tour. You can preview the maps without an internet connection, Steam, CS:S or BSPSource.

**Clear cache** removes the bundled preview files and keeps your projects, recordings and preferences. To restore a cleared or damaged cache offline, close Studio and extract just `editor-data/offline/` from the matching app archive into your app folder.

For a source checkout or a local refresh, **Prepare all maps** fills missing caches and **Rebuild** replaces existing copies. Both use the original maps and installed CS:S game archives. The first preparation downloads the checksum-pinned BSPSource 1.4.8 runtime from GitHub if needed. A **Partial** row means some required files were unavailable. Restore the bundled cache or check the installed game files and rebuild.

### Preview modes

The selector above the timeline controls the offline camera. Studio hides it during Live CS:S and encoded review, then restores your choice. **Textured** reads prepared maps first. Without a cache it reads the bundled or installed BSP and any available game content directly. Opening a replay never downloads a tool. **Sketch** draws lightweight geometry and **Route** shows the path from above. Studio falls back to the sketch while loading, on unsupported maps or without desktop OpenGL 3.3. Hover over the preview status for details. If no BSP is available, the route still works.

The textured view draws baked map lighting, displacements, skyboxes, decals and models. Moving scenery stays at its authored position. Water, reflections, exposure and the HUD can differ from the game. Use **Live CS:S** or **Final preview** to check the result before exporting. Both options and movie exports still require CS:S.

### See the game while scrubbing

The offline view stays available while the game starts. **Live SVR** means CS:S is supplying the scene and SVR is drawing the HUD, motion samples and fades. Large jumps can take a moment to refresh props. Fast dragging prioritizes the newest position. **Final preview** is optional.

The initial view can land past a black opening fade. **Play** still starts at the beginning until you seek. Turn **Fades** off to see through dark endpoints while trimming. The exported fades stay intact. Scrubbing outside your cut shows the source pose without transitions.

![Offline editor showing End Credits by Mason on Shimmer and its input timeline](images/editor.png)

### Cut on the speed graph

The timeline always plots horizontal speed (**XY speed**), even if the HUD shows vertical speed. The other tracks show key presses, the physical crouch hull and the original timed interval. Hover to read a tick and its inputs. The white line marks the playhead and the highlighted span is the cut. Each source tick lasts 10 ms. Both endpoints count. Moving one past the other brings the markers together.

| Action | Control |
| --- | --- |
| Zoom around the pointer | Scroll the wheel. Use **Fit** for the full recording or **Zoom to cut** for the selected interval. |
| Pan | Middle drag, Shift + drag or Shift + wheel |
| Trim | Drag the handles at the ends of the highlighted span. **Snap** attracts them to nearby markers, original boundaries and changes in keys or crouch. |
| Name a jump or turn | Press **M** or double-click a tick. Clear the name to remove the marker. **Go to** opens a list. |
| Inspect in slow motion | Choose **0.25×** beside the transport. The preview rate leaves export timing unchanged. |
| Undo or redo project edits | Ctrl+Z or Ctrl+Shift+Z |
| Enlarge the preview | **Full screen** or F11. Esc returns. Toggle **Inspector** to hide the right panel. |
| Seek anywhere, even outside the cut | Drag the graph or enter a number in **Tick** |
| Step one tick | **−1**, **+1**, Left or Right |
| Step ten ticks | Shift + Left or Right |
| Mark an endpoint | **I** for Set in, **O** for Set out |
| Play or pause | **Space**, **Play** or click the scene |
| Repeat the selected interval | **Loop** |
| Restore the recorded run or include every row | **Timed** or **Full** |
| Inspect the path from above | **Route** in the preview selector |
| Open help for the current page | **F1** |

Click the timeline to focus the preview before using editing shortcuts. Space activates a focused checkbox or button. Arrow keys on a tab bar switch tabs. In **Live SVR**, pausing and choosing a source tick requests that exact pose and its buttons. Playback and **Frame** review use the last shutter sample of each scheduled output frame. The displayed tick can differ from the tick nearest the start of the frame.

### Arrange a playlist

Drag the divider above **Playlist** to resize it. The ↕ button expands the table. Thumbnails use the map sketch or a miniature route. The summary counts scheduled frames, duration and map changes for enabled cuts in joined order. The Status column flags invalid clips. Preflight checks the entire export, including the actual game installation.

- Search by trick, surfer, map, file or settings. Search only filters the view. The **On** checkboxes determine what plays and renders. If the active clip is hidden, the inspector marks it **Hidden** and the single-clip render button shows its number. Clear the search to see that row again.
- Ctrl-click or Shift-click rows. Drag a selection to insert it as a block, use the arrow buttons, or choose **Duplicate** to make independent copies. **Edit selected** can set speed, assign a map, apply a HUD preset or enable and disable a group.
- **Copy settings** copies the current occurrence’s overrides. **Paste settings** merges them into selected cuts. Check the endpoints when pasting between recordings.
- **Play all** follows enabled entries in playlist order. **Loop** repeats the playlist. Live playback waits for the first game frame on the next map. Loads add no movie time.

### Save your edits

**Ctrl+S** saves a versioned `.svrproject`. **Ctrl+Shift+S** saves a copy. A dot in the title means edits are unsaved. The project holds relative paths where possible, per-occurrence maps, overrides, markers, disabled cuts, movie settings and the last saved selection and tick. Keep recordings and sidecars with the project when moving it. Missing files and invalid cuts are allowed in a draft.

Studio writes an autosave within about four seconds of an edit to `editor-data/recovery/`. After an interruption choose **Recover draft** on Setup or the File menu, or **Recover unsaved project** on Home. The copy opens offline. Save it under a new name. If files moved, use **File → Relink missing recordings**. Locate a file or match filenames in a folder, review the proposed paths and choose **Apply links**. Every occurrence keeps its own cuts and map.

| Command | What it changes |
| --- | --- |
| **File → Export enabled playlist** | Writes a UTF-8 `.txt` playlist for SVR. Keep the project for disabled entries, markers, editing position and movie settings. |
| **Export overrides** | Writes a separate `.ini` containing the active occurrence’s explicit settings. **Import .ini** merges those keys into selected cuts. |
| **Update file defaults** | Lists other inheriting cuts, backs up an existing `.replay.ini` and merges the active overrides into the file. Other projects can inherit these changes. Restore the backup to undo an external file change. |
| **Clear overrides** | Returns the active occurrence to inheritance. A blank field inherits a file setting. Enter `auto` to use the underlying default, such as 1× speed. |

## Customization

Select the exact playlist entry first. You can use the same file twice with different settings.

**Playback** controls first and last tick, speed, look smoothing, field of view, holds and fades. Try 0.5× speed, a 75° field of view and a 250 ms hold at the end. Use 0% smoothing for recorded look angles. Each hold adds time. Fades fit inside the cut.

The same four theme buttons appear in **Defaults**, **SVR settings**, **Theme & HUD** and the HUD designer. Choose **Glacier** for ice blue and a glass keypad, **Mono** for white and open keys, **Ember** for amber and compact credits, or **Classic** for mint and graphite tiles.

- **For the movie**, choose a theme in **Defaults → TrickSurf HUD** or **SVR settings → Keys & credits** and click **Save settings**. Both pages control the same movie theme. Buttons, tabs and timeline handles in the editor follow that theme. A clip override changes the HUD for that cut and leaves the editor colors alone.
- **For one cut**, click a theme under **Theme & HUD**. Its highlighted button shows which theme the cut uses. In the **Theme** menu, **Inherit** follows the recording’s `.replay.ini` when present. **Auto** skips the file’s theme and uses the movie theme.
- **For a custom accent**, click the **Accent** swatch or enter a hex value such as `#A6FFBD`. The accent stays when you switch themes. Enter `auto` in **Accent** to use the theme color even if the recording has its own accent.

Try **Five custom cuts** with **Mono** as the movie theme. Compare the first two Appreciation rows in Glacier and Ember. Row 3 shows *Bingo* by **c** on Compact at 1.25× speed with Mono and a custom accent. Row 4 returns to Appreciation in Classic with the keys hidden. Row 5 inherits the movie theme. Switch the movie theme and watch just that last row change.

![TrickSurf HUD comparison in Glacier, Mono, Ember and Classic order](images/themes.jpg)

**Clean footage** — Set **Show credit**, **Show speed** and **Show keys** to **Hide** for one cut. Use [Defaults](#defaults) for the whole movie. Speed always reflects recorded movement, even during slow motion. Turning and strafing have separate indicators. The camera can remain crouched after Duck is released when a ramp blocks standing up.

### Design a HUD

1. Select one or more cuts and choose **Theme & HUD → Design HUD & presets**. Drag the credit, speed and keypad over the offline view or enter their horizontal and vertical positions. Use **Safe area** to check the edges.
2. Pick a theme, font, opacity and spacing. Each component’s **Color** overrides its usual color. **Auto** removes that override. Use **Show before** to compare the original and new layouts on the same shot.
3. **Apply** changes only the controls you edited for the current selection. Other settings keep their existing values or inheritance. **Reset layout** keeps your theme and visibility choices. **Save preset** stores the complete look. **Edit selected → Apply HUD preset** applies a saved look directly. The trick and surfer still come from each clip. Local presets live in `editor-data/hud-presets.json`.
4. Check the result in **Live SVR** or **Final preview**. The designer estimates the layout. Font metrics, theme effects and the map image can differ in CS:S.

![HUD designer with separate credit, speed and keypad controls](images/hud.png)

### Animate a cut

Choose **Playback → Camera, speed & freezes**. Pick a track, choose a source tick on the graph or in the number box, enter a value and choose **Set point**. Adding another point at that tick replaces it. Check the new duration at the bottom, then choose **Apply to clip**.

- **Speed** ramps between multipliers. In the first Appreciation cut of **Camera and timing project**, inspect 0.5× at tick 300, 1× at 330 and 2× at 369. The movie time changes, while the source ticks stay in place.
- **Field of view** changes gradually between angles. Try 75° at the start and 95° at the end. Clear the track to use the constant Playback field again.
- **Freeze** holds a scene at the chosen tick for the specified milliseconds. Fades continue. An endpoint hold only holds the replay pose, so moving props can still animate.
- Keep **Replay camera** for the recorded path. **Cinematic** adds offsets to the recorded position in map coordinates and to the camera pitch and yaw. Check the entire move in Live CS:S. An offset can take the viewpoint through a wall.

![Speed ramp on the first example cut](images/curves.png)

In the second example cut, choose **Cinematic offsets → Camera Z**. The camera rises 18 units at tick 339 and returns to its original height by tick 369.

![Camera Z track for the second Appreciation cut](images/camera.png)

## Defaults

The two settings pages share the theme, credit visibility, speed visibility and source, key visibility and key size. A change to one of these controls appears on both pages. Choose **Save settings** or press **Ctrl+S** to apply the current page, including shared controls. A dot on the other page means it still has unsaved edits. Project Undo and Redo preserve unapplied settings. **Restore TrickSurf defaults** fills that page with the loaded TrickSurf profile and resets the page’s local preferences. Choose **Save settings** to apply the reset. If you changed an INI on disk, use **SVR settings → Reload INIs** to read the latest values.

With a project open, return to **Editor** and save the project to keep its movie theme, HUD settings, size, sampling and encoding choices. Those settings travel in the `.svrproject`. A plain `.txt` playlist carries the cuts and their overrides, so its movie defaults come from the installation where you render it.

Without an open project, **Save settings** remembers movie overrides for future sessions on this installation. Startup, looping, headless mode, the output folder and review behavior always stay local. Studio stores preferences and up to eight recent paths in `editor-data/preferences.json`.

| Where to change it | What it affects |
| --- | --- |
| **Defaults → New replays** | Automatic live startup, initial speed, smoothing, FOV, timed or full recording and looping. Existing playlist cuts keep their settings. A matching replay INI supplies its own defaults. |
| **Defaults → TrickSurf HUD** | Theme, credit, speed and key visibility, key size and velocity mode for entries without overrides. Choose **xy** for horizontal, **xyz** for 3D or **z** for vertical speed. |
| **Editor → Playback / Theme & HUD** | The selected occurrence. A playlist override wins over that recording’s INI. |
| **SVR settings** | Video and sound, speed typography, input colors and layout, capture options and [SVR configuration files](#svr-settings). |

## Rendering

### SVR settings

Use **Ctrl+F** to find a setting by its label or INI key. Try `video_fps`, `velo_font_weight` or `input_align`. Hover over a control to see its SVR name. A dot on **Save settings** means the controls have unapplied changes. **View profile** shows the INI values that would be used, including those changes.

| Tab | What to set |
| --- | --- |
| **Video & audio** | Encoder, resolution, frame rate, quality, sampling, fades and optional AAC game sound. Choose a preset or type a frame rate from 1 to 1,000 and a sample count from 1 to 32. |
| **Speed HUD** | Choose TrickSurf or Classic digits, horizontal, 3D or vertical speed, display position, anchor, font family, size, weight, slant and colors. Pick either a border or a shadow. Zero updates per second follows the movie frame rate. A lower rate holds the speed number between updates. |
| **Keys & credits** | Choose a theme, credit visibility, keypad or arrows, key size, position and pressed and released colors. **Auto** follows the theme or clip accent. Click a swatch or type four values from 0 to 255 for red, green, blue and opacity. |
| **Capture** | Choose HDR scale, headless rendering, output folder and review behavior. Open the CS:S launch profile or your start and end commands. |

If a pressed key keeps the same color after a theme change, check the **Keys** color in the HUD designer first, then the cut’s **Accent**, then **Pressed · RGBA** in **Keys & credits**. The first explicit color wins. Set all three to **Auto** to follow the theme.

For position, **−100** is left or top, **0** is centered and **100** is right or bottom. The HUD sketch shows example inputs. Check your own recording in Live CS:S for actual fonts and spacing. Install the font in Windows so CS:S can use it. Individual cut settings can override the movie defaults.

![SVR settings showing speed typography, colors and a HUD sketch with arrows](images/settings.png)

### Load or save an SVR profile

1. **Reload INIs** rereads `data/profiles/default.ini` and then `data/profiles/tricksurf.ini`. The second file wins where both set a value. The game INI can supply a resolution. Use **INI warnings** to see any file issues.
2. **Import INI** fills the matching controls from another movie profile. **Export INI** writes a separate profile. Studio includes resolution and HDR scale as comments that standalone SVR ignores. Recording-specific `.replay.ini` files use **Import .ini** in the cut inspector.
3. **Save settings** applies the controls. With a project open, save the project in the editor to keep its movie settings. Otherwise Studio remembers local overrides in `editor-data/preferences.json`. The installed profiles stay intact.
4. To edit the installation, open **INI & CFG files**. It opens **TrickSurf profile** first. **SVR base profile** is shared with conventional demos. Use **Ctrl+F** to search. **Use current controls** fills the local `tricksurf.ini` buffer from the form. Review the changes and choose **Save file** to confirm. Studio keeps a uniquely named `.bak` copy of an existing file and refuses to replace a file changed by another editor. **Reload INIs** brings the new values back into the form.

If `tricksurf.ini` is missing, unreadable or has no recognized settings, Studio warns you and uses built-in TrickSurf defaults for offline editing. Restore the file from a backup or the matching release before rendering.

**Load backup** opens a previous copy for review. Choose **Save file** to restore it and keep a backup of the version you are replacing. **Reload file** cancels those edits after confirmation.

Try the two supplied profiles from **Import INI → examples**. `arrows-444.ini` uses classic arrows, bright green speed digits and all-keyframe H.264 4:4:4. `editing-dnxhr.ini` uses a keypad and DNxHR SQ. Both render at 720p60 with stereo AAC. Choose **Reload INIs** to return to installed values.

### Game launch and commands

In **Capture**, **Launch settings** opens `data/games/cstrike_steam.ini`. Use `steam_path` relative to `steamapps` or `other_path` with an absolute Windows path. Retain `-game cstrike`. Studio supplies the window size and sound flags in its session copy. The CS:GO and TF2 profiles apply only to the conventional launcher.

**Start commands** and **End commands** open `data/cfg/svr_movie_start_user.cfg` and `svr_movie_end_user.cfg`. Choose an **SVR command** and click **Edit override** to select its current value in the user file or insert the shipped value. You can also type trusted console commands directly, one per line. Saving creates a missing user file. **View required commands** shows the read-only SVR commands that run first. A fixed HDR scale runs last at startup. These files stay on this computer and can affect other SVR sessions. After changing them, reconnect Live CS:S and run a fresh preflight for any queued exports.

### Choose an output

Under **SVR settings → Capture**, set an output folder or leave it blank to choose each time. In **Video & audio**, choose a format and click **Save settings**. Use a new filename in a writable folder.

| Encoder | File | Good for |
| --- | --- | --- |
| **H.264 · 4:2:0** | `.mp4` | Default for sharing. Use CRF and the x264 preset to set quality and encoding speed. |
| **H.264 · 4:4:4** | `.mp4` | Preserving color detail. Some players have limited 4:4:4 support. **All keyframes** makes seeking easier in either H.264 mode and increases file size. |
| **DNxHR · 4:2:2** | `.mov` | Editing in another video application. Select LB, SQ or HQ and allow more disk space. |

![TrickSurf movie output and motion settings for supersampled 1080p at 120 fps](images/output.png)

The shipped profile is silent. **AAC stereo** records sound produced by CS:S during capture. Replays contain movement and input data, so the game may sound different from the original run. The built-in frame viewer is silent. Use **Open movie** to listen in a media player.

| Goal | Resolution | Frame rate | Samples per frame |
| --- | --- | --- | --- |
| Fast draft | 720p | 60 fps | 1 |
| Full HD with sharp motion | 1080p | 120 fps | 1 |
| Shipped preset | 1080p · supersampled | 120 fps | 8 |

Supersampling reduces a 1440p scene to 1080p and needs at least two samples. One sample disables motion blur. **Exposure** controls the shutter interval. **Fade** sets both clip edges unless a cut overrides it. The defaults use exposure **0.32**, a **240 ms** fade, **CRF 13** and the **fast** x264 preset. A higher CRF saves space at the cost of detail. Faster presets generally make larger files.

**HDR scale** in **SVR settings → Capture** controls brightness on HDR maps. **Auto** keeps the game’s behavior. CS:S can adapt to the light at different rates during a scrub and a continuous export. Set a fixed percentage for more consistent lighting. Compare **50%** with **Auto** and check darker maps before starting a batch. This project setting applies to Live CS:S and movies. The game installation keeps its own configuration.

Frame rate, samples, exposure and fades update the live image. Changes to resolution, HDR scale, headless mode, fonts or HUD resources can restart a live game. Encoder quality applies on the next capture. Headless mode keeps the graphical client on a private Windows desktop. It still requires a GPU.

### Preflight and batch rendering

**Render clip** starts with one cut. **Render playlist** starts with the enabled queue in order. Both include unsaved edits. **Batch** lets you choose a folder and filename pattern in one step.

| Output | How the clips are arranged |
| --- | --- |
| **Joined playlist** | One movie in the original order, including repeated maps and cuts. |
| **Separate clips** | One movie per enabled occurrence. Try `{index:03d} - {trick} - {player}.mp4`. |
| **Group by map** | One movie per map in order of first appearance. **Five custom cuts** joins the four Appreciation cuts in order and writes Compact separately. |

Use `.mov` for DNxHR. The template can use `{index}`, `{map}`, `{trick}`, `{player}` and `{file}`. The index counts output files from one. For groups, the first cut supplies the name. Review the expanded filenames before exporting.

Switching output modes remembers each folder and filename while the dialog stays open. Clip numbers always refer to playlist rows, even when you render a single cut.

**Preflight** checks recordings, map availability, clip settings, the native frame schedule, output conflicts and the destination. Fix all reported issues. The summary shows free disk space, resolution, frame rate, samples, duration and total frames. Render time is an estimate from similar completed jobs. Allow room for the entire batch. Each new MP4 restarts frame rounding, so separate files can have a different total from one joined movie.

**Render now** starts the checked outputs. **Add to queue** saves them for later in **Render queue**. Keep Steam running and close other CS:S sessions before rendering. SVR installs the camera and required maps. Jobs run one at a time. The footer shows completed frames and the estimated time remaining. Map changes pause the counter.

**Stop** requests cancellation, including during **Finalizing MP4** or **Finalizing MOV**. **Stop queue** also pauses pending jobs. SVR publishes the final name only after encoding succeeds. Completed files stay in place. Choose **Open movie** to play a result or enable **Review exports** for a single cut.

![Preflight groups the five custom cuts into two MP4 files](images/batch.png)

### Resume after an interruption

Open **Render queue** to see completed, pending and interrupted jobs. **Run queued** continues pending outputs. **Retry selected** and **Retry failed** recheck the inputs and preserve existing movies. A matching completion record can recover a finished movie. An unfinished MP4 restarts from its first frame. If a recording, sidecar or its credits changed, add a fresh batch and review preflight again.

Queued jobs keep a snapshot of the cuts and settings. Keep their input files accessible. The history lives in `editor-data/render-queue.json`. Avoid running two copies of Studio from the same directory.

### Check the exact output

1. Choose **Final preview**, check the summary and click **Render preview** to close the live game and encode the current cut. Use this to inspect compression or precise frame timing. Moving map objects can differ between game sessions.
2. In encoded review, **Frame** above the picture selects a zero-based output frame, including holds and fades. **Tick** follows the original recording. The HUD is already in the video. During **Seeking**, the decoder prioritizes your latest selection.
3. **Render clip** copies the unchanged reviewed file byte for byte. The editor verifies a temporary copy before publishing it to a new filename. Changing the output folder, looping or review options keeps the review available. Changes to the cut, recording, metadata or movie settings can require another capture. A multi-clip playlist always gets its own render.
4. Choose **Exit review** or seek outside the cut to return to the source, then **Live CS:S** for game graphics. Save any preview you want to keep before making another. After closing the editor, old preview files in `editor-data/preview/` can be removed to free space.

![Reviewing the encoded frame with separate Tick and Frame controls](images/review.png)

## Advanced

### Write a playlist

Open `examples/playlist.txt` in a text editor. Each row pairs a BSP stem with a recording path relative to the playlist. Include the map’s version suffix, omit `.bsp` and leave spaces in paths unquoted. Add `|key=value` after the path to change one occurrence. Save the following as a new UTF-8 file named `examples/my-cuts.txt`.

```text
tsurf_appreciation_b09|replays/appreciation/run.replay
tsurf_appreciation_b09|replays/appreciation/run.replay|start=300|end=339|speed=0.5|hold_in_ms=100|hold_out_ms=100|smooth=0|fov=75|hud_theme=ember|fade_in_ms=0|fade_out_ms=0
tsurf_compact_b04|replays/compact/run.replay|speed=1.25|hud_theme=mono|accent=#A6FFBD|fade_in_ms=0
```

Open the file through **File → Open project or playlist**. Compare the timed run on Appreciation with the one-second replay of the turn, then watch the switch to Compact. Reorder the lines and reopen the playlist to see the cuts move.

Keep each `run.replay` with the `record.json` in its own folder so SVR can read the original credits. For reusable file defaults, put one `key=value` per line in `run.replay.ini` beside the recording. Omit section headers. See the [per-clip settings reference](RENDERING.md#per-clip-settings-reference) and [map names and credits](MAPS.md).

### Render from PowerShell

The native launcher requires installed BSPs. Before running the tour, install all 15 maps through an editor render or decompress the supplied `maps/*.bsp.bz2` files into `cstrike/custom/svr_tricksurf/maps/` in your CS:S installation. Keep the exact `.bsp` filenames. The camera installer below only registers the replay camera.

Run these commands from the extracted Windows folder with Steam running and CS:S closed. Adjust the game directory and choose an unused movie name.

```powershell
.\Install-TrickSurfCamera.ps1 -GameDirectory 'C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Source'
.\svr_launcher64.exe cstrike_steam.ini --playlist examples\playlist.txt --output tour.mp4 --theme mono
```

Use `--theme` after the output name for the launch default. A clip’s own theme still wins. The command-line profile is `data/profiles/tricksurf.ini`. Use `.mov` with `video_encoder=dnxhr` and `.mp4` with either H.264 encoder. Run `.\svr_launcher64.exe --help` for syntax.

### Download a batch

The optional downloader reads one trick page URL per line in UTF-8. Blank lines and comment lines starting with `#` are ignored. The example collects all distinct time and speed replays for two tricks. For a single run use **Browse TrickSurf** instead.

```powershell
.\editor-runtime\python.exe download_replays.py examples/trick-links.txt --output tricksurf-downloads
```

Add `--render tricks.mp4` on Windows to install required maps and the camera and render after a complete download. Open the resulting `tricksurf-downloads/playlist.txt` in the editor. A failed batch with playable entries saves `playlist.partial.txt` and leaves the previous complete list available.

## Troubleshooting

Open **Setup & logs** to see readiness checks and recent sessions. Select a session to inspect the version, effective profile and failure details. **Open logs** opens the session folders. The editor saves process output even if the game fails before its own log starts. Check for personal file paths before sharing diagnostics.

Close CS:S before using **Remove camera** to unregister the local replay camera. **Restore manifest** lets you select a backup of `sdkenginetools.txt`. Review any other engine tools registered since that backup. Studio backs up the current manifest before changing it.

| Symptom | What to try |
| --- | --- |
| Cannot open the editor | Extract the whole archive to a short writable path. Check the platform requirements under [Start](#start). Start **Edit-Replays.exe** from the extracted folder. |
| Stuck on Map sketch | Select **Textured**, hover over the status and check desktop OpenGL 3.3. Use **Setup & logs → Offline assets… → Verify**. Rebuild damaged maps. Other BSP versions use the sketch. |
| Missing map or conflicting build | Use the exact versioned stem. The editor checks `cstrike/maps/` and custom map folders. Back up conflicting files before resolving the path named in the error. Install custom maps with their supporting assets. |
| Black first or last frame | Toggle **Fades** in live view to inspect the pose. Change the cut’s fade values to alter the movie. |
| Wrong title or player | Restore the matching `record.json`, or enter the title and surfer in **Theme & HUD**. |
| A cut has no output frames | Extend its ticks, add a hold, reduce speed or raise the frame rate. |
| Download paused | Wait for the [API cooldown](#api-traffic). Saved files remain available through Downloads. |
| Render fails | Check the destination and free space. Check **Setup & logs**, including the process, game and encoder logs when available. Keep the launcher, camera and DLLs from the same release together. |
| Help or video won’t open | Open `START-HERE.html` directly in a browser. The written [tutorial](#tutorial) covers all 14 chapters. The MP4 ships with the app releases. |

When reporting a game update issue, include the Steam App 240 build ID and the separate ClientVersion from `cstrike/steam.inf`. The Studio 49 preview Proton capture checks used build **27426680** and client **11345315**.

**Credits** — Based on Crashfort’s Source Video Render v48. The tutorial features *Bingo* by **c** on Compact by owen608 and *Pink Ambulance* by **prog** on Appreciation by Lucy. See [third-party notices](../THIRD_PARTY.md) for component licenses.

### Linux x64

Windows x64 is the supported target. The optional developer launcher runs the Windows game through Proton Experimental. The native Linux game cannot load the replay camera.
