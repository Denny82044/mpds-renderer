# MPDS Replay Renderer: Get the Lead Out

Turn your **Get the Lead Out** rounds from Mario Party DS into videos with sound.

You play on a real 3DS or 2DS with the [MPDS Recorder](https://github.com/Denny82044/mpds-recorder). This app then replays each round on your phone or computer and saves it as a video.

## What you need

- The [recorder](https://github.com/Denny82044/mpds-recorder) on your 3DS or 2DS
- Your own copy of **Mario Party DS (USA, Rev 2)** as a `.nds` file, **with the 1080Hz mod**. The renderer will not accept other copies, including the 60Hz CPS overlay mod. Runs recorded on the 60Hz mod can still be rendered this way.
- A phone or computer: Windows, Linux, or Android (64-bit ARM)

**No game files are included.**

## Download

Download the [latest release](https://github.com/Denny82044/mpds-renderer/releases/latest) for your operating system.

### Windows
1. Put `MPDS-Renderer.exe` in a new folder.
2. Put your game in the same folder and name it `ROM.nds`.
3. Double-click `MPDS-Renderer.exe`.

### Linux
1. Install ffmpeg (on Ubuntu: `sudo apt install ffmpeg`).
2. Extract the download.
3. Put your game, named `ROM.nds`, next to the `MPDS-Renderer` program.
4. Run `MPDS-Renderer`.

### Android
1. Install the APK.
2. Open the app and choose your game file. You only do this once.

Videos are saved in the `renders` folder next to the program (on Android, in **Movies/MPDS Renderer**).

## Videos

Videos are widescreen (16:9) by default, so YouTube doesn't turn them into Shorts. You can render several runs at once, and keep copies of replays fetched over Wi-Fi.

## Pauses

If you paused during a round, the video holds that moment, shows **PAUSED** and counts how long the pause lasted.

You can pause for as long as you like (this needs the latest recorder).

## Getting your recordings

- **SD card:** plug it in and pick it in the app.
- **Wi-Fi:** open **ftpd** on your 3DS, then pick **Connect to 3DS wirelessly**. Both devices must be on the same Wi-Fi. The recorder puts ftpd on your SD card for you.

Then choose a session, a score, the characters and the video quality.

## Not fully tested

- On Android, reading from an SD card or folder, and setting up an SD card, have not been tried on a real device.
- Android has only been tried on a Pixel 7a.

## Building it yourself

| Folder | What it is |
|---|---|
| `pc/` | Windows and Linux app (Python) |
| `android/` | Android app (open in Android Studio and press Run) |
| `desmume/` | Changes to the DeSmuME emulator |
| `tests/` | Developer tests (some paths are hard-coded to `/tmp`) |

DeSmuME changes apply to [TASEmulators/desmume](https://github.com/TASEmulators/desmume) at commit `b549f71b83287f265b6d74b9e77ef5d98a617190`:

    git apply desmume-mpds.patch

**Linux** (built on Ubuntu 24.04, Python 3.12): in `desmume/src/frontend/interface`, run `meson setup build --buildtype=release && ninja -C build`. Copy `libdesmume.so` into `pc/`, install `py-desmume==0.0.9`, `pillow` and `pyinstaller`, then run `pyinstaller MPDS-Renderer-linux.spec` inside `pc/`.

**Windows:** download `windows-dlls.zip` from Releases and extract `desmume.dll` and `SDL2.dll` into `pc/`. Run `setup.bat`, then `build_exe.bat`. To rebuild the DLL yourself, see `desmume/build_windows_dll.py` and `desmume/link_windows_dll.sh` (Linux with mingw-w64; edit the paths first).

## Credits and licences

This project is licensed under GPL v3 (see `LICENSE`). It was made with help from AI (Claude).

- [DeSmuME](https://github.com/TASEmulators/desmume): GPL v2 or later (`desmume/GPL-DeSmuME.txt`)
- [py-desmume](https://github.com/SkyTemple/py-desmume): GPL v3
- [ftpd](https://github.com/mtheall/ftpd) by Michael Theall, v3.2.1: GPL v3
- [SDL](https://github.com/libsdl-org/SDL): zlib licence
- [FFmpeg](https://ffmpeg.org), included in the Windows build through [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg): GPL

Not affiliated with or endorsed by Nintendo.
