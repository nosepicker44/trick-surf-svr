# TrickSurf renderer verification history

This developer record preserves results for specific Steam builds. For current instructions, use the [offline guide](../START-HERE.html), [playlist reference](RENDERING.md) or [build and test procedure](BUILD.md). A documentation or packaging update alone does not repeat the game tests.

## Rendering path

1. The importer decodes plain or gzip recordings. It computes velocity and physical stance before applying file defaults and playlist overrides. The renderer checks each replay and BSP before capture.
2. SVR schedules cumulative frame boundaries for the ordered cuts. Its Source SDK camera samples the original 100 Hz recording, interpolates wrapped angles and cuts at teleports. Loading a map pauses the movie clock.
3. At each cut the compositor resets the HUD and resolves the credit. It takes velocity and showkeys from the same replay pose, keeps the encoder open across maps and publishes a staged MP4 only after finalization.
4. The editor uses a private mapped file for camera requests, progress, heartbeat and cancellation. Live mode composites up to 32 poses per exposure with the SVR shaders and native HUD. Separate sequence counters protect camera and pixel transfers. The command-line path needs no control file.
5. Final preview runs the regular movie path. The editor seeks by presentation timestamp and reuses the reviewed file for an unchanged single-clip export.

## Verification

- Compare raw masks and XY/XYZ speed against the TrickSurf client. The [public reference replay](https://api.trick.surf/replays/22f0196f0e2c4e27a150413ebd4270a0.replay) on [tsurf_concretejungle](https://api.trick.surf/maps/9) contains 1,449 samples. Its timed markers are 70 and 1,148. At 60 fps, one whole recording occupies 870 frames.
- Exercise plain/gzip input, incomplete gzip, extra columns, CRLF, a missing final newline, simultaneous inputs, a yaw wrap, a teleport, and repeated files.
- Check a three-entry, two-map movie for correct order, frame count, overlays, and clean cuts with and without motion blur. Verify interruption and missing-BSP behavior. Test ordinary demo velocity and the existing binary replay route independently.

## Textured offline tour · 17 December 2026

The test host used Linux, a GeForce RTX 3050 with 8 GiB, Windows x64 CS:S under Proton Experimental, Blender 4.5.18 LTS and SourceIO 6.1.0. [Reproduction steps](BUILD.md#offline-preview-and-blender-comparison)

### Offline coverage

All 15 catalog hashes verified. BSPSource 1.4.8 extracted the embedded files. The prepared caches totalled 1,282,150,042 bytes including BSPs and 6,657 asset files counted per map. Local game archives supplied 570 of those files. The test blocked network connections and game discovery. The textured preview loaded every map and resolved all active base textures, 1,057 static props, 143 initially visible dynamic models at fixed poses, 875 displacement surfaces, 46 overlays and 40 decals. There were 92,477 lightmapped faces. Four optional secondary texture references were unavailable. Machine’s absent invisible-water base texture belongs to a surface marked nodraw.

The 720p test measured drawing and readback across three passes of 21 poses on each map. Per-map median times ranged from 1.12 to 6.20 ms. The worst 95th percentile was 9.43 ms. Median CPU preparation took 268 ms and median GPU upload took 21 ms. These are viewport timings before UI composition, frame pacing and encoding. The desktop app also exercised fallback modes, rapid selection changes and cache verification. Linux and Windows private runtime checks both rendered Skyworld, Ski 2 and Appreciation with the cached assets. The Windows test used Wine on this GPU.

### Visual comparison

SVR captured a clean, silent 9,120-frame reference at 720p60 with two temporal samples, 0.32 exposure, no fades and no HUD. Studio and EEVEE each rendered 315 matching final-exposure views. Studio uses LDR baked lighting with fixed exposure trims for the catalog, approximate ambient and sunlight for props without valid vertex lighting, and simplified reflections and water. The shared mesh reader also loaded HDR samples on the six maps providing them.

| Measurement | Studio OpenGL | Blender EEVEE with baked scene |
| --- | ---: | ---: |
| Median center RGB mean absolute error across 315 views, channel range 0–255 | 6.94 | 7.47 |
| High-confidence correspondences from 560 reference corners in 45 frames | 464 | 452 |
| Correspondences within 2 pixels | 463 | 451 |

Unmatched corners are excluded from the precision counts. No confident matches were found in the dark Japan frame 6559. One Studio corner on Innovation and one EEVEE corner on Ski 2 were outside two pixels. Japan and Concrete Jungle showed the largest average brightness differences. The comparison uses the same tour used to set fixed exposure trims. It does not establish parity for arbitrary shots.

Direct SourceIO imports completed all 15 maps and all 315 EEVEE images. Fourteen maps logged shadow buffer capacity problems and three had skybox loading errors. Using Studio’s prepared lighting improved the result, but material blending, visibility, exposure, animated props and reflections still differ. SourceOps was reviewed as a model and VMF exporter. Neither add-on is required by the desktop app.

### Renderer decision

Three paired Skyworld captures used ticks 56–255, H.264 4:2:0 at 720p60, CRF 15, fast preset, no game audio, fades or HUD. Each movie decoded to exactly 120 frames. Timings include startup and publication. The trial used the final of two temporal poses, matching the active shutter interval at exposure 0.32.

| End-to-end seconds | Run 1 | Run 2 | Run 3 | Median |
| --- | ---: | ---: | ---: | ---: |
| CS:S through SVR | 10.78 | 9.69 | 9.99 | 9.99 |
| Blender with prepared lighting | 18.88 | 18.95 | 18.65 | 18.88 |

The timings cover this short shot on one host, before the final shader refinements. The EEVEE prototype took 1.89 times as long. It remains a source tool. Studio retains CS:S for live viewing, encoded review and export. A separate three-cut EEVEE smoke movie preserved a repeated occurrence and decoded to 90 frames with exact 60 fps timestamps.

The source checks also verified the 18,239-frame 120 fps tour schedule and the 323-frame editing project. Native capture smoke tests exercised exact and shutter-sampled live ticks, all 119 frames of a freeze fixture, byte-identical publication, cancellation during rendering and finalization, and a 1080p120 launch.

## Studio SVR settings · 17 December 2026 · App 240 build 27426680

The settings tests exercise every shipped movie profile key, file precedence, partial imports, sparse preferences, profile previews, launch paths, backups, explicit CFG editing, queue validation and the MP4 and MOV output paths. Editing tests use a temporary copy of the configuration.

On the isolated Windows x64 CS:S installation under Proton Experimental and Gamescope, a 720p60 two-map test produced 120 all-keyframe H.264 4:4:4 frames and a stereo AAC track. A DNxHR SQ MOV delivered 60 4:2:2 frames with AAC. The standard silent 4:2:0 job produced 60 frames. The playlist arrow path uses cached Direct2D geometry after a bitmap mask left the arrows invisible on Proton. A decoded frame showed the pressed and released arrows, Jump and Duck, and the colored speed readout. The conventional SVR arrow path still uses its bitmap. Run `tests/studio_smoke.py --profiles` as described in [the build guide](BUILD.md) to repeat the additional profile checks.

A real Qt queue reloaded independent snapshots and rendered 75 H.264 4:4:4 frames with stereo AAC at 75 fps, then 70 silent DNxHR LB frames at 100 fps. The logs confirmed both user CFGs ran. The test verified all configured INI and CFG files were byte-identical after capture. The stock and edited smoke cases produced 256 and 240 frames. Both conventional demo runs produced 120 frames at 720p60, with the audio run also decoding 45,056 samples. Eighteen seeks each matched sequential decoding in a 720p60 H.264 4:4:4 movie, a DNxHR SQ MOV and a 1080p120 stock H.264 movie. The packaged Windows UI was tested under Wine. Native Windows and the separate Studio integration remain unverified in this round.

## Studio 49 preview · 16–17 December 2026 · App 240 build 27426680

The desktop changes are one preview on SVR 48. Tests used the native Linux editor, an isolated copy of Windows x64 CS:S ClientVersion **11345315**, its own Proton Experimental prefix, Gamescope and a GeForce RTX 3050. The renderer changes were built with x64 MinGW-w64, alongside the existing SVR launcher, shared runtime, camera, FFmpeg and shaders. The [build guide](BUILD.md#6-verify-an-extracted-release) includes both real-game checks.

| Workflow | Result |
| --- | --- |
| Editing and recovery | All 70 Python tests, the original Qt walkthrough and `tests/editor_workflows.py` passed. They cover explicit map assignment, invalid drafts, backup and merge, undo/redo, relinking, autosave recovery, HUD presets, keyframes, queue retry and latest-seek behavior. |
| Long projects | A local test copied 18 downloaded replays into 1,200 separate paths with distinct overrides. The background scan completed in about a second, with no validation errors. Across two runs, project save took about 13 ms, undo 15 ms and queue reload 38–40 ms on this host. The 10 ms UI timer’s longest observed interval was 25–30 ms during the playlist check and 42–63 ms during library scanning. A separate regression blocks the validator during Save. These are observations from one machine. |
| Unexpected exit | Exited an isolated Qt process immediately after its four-second timer saved 1,200 cuts. A second process recovered the selected occurrence, tick, Unicode marker, HDR scale, repeated cuts and missing recording. Saving the rescue copy left the original four-cut project intact. |
| Downloads | Checked all rows of 18 existing recordings. Simulated a corrupt later row, bad caches, empty and partial batches, retries and server cooldowns. Replayed a saved leaderboard response against local files to check seven shared time and speed results. No live service requests were needed. |
| Capture timing | The two portable C++17 tests passed. The PowerShell smoke test on an extracted app decoded 256 frames at 1080p120 with map changes at 86 and 171. Its repeated-cut test produced 240 frames. Exact live requests returned ticks 50 and 49. Timed inspection at the freeze used the last shutter sample at about 49.873. |
| Timing precision | Compared 100,000 cumulative frame boundaries with exact rational sums. After correcting for the precision lost when subtracting holds, all 35,475 integer tick round trips across 1,000 randomized speed and freeze tracks matched exactly. Shorter seeded checks run with the Python tests. |
| Creative edits | A 720p120 lossless render of the first cut contained 119 frames. Sixteen consecutive decoded luma planes within the freeze matched. The published copy matched by SHA-256. The 1080p120 example produced 323 joined frames and separate files of 119, 84 and 120 frames. All 18 sampled review seeks matched sequential decoding. |
| HDR lighting | On Dust II the game’s automatic brightness adaptation differed between fast scrubbing and a continuous capture. On ten frames of the 720p proof, the largest mean absolute difference between live and decoded RGB channels was about 28 on a 0–255 scale. At a fixed 50% HDR scale all ten differences were below 3. The Studio smoke check samples every seventeenth pixel and allows a margin for rendering and color conversion. |
| Local TrickSurf runs | Reopened a queued 1080p120 project with Unicode paths and two original leaderboard recordings. CS:S rendered Concrete Jungle → Ski → Concrete Jungle in the requested order. The repeated recording used a new trim, speed ramp, freeze and FOV curve. The 411 + 866 + 220 frames matched the 1,497-frame schedule. All decoded timestamps increased, the completion receipt matched and 21 review seeks matched sequential decoding. |
| Queue and recovery | Grouping the five custom cuts produced 446 Dust II and 96 Train frames. A failed Train startup was retried from disk without changing the first two outputs or their timestamps. The game had a 480×270 effects surface bound during startup. After switching playlist capture to the swap chain, nine fresh 1080p120 launches on Train and Dust II decoded at the expected size and frame count. |
| Headless job cleanup | On this machine a Proton device helper could remain after each Gamescope session. Disabling the controller bus just for headless launches closed all three new test sessions (Train, Dust II, Train) with no additional helper left running. |
| Stop and backpressure | Stop during the second cut and Stop during finalization left no output or partial file. The x64 queue stress test under Wine delivered 33,000 descriptors and the flush marker in order, then cancelled a blocked producer. A forced process or OS failure can still leave an unpublished `.svr-*.partial.mp4`. |
| Conventional demo | Recorded and played a local Dust II demo. The standard `startmovie` route produced 120 frames at 1280×720, with two motion samples per frame. A second run with audio enabled produced a one-second 44.1 kHz stereo AAC track through the FFmpeg fallback when the Media Foundation transform was unavailable. The playlist profile remains silent. |
| Distribution | The Linux and Windows app layouts were exercised offline under Linux and Wine with spaces and Unicode in their paths. Both loaded the native bridge, decoded the tutorial and saved and reopened projects. The Linux geometry loader read all 15 packaged BSPs. A clean temporary install matched all 15 hashes and a repeat install preserved modification times. Also checked camera removal and byte-for-byte restoration of a manifest containing another tool. |

Native Windows operation, an MSVC rebuild and the external SVR Studio/ReplayViewer integration remain separate release checks. Wine and Proton cover the paths above only.

## Portable verification · 16 December 2026

Both C++17 test programs passed on Linux. A separate local check loaded and scheduled the packaged examples at 120 fps using timed cuts and smoothed look. The stock playlist yielded 256 frames with cuts at 86 and 171. The custom playlist yielded 542 frames, including 120 frames for Zoë's second cut. A local 15-entry playlist of downloaded recordings also resolved nonempty trick and player credits for each entry. These checks ran without launching CS:S or contacting TrickSurf.

## Prior game verification · 16 December 2026 · App 240 build 27426680

ClientVersion **11345315** was read from the installed client’s `cstrike/steam.inf`. The Steam app manifest and [public patch record](https://steamdb.info/patchnotes/27426680/) identify the build independently. The old release failed at frame-timing initialization on this build. The updated x64 callback restored capture. Tests used the Windows client in a separate Proton Experimental prefix and an isolated copy of the installed game.

The build used MSVC v145 (14.53.36930), Windows SDK 10.0.26100.0, the pinned CS:S SDK and bundled MinHook source. The Linux build host ran the Microsoft compiler, linker and FXC under Wine with FFmpeg 8.1 headers and import libraries generated from the supplied shared DLLs. All six runtime modules and five shaders were built.

| Check | Result |
| --- | --- |
| Portable importer and timeline | Checked plain and gzip recordings, source-tick button sampling, partial smoothing, sidecar inheritance, resets, duplicate and invalid keys, inclusive trims, both holds and 3,000 repeated fractional-speed clips. The credit and Python fixture suites also passed. |
| Stock playlist | Dust II → Train → Dust II produced 256 frames at 1920×1080 and 120 fps with the supplied profile. The PowerShell test decoded the movie, verified both map changes and checked the six black endpoints. |
| Sidecar and launch theme | The additional PowerShell pass on Dust II returned 240 frames. The first and last Classic cuts each took 60 frames. The Ember override took 120. The five-cut example also ran with a Mono launch override. |
| Per-entry edits | [Five cuts](../examples/custom.txt) produced 542 frames. The first four used Glacier, Ember, Mono and Classic. The last restored default keys, credits and timing. Inspected the half-speed FOV change and UTF-8 byline. |
| Real recording | Repeated an existing !fish recording by pls on Concrete Jungle using a file-specific 1.25× rate, then a 0.5× line override with the HUD restored. The 17 intervals produced 394 frames. |
| Invalid trim | An out-of-bounds finish on the second entry failed with the line, replay path and tick count. No final movie appeared. |
| Desktop editor | Read the 15 catalogued BSPs, Dust II and Train. Started both packaged launchers. The Windows Python/Qt editor in the isolated prefix rendered the half-speed Dust II cut with a UTF-8 credit and both holds in 120 frames. Qt tests scrubbed the graph, marked both endpoints, duplicated a cut, changed speed and theme and checked both render actions. |
| Live engine and final review | Ran the Linux Qt editor with Gamescope and the Windows client. Loaded !fish by pls from Downloads, scrubbed Concrete Jungle, marked ticks 970–1061, then rendered 111 frames at 1080p120. Inspected live tick 1016 and encoded frame 55. Sought backward and forward by frame and tick. The saved MP4 matched the reviewed file byte for byte. Changing the theme ended review. |
| Live effects | Opened a local playlist, changed all four themes on Concrete Jungle, edited Unicode credits and accent, disabled each HUD component, checked the black first frame and live fade bypass, then switched to Ski. Live preview ran without an encoder. A subsequent final preview produced 111 frames and no TrickSurf requests. |
| API traffic | A mock transport recorded three requests for maps, trick list and records. An immediate repeat issued zero. After 61 seconds only the records were refreshed. A two-record CLI batch used six requests, then zero on a repeat. Simulated 429 and 503 responses exercised persisted cooldowns and Retry-After. |
| Background capture | Ran the Windows editor under Proton with the private desktop option. Scrubbed Dust II and reviewed encoded frame 48. Also observed frame progress in a 60 fps capture and cancelled a 720p job after capture started. No cancelled destination appeared. Rechecked 256 frames across two stock maps without an editor control file. |
| API to movie | The live map and leaderboard browser fetched !fish by pls. The native Linux editor started SVR through Proton with source ticks 970–1061 at 0.75× in Ember and 763–800 at 0.5× in Glacier. The movie had 239 H.264 frames at 1920×1080 and 120 fps. Inspected both cuts. |
| Ordinary demo | A temporary test module issued console commands after connection. A four-second local demo yielded a 60-frame 800×600 MP4 using the ordinary capture path with the arrow overlay. Test automation is excluded from the release. |

These runs did not cover native Windows execution or the external Studio/ReplayViewer binary workflow.

## Historical verification · App 240 build 25338318

The earlier Windows x64 binaries ran under Proton against client version 11003710. The renderer used the local game's D3D9Ex device and the H.264 software encoder.

| Check | Result |
| --- | --- |
| TrickSurf telemetry | All 1,449 button masks matched the web client on the reference recording. The largest XY or XYZ speed difference was below 0.00025 u/s. The matching Concrete Jungle BSP was unavailable for an in-game render. |
| Encoded playlist | A gzip replay on Dust II, a text replay on Train, and the first replay again produced 180 frames at 60 fps. Decoding every frame confirmed cuts at frames 60 and 120 (zero-based). Velocity and simultaneous key highlights were inspected on the output. |
| Motion blur | Four capture samples per output frame produced the same 180-frame length and both cuts at the same positions. |
| Corner HUD | Inspected the speed readout and compact keypad at 640×480 and 1920×1080. Decoded a 144-frame 1080p test with each key pressed alone, all nine held, and all released. All 1,296 displayed key states matched the replay. |
| Collection credits | All 1,180 credits matched the collection index, and the full playlist imported 2,789,455 ticks. All 1,180 replay files and their maps also passed preflight in the Windows build under Proton. Four recordings used decimal-form integer tick markers. The importer accepts both forms. |
| Rendered attribution | Two complete replays on Concrete Jungle and Strafes produced 528 frames at 1080p60. Inspected frames 0, 365, 366 and 527 for the title, byline and Unicode surfer name. The three stock-map clips displayed their filename stems in playlist order. |
| Collection maps | CS:S loaded and captured six frames on each of the 14 installed versioned BSPs in a single 84-frame map check. |
| Ramp crouch | Separate the physical crouched hull in extended recordings from the Duck input. Check blocked releases, six-field movement inference, camera height during a hull change and inclusive timed cuts in the portable replay tests. Withholding the recorded hull flags on 298 replays gave 98.56% agreement across 552,417 timed ticks. |
| Eye-angle timing | In 301,346 freely falling, pure sideways strafe samples, the median difference between recorded yaw and the direction inferred from horizontal acceleration was 0.009° on the same tick and about 1.2° one tick away. In a 120 fps Innovation render, ramp and wall edges in 25 turning frames best matched independently rendered views at zero eye-angle offset, also testing half-tick and full-tick offsets in either direction. |
| Failure handling | A missing BSP on line two, an incompatible encoder, and an explicit interruption each produced a failing launcher exit and no final MP4. |
| Release installation | PowerShell installed the camera in the test game. A second run preserved an existing tool entry, kept a single registration, and retained the original manifest backup. The packaged smoke script passed against the extracted ZIP. |
| Ordinary demo | A locally recorded movement demo produced 119 frames through the original launcher workflow. The velocity overlay changed from 0 to 249 u/s. |
| Legacy Studio binary replay | End-to-end verification requires the external Studio and ReplayViewer binaries and a matching binary recording. These were unavailable in the supplied workspace. |

Run the [source smoke script](../tests/playlist-smoke.ps1) against an extracted release to repeat the stock-map checks. It creates replay fixtures and checks the endpoints and representative decoded frames from each map.

The links-file test used the two URLs in `examples/trick-links.txt` and a separate Steam CS:S installation under Proton. The public leaderboards yielded four **!fish** and eleven **'Til Death** replays. The downloader wrote `tsurf_concretejungle_b16` and `tsurf_ski_2_gxds06_fix` into the playlist. CS:S loaded both packaged maps in sequence and produced a 221.883-second H.264 MP4 at 800×600 and 60 fps. FFmpeg decoded all 13,313 frames. Samples from both maps showed their respective trick and player credits, velocity and showkeys.

The game tests ran under Proton. Its default Steam bootstrap could open paths with spaces but selected an ASCII host code page for some children. The collection render used an initialized Proton Experimental prefix, a UTF-8 host locale, `WINEDLLOVERRIDES=dxgi,d3d11,d3d9=n,b` and `proton runinprefix` to open Cyrillic replay directories directly and use DXVK. Native Windows path behavior was not exercised.

## Historical map compilation

A subsequent render produced 11 map videos from 197 replays, totaling 450,564 frames at 1920×1080 and 120 fps. The capture used inclusive timed clips, centered look smoothing and four motion samples per frame with 0.6 exposure. An external finishing pass added quarter-second fades. All finished streams were decoded and their frame counts, clip boundaries, and credit metadata were checked.
