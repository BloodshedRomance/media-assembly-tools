![Media Assembly Tools: Steam Frame recordings, back in one piece](docs/banner.png)

# Media Assembly Tools

Turn Steam Frame game recordings into one normal video file you can edit or share.

Steam saves a recording as hundreds of three-second `.m4s` chunks, with picture and sound in separate files. Drop the recording's folder on the window and get one MP4 or MOV, in sync, with the original picture untouched. It also joins ordinary video clips that a camera or recorder split up.

<img src="docs/window.png" width="720" alt="The Media Assembly Tools window with a Steam recording loaded and Join with PCM audio selected.">

- **No re-encoding needed.** The picture is copied exactly, so it takes seconds.
- **Sound stays in sync**, even when it starts later than the picture, as Steam's often does.
- **Works with DaVinci Resolve on Linux**, which can't read AAC sound: pick PCM audio.
- **Converts too**, to ProRes 422 HQ, DNxHR HQ or H.264, including clips that don't match.
- **Nothing is overwritten.** Recordings are only read, and an existing file is never replaced.

[Watch a Steam Frame recording of Pistol Whip](https://www.youtube.com/watch?v=NvBpEKtrGqY) on YouTube.

## Install

**1. Get the app** from the [latest release](https://github.com/BloodshedRomance/media-assembly-tools/releases/latest). Unpack it and open **Media Assembly Tools**.

| Your computer | Download |
|---|---|
| Windows 10 or 11 | `MediaAssemblyTools-Windows.zip` |
| Mac with an M-series chip, macOS 15 or newer | `MediaAssemblyTools-Mac-Apple-silicon.zip` |
| Mac with an Intel chip, macOS 15 or newer | `MediaAssemblyTools-Mac-Intel.zip` |
| Linux from 2022 or newer (glibc 2.35) | `MediaAssemblyTools-Linux-x86_64.tar.gz` |

The apps aren't signed, so Windows and macOS warn you the first time. On Windows, choose **More info**, then **Run anyway**. On a Mac, try to open it once, then go to System Settings > Privacy & Security and choose **Open Anyway**.

**2. Install FFmpeg**, which does the video work and isn't included:

- Windows: `winget install Gyan.FFmpeg`
- Mac with an M-series chip: `brew install ffmpeg`
- Mac with an Intel chip: `sudo port install ffmpeg`, using [MacPorts](https://www.macports.org/install.php). Homebrew can take over 40 minutes, because it no longer has ready-made packages for Intel Macs
- Linux: install `ffmpeg` with your package manager

### Run from source

You need Python 3.10 or newer.

```bash
git clone https://github.com/BloodshedRomance/media-assembly-tools
cd media-assembly-tools
python -m pip install PySide6-Essentials   # only for the window
python assemble_gui.py
```

On Arch Linux, install `pyside6` with pacman instead of using pip.

## Command line

The command line needs no Python packages. The downloads include it too, as `assemble-media`.

```bash
# A Steam recording. Give it the clip folder.
python assemble.py pistol-whip.mp4 ~/FrameRecordings/clip_1079800_20261001_055712
python assemble.py pistol-whip.mov ~/FrameRecordings/clip_1079800_20261001_055712 --profile pcm

# Join in the order given. No re-encoding, so the clips must match.
python assemble.py assembled.mov clip001.mp4 clip002.mp4

# Join a folder in natural order: clip2.mp4 before clip10.mp4.
python assemble.py assembled.mp4 --input-dir ./chunks

# Convert while joining.
python assemble.py edit.mov --input-dir ./chunks --profile prores
python assemble.py edit.mov clip002.mp4 clip001.mp4 --profile dnxhr
python assemble.py delivery.mp4 --input-dir ./chunks --profile h264
```

| Window | `--profile` | Output | What it does |
|---|---|---|---|
| Join as is | `copy` (default) | MOV or MP4 | Checks that the clips match, then joins without re-encoding |
| Join with PCM audio | `pcm` | MOV | Same, but sound becomes PCM, for DaVinci Resolve on Linux |
| ProRes 422 HQ | `prores` | MOV | ProRes video, PCM audio |
| DNxHR HQ | `dnxhr` | MOV | DNxHR video, PCM audio |
| H.264 | `h264` | MOV or MP4 | H.264 video, AAC audio |

A folder can hold several recordings; they're joined in name order. If it has no recordings, its video files are used.

## Finding your recordings

Steam keeps recordings in the folder set under Settings > Game Recording. Each saved clip is a folder like `clip_1079800_20261001_055712`: the game's app ID, the date and the time. Copy the whole folder to your computer and let the copy finish first. A recording with missing chunks is refused, so you don't get a video with a hole in it.

## How it works

For a Steam recording, the chunks of each stream are put back together, then FFmpeg combines picture and sound using their original timestamps. Steam records at a variable frame rate and the files can claim 120 or 240 fps for a 60 fps recording, so converting uses the real average instead.

For ordinary clips, `ffprobe` reads each one and FFmpeg's concat demuxer joins them. When converting, every clip is first encoded to the size and frame rate of the first clip, with padding if the shape differs, and audio becomes 48 kHz stereo. Work happens in a temporary folder next to the output, which needs room for the converted clips as well as the finished file. The result only gets its final name once it is complete and readable.

FFmpeg does the decoding and encoding. It isn't included here and has its own license.

## Tests

```bash
python -m pip install ruff
ruff check --select E4,E7,E9,F .
python -m unittest discover -s tests -v
```

The tests make short synthetic clips with FFmpeg and run the real joins, conversions, cancelling and window. GitHub Actions runs them on every push.

## Limitations

- "Join as is" needs the same codec, size, pixel format, frame rate, time base and audio settings in every clip.
- Only the first video and first audio track are kept. Subtitles, timecode and extra audio channels on other tracks are left out.
- When converting, either every clip has audio or none does. The first clip needs an even width and height.
- DNxHR may reject unusual sizes or frame rates.
- It doesn't repair damaged files.
- Tested with real 1080p Steam Frame recordings of one game and with synthetic clips, not with every camera or recorder.

This project isn't affiliated with Valve. Steam and Steam Frame are trademarks of Valve Corporation.

## License

[MIT](LICENSE)
