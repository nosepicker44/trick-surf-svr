# Credits and bundled components

This distribution is based on **Source Video Render** by Crashfort, tag `48`, commit `c78248c9c801723f73430ed7732f54fd843804be`. The upstream snapshot contains no project-wide license file. The notices below describe their respective components. [Upstream source and history](https://github.com/crashfort/SourceDemoRender/tree/48)

| Component | Source and notice |
| --- | --- |
| FFmpeg 8.1 Windows x64 GPL shared build | [Build provenance](licenses/FFmpeg-build.txt) and [license text](licenses/FFmpeg.txt) |
| MinHook | [Bundled notice](licenses/MinHook.txt) |
| json11 | [Bundled notice](licenses/json11.txt) |
| stb | [Bundled notice](licenses/stb.txt) |
| zlib from the CS:S SDK | [Bundled notice](licenses/zlib.txt) |
| Windows embedded CPython 3.14.11 | [Python source](https://www.python.org/downloads/release/python-31411/) and `editor-runtime/LICENSE.txt` in the Windows ZIP |
| Qt, PySide6 Essentials and Shiboken 6.10.2 | Dynamically loaded and replaceable under [LGPL v3](licenses/LGPL-3.0-only.txt) with the [GPL v3 text](licenses/GPL-3.0-only.txt). [Qt source](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/) and [Qt for Python source](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.10.2). The runtime contains selected unmodified files from the wheels. |
| PyAV 16.1.0 and its decoder libraries | [PyAV source](https://github.com/PyAV-Org/PyAV/tree/v16.1.0) and BSD notice in `av-16.1.0.dist-info/licenses/LICENSE.txt` under `editor-runtime/` or `build/editor-linux/`. The wheels include their own shared [FFmpeg libraries](https://ffmpeg.org/download.html), separate from the SVR encoder. |
| Editor zlib 1.3.2 | [Notice](licenses/editor-zlib.txt) and [upstream archive](https://zlib.net/fossils/zlib-1.3.2.tar.gz) |
| MinGW-w64 compiler runtime | [GCC Runtime Library Exception](https://www.gnu.org/licenses/gcc-exception-3.1.html) and [MinGW-w64 sources](https://www.mingw-w64.org/) |
| CS:S SDK headers and import libraries used at build time | [AlliedModders hl2sdk, css branch](https://github.com/alliedmodders/hl2sdk/tree/css) |

The README image shows *Alcatraz* by **agent liq** on Shimmer. The map tour uses 14 public CS:S recordings from trick.surf. Each `examples/replays/` subfolder contains the original replay bytes and a `record.json` with the trick, player, source URLs and SHA-256. The Grid bonus ramp is a scripted offline CS:S recording by TrickSurf SVR with no leaderboard rank. The Windows tutorial features *!fish* by **pls** on Concrete Jungle. The tutorial uses the original instrumental track *Drift*. Live preview and rendering in both apps require your own Steam installation of CS:S. The game itself is not included.

The release also contains community BSP maps. The catalog lists the map authors credited by trick.surf. [Map credits](docs/MAPS.md)
