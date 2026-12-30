# Media Assembly Tools

Join video clips that belong together into one MOV or MP4, in the right order, without touching the originals. Made for recordings that a camera or capture device split into several files.

<img src="docs/window.png" width="720" alt="The Media Assembly Tools window with five clips in order. One is marked as different, and ProRes 422 HQ is selected as the output.">

- **Drag clips into order**, or drop a whole folder. `clip2` sorts before `clip10`.
- **Join without re-encoding** when the clips match: fast, with no quality loss.
- **Convert when they don't match**, to ProRes 422 HQ, DNxHR HQ or H.264. The window shows which clips are different.
- **Nothing is overwritten.** Your clips are only read, and an existing file is never replaced.

## Install

You need Python 3.10 or newer, and [FFmpeg](https://ffmpeg.org/download.html) with `ffmpeg` and `ffprobe` on your `PATH`.

```bash
git clone https://github.com/BloodshedRomance/media-assembly-tools
cd media-assembly-tools
python -m pip install PySide6-Essentials   # only for the window
python assemble_gui.py
```

On Arch Linux, install `pyside6` and `ffmpeg` with pacman instead of using pip.

## Command line

The command line needs no Python packages.

```bash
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
| ProRes 422 HQ | `prores` | MOV | ProRes video, PCM audio |
| DNxHR HQ | `dnxhr` | MOV | DNxHR video, PCM audio |
| H.264 | `h264` | MOV or MP4 | H.264 video, AAC audio |

## How it works

`ffprobe` reads each clip, and FFmpeg's concat demuxer joins them. When converting, every clip is first encoded to the size and frame rate of the first clip, with padding if the shape differs, and audio becomes 48 kHz stereo. Work happens in a temporary folder next to the output, which needs room for the converted clips as well as the finished file. The result only gets its final name once it is complete and readable.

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
- Tested with synthetic clips, not with every camera or recorder.

## License

[MIT](LICENSE)
