# Media assembly tools

A reconstructed generic Python/FFmpeg workflow for assembling video chunks. The original source was not recovered. Inputs remain untouched; the output is created only after a successful staged build.

## Requirements

Python 3.10+, `ffmpeg`, and `ffprobe` on `PATH`. The selected encoder must be present in the FFmpeg build.

## Usage

Supply the recording order explicitly, or let the tool natural-sort filenames in one directory:

```bash
python assemble.py assembled.mov clip001.mp4 clip002.mp4
python assemble.py assembled.mp4 --input-dir ./chunks
python assemble.py edit.mov --input-dir ./chunks --profile prores
python assemble.py edit.mov clip002.mp4 clip001.mp4 --profile dnxhr
python assemble.py delivery.mp4 --input-dir ./chunks --profile h264
```

| Profile | Output | Behavior |
|---|---|---|
| `copy` (default) | MOV or MP4 | Checks video/audio stream properties, then joins without re-encoding. |
| `h264` | MOV or MP4 | Transcodes each clip to H.264/AAC, then joins. |
| `prores` | MOV | Transcodes to ProRes 422 HQ and PCM audio. |
| `dnxhr` | MOV | Transcodes to DNxHR HQ and PCM audio. |

The script reports ordering and per-clip transcoding progress. Explicit clip arguments override filename sorting. Copy mode requires matching stream codec, dimensions, pixel format, frame rate, time base, sample rate, channel count, and codec extra data. Transcode mode accepts different video codecs and dimensions but requires all clips to have the same presence or absence of audio. It maps the first video and first audio stream; subtitles and other streams are omitted. FFmpeg may reject a codec/container combination despite the preliminary checks.

The tool never overwrites an output. An output file in the same directory as the inputs is permitted, but use a new name. No compatibility with any proprietary recorder format has been verified. A successful remux does not guarantee that an editor accepts the media.

Run `python -m unittest discover -s tests -v` for synthetic FFmpeg tests. They cover ordering, copy concatenation, stream mismatch rejection, H.264 transcoding, and ProRes and DNxHR MOV output.
