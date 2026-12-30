Turn Steam Frame game recordings into one normal video file.

**New in 0.3.1:** a clearer app icon that stays readable at small sizes. Nothing else has changed since 0.3.0.

**What it does**

- **Drop in a Steam recording folder** and get one MP4 or MOV. The picture isn't re-encoded, so it takes seconds, and the sound stays in sync
- **PCM audio** for DaVinci Resolve on Linux, which can't read AAC
- **Join ordinary clips** that a camera or recorder split up, or convert them to ProRes 422 HQ, DNxHR HQ or H.264
- Your recordings are only read, and an existing file is never replaced

| Your computer | Download |
|---|---|
| Windows 10 or 11 | `MediaAssemblyTools-Windows.zip` |
| Mac with an M-series chip, macOS 15 or newer | `MediaAssemblyTools-Mac-Apple-silicon.zip` |
| Mac with an Intel chip, macOS 15 or newer | `MediaAssemblyTools-Mac-Intel.zip` |
| Linux from 2022 or newer (glibc 2.35) | `MediaAssemblyTools-Linux-x86_64.tar.gz` |

**You also need FFmpeg.** Read the [install steps](https://github.com/BloodshedRomance/media-assembly-tools#install) first. The apps aren't signed, so Windows and macOS will warn you the first time.

**What has been tested**
- **Linux:** real Steam Frame recordings of one game, at 1080p
- **Windows and macOS:** automated tests with made-up recordings only. Nobody has used it by hand there yet

The apps include Qt and PySide6, used under the LGPL. This project isn't affiliated with Valve. Steam and Steam Frame are trademarks of Valve Corporation.
