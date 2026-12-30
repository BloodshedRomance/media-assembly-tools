import shutil
import tempfile
import unittest
from pathlib import Path

from assemble import assemble, display_name, find_recordings, media_in, probe, steady_rate
from steam_fixture import make_recording, sound_starts


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class SteamTests(unittest.TestCase):
    """Uses the layout Steam writes: <clip>/video/<session>/ with fragmented MP4 chunks."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def recording(self, name="clip_10_20260101_000000"):
        make_recording(self.root / name)
        return self.root / name

    def assert_sound_starts(self, path, expected):
        found = sound_starts(path)
        self.assertEqual(len(found), len(expected), found)
        for time, wanted in zip(found, expected):
            self.assertAlmostEqual(time, wanted, delta=0.06)

    @staticmethod
    def starts(path):
        return [float(s["start_time"]) for s in probe(path)["streams"]]

    def test_one_recording_keeps_the_late_sound_in_place(self):
        clip = self.recording()
        found = find_recordings(clip)
        self.assertEqual([display_name(p) for p in found], [clip.name])
        for profile, name, codec in (("copy", "a.mp4", "aac"), ("pcm", "a.mov", "pcm_s16le")):
            assemble(found, self.root / name, profile)
            data = probe(self.root / name)
            self.assertEqual(data["streams"][1]["codec_name"], codec)
            video, audio = self.starts(self.root / name)
            self.assertAlmostEqual(audio - video, 0.7, delta=0.05)
            self.assert_sound_starts(self.root / name, [0.7])
            self.assertAlmostEqual(float(data["format"]["duration"]), 5, delta=0.2)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["a.mov", "a.mp4", clip.name])

    def test_two_recordings_join_and_convert(self):
        self.recording("clip_2")
        self.recording("clip_10")
        found = media_in(self.root)
        self.assertEqual([display_name(p) for p in found], ["clip_2", "clip_10"])
        for profile in ("copy", "h264"):
            output = self.root / f"{profile}.mp4"
            assemble(found, output, profile)
            data = probe(output)
            self.assertAlmostEqual(float(data["format"]["duration"]), 10, delta=0.4)
            self.assert_sound_starts(output, [0.7, 5.7])
            self.assertAlmostEqual(eval_rate(data["streams"][0]["avg_frame_rate"]), 60, delta=1)
        # Converting fills the late start with silence, so both tracks begin together.
        self.assertAlmostEqual(*self.starts(self.root / "h264.mp4"), delta=0.06)

    def test_missing_chunk_is_refused(self):
        session = find_recordings(self.recording())[0]
        (session / "chunk-stream0-00003.m4s").unlink()
        with self.assertRaisesRegex(ValueError, "missing or empty chunks"):
            assemble([session], self.root / "bad.mov")
        self.assertFalse((self.root / "bad.mov").exists())

    def test_misleading_frame_rates(self):
        def rate(claimed, average):
            return steady_rate({"r_frame_rate": claimed, "avg_frame_rate": average})
        self.assertEqual(rate("120/1", "1319377547/21990080"), "60/1")
        self.assertEqual(rate("240/1", "58/1"), "60/1")
        self.assertEqual(rate("30000/1001", "30000/1001"), "30000/1001")
        self.assertEqual(rate("60/1", "0/0"), "60/1")


def eval_rate(text):
    top, bottom = text.split("/")
    return float(top) / float(bottom)


if __name__ == "__main__":
    unittest.main()
