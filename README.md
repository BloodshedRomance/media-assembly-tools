# Media Assembly Tools

A reconstructed Python and FFmpeg command-line tool for joining ordered video chunks into one MOV or MP4. The original script from the recording workflow was not recovered; this is a generic reconstruction. It was motivated by recordings split across multiple files that need to be assembled in their intended sequence before editing or delivery.

## How it works

`assemble.py` selects clips in explicit command-line order or natural filename order, inspects them with `ffprobe`, and writes an FFmpeg concat manifest. The default `copy` profile checks stream properties and joins without re-encoding. The `h264`, `prores`, and `dnxhr` profiles first encode each clip to a common size and frame rate based on the first clip, then join the intermediates. If clips have different aspect ratios, the encoded image is padded. Audio, when present in every clip, is normalized to stereo 48 kHz during transcoding. Processing happens in a temporary directory; final output creation is exclusive so an existing file is never replaced. Source clips are never changed.

This project contains its own orchestration and validation logic. FFmpeg and FFprobe are external dependencies that do the actual media decoding, encoding, probing, and muxing. No FFmpeg source code is included. See [LICENSE](LICENSE) for this repository's MIT license; FFmpeg has its own licenses and build options.

## Requirements and installation

- Python 3.10 or newer
- `ffmpeg` and `ffprobe` on `PATH`
- An FFmpeg build with the encoder for the selected profile (`libx264`, `prores_ks`, or `dnxhd`)

Clone the repository and run `python assemble.py --help`. There are no Python runtime packages to install. Check available encoders with `ffmpeg -encoders`.

## Usage

```bash
# Explicit order wins over filenames; lossless remux if streams match.
python assemble.py assembled.mov clip001.mp4 clip002.mp4

# Natural order: clip2.mp4 before clip10.mp4.
python assemble.py assembled.mp4 --input-dir ./chunks

# Editing and delivery profiles.
python assemble.py edit.mov --input-dir ./chunks --profile prores
python assemble.py edit.mov clip002.mp4 clip001.mp4 --profile dnxhr
python assemble.py delivery.mp4 --input-dir ./chunks --profile h264
```

| Profile | Output | Behavior |
|---|---|---|
| `copy` (default) | MOV or MP4 | Checks video and audio stream properties, then joins without re-encoding. |
| `h264` | MOV or MP4 | Encodes H.264 video and AAC audio. |
| `prores` | MOV | Encodes ProRes 422 HQ video and PCM audio. |
| `dnxhr` | MOV | Encodes DNxHR HQ video and PCM audio. |

The first input determines output dimensions and frame rate for transcode profiles. DNxHR may reject unsupported dimensions or frame rates. The CLI prints selected order, each transcode step, and completion or a useful FFmpeg error tail.

## Example from the recording workflow

The author used a media assembly workflow on Steam Frame recording material. A [related Steam Frame recording is on YouTube](https://www.youtube.com/watch?v=NvBpEKtrGqY). This video is a recording example, not a verified demonstration of this reconstructed script. No proprietary format compatibility is claimed.

## Validation

Run the same checks as GitHub Actions:

```bash
ruff check --select E4,E7,E9,F .
python -m unittest discover -s tests -v
```

Tests create short synthetic clips with FFmpeg. They cover natural ordering, copy concatenation, stream mismatch rejection, transcoding with different input dimensions and full decode of the result, ProRes and DNxHR output, invalid inputs, and output collision protection. CI installs FFmpeg and Ruff, and runs both commands on pushes and pull requests.

## Limitations

- `copy` needs matching codec, dimensions, pixel format, frame rate, time base, audio parameters, and codec extra data. FFmpeg can still reject a container/codec combination.
- The script maps only the first video and first audio stream. It omits subtitles and other streams.
- Transcoding requires either audio in every clip or no audio in every clip. The first clip must have even dimensions.
- It does not repair damaged files, verify proprietary recorder formats, or guarantee acceptance by a particular editing system.
- Synthetic media tests exercise the pipeline, but no GPU, professional camera, or proprietary recording format has been validated here.
