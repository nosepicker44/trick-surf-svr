# TrickSurf SVR

Turn TrickSurf replays into H.264 MP4 or DNxHR MOV files with the 64-bit Steam version of **Counter-Strike: Source**. Scrub the real game camera, mark a cut and see the SVR overlays change before you export.

**[Read the walkthroughs](docs/GUIDE.md)** · [Offline guide](START-HERE.html) · [Repository map](docs/REPOSITORY.md) · [Build from source](docs/BUILD.md)

![Alcatraz by agent liq on Shimmer with the Glacier HUD](docs/images/shimmer.jpg)

**Studio 49 preview** runs on SVR 48. Save a `.svrproject`, recover drafts, arrange repeated cuts, adjust the HUD and animate speed or camera moves. [Try the example project](examples/first-edit.svrproject) in the editor. [Batch rendering](docs/GUIDE.md#preflight-and-batch-rendering) can join the playlist or produce a movie per occurrence or per map.

[**SVR settings**](docs/GUIDE.md#svr-settings) lets you find controls by INI key, import or export a profile and adjust encoding, optional AAC game audio, inputs and speed typography. The file editor keeps a backup when you explicitly change an installed profile or a local command file. Try the [H.264 arrow profile](examples/arrows-444.ini) or [DNxHR editing profile](examples/editing-dnxhr.ini) through **Import INI**.

The editor starts with the **TrickSurf profile** and its **Glacier** HUD on a fresh installation. Pick **Glacier**, **Mono**, **Ember** or **Classic** in **Defaults** to set the movie theme and editor accent. Use **Theme & HUD** for [individual cuts and custom colors](docs/GUIDE.md#customization).

## Pick a release

On GitHub, open **Releases** and download the asset for your platform. **Code → Download ZIP** gives you the development files. For a source copy you can repackage without Git, choose the named source ZIP in Releases.

| Archive | How to start |
| --- | --- |
| `SourceDemoRender-TrickSurf-win64.zip` | Extract everything into a writable folder. Run **Edit-Replays.exe**. The Windows runtime is included. |
| `SourceDemoRender-TrickSurf-linux-x64.tar.gz` | Open **TrickSurf/Edit-Replays** with Python 3.14 and X11 or XWayland. Rendering uses the Windows game through Proton Experimental. Headless mode requires Gamescope. |
| `SourceDemoRender-TrickSurf-source.zip` | Open **source/** for the projects, build scripts, tests, documentation and map catalog. [Build instructions](docs/BUILD.md) list the separate binary inputs. |

Use **START-HERE.html** in either extracted app or press **F1** in the editor. Both apps include the 90-second chaptered *Replay to MP4* tutorial and 15 compressed community maps. The source edition includes the written walkthrough and the tools to generate the guide.

## Try all 15 TrickSurf maps

Choose **Start offline** and click **Open map tour** on Home. The [tour playlist](examples/playlist.txt) includes one timed recording per [catalogued map](docs/MAPS.md), in order. Fourteen runs carry their original trick and player credits. The Grid clip is a scripted offline CS:S demonstration. All 17 Grid leaderboards were empty when the tour was assembled. No replay download is needed.

1. Click **Play all** or select a row and press **Space**. Drag the graph to scrub and set endpoints with **I** and **O**. The Concrete Jungle row contains *!fish* by **pls** from the [video tutorial](docs/GUIDE.md#tutorial).
2. To see how one replay can make several shots, open **Home → Example / Five custom cuts**. The [second entry](examples/custom.txt) turns 40 ticks of *Pink Ambulance* by **prog** into a [one-second half-speed clip](docs/GUIDE.md#first-render). The camera and timing project adds keyframes and a freeze.
3. For game graphics and export, start Steam, launch Windows x64 CS:S (App 240) once, then close the game and leave Steam running. **Live CS:S** and editor renders install the replay camera and required maps. Use **Render clip** for the current shot or **Render playlist** for all enabled rows in order. Check the summary and choose **Render now**.

## Find a specific task

| Task | Reference |
| --- | --- |
| Follow the !fish video or get a public replay | [Chapter list](docs/GUIDE.md#tutorial) · [Downloads and API traffic](docs/GUIDE.md#downloads) |
| Set up a replay or troubleshoot the game | [Editing](docs/GUIDE.md#editing) · [Maps and credits](docs/MAPS.md) · [Troubleshooting](docs/GUIDE.md#troubleshooting) |
| Adjust appearance and export | [Customization](docs/GUIDE.md#customization) · [Defaults](docs/GUIDE.md#defaults) · [Rendering](docs/GUIDE.md#rendering) |
| Automate a batch or hand-edit a playlist | [CLI and per-file reference](docs/RENDERING.md) · [Map tour](examples/playlist.txt) · [Five custom cuts](examples/custom.txt) |
| Find the code and build the app | [Repository guide](docs/REPOSITORY.md) · [Build, test and package](docs/BUILD.md) |
| Review past releases | [Verification history](docs/VERIFICATION.md) · [Changes](CHANGELOG.TXT) |

Based on Crashfort’s Source Video Render v48. [Credits and bundled components](THIRD_PARTY.md)
