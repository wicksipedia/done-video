import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

KIT = Path(__file__).resolve().parents[1] / "skills/done-video/kit"


def write_take(path, start, end, clipped=False):
    rate = 24000
    pitch = np.linspace(start, end, rate)
    audio = 8000 * np.sin(2 * np.pi * np.cumsum(pitch) / rate)
    if not clipped:
        audio[-2400:] = 0
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(audio.astype("<i2").tobytes())


class DeliveryTest(unittest.TestCase):
    def test_delivery_selects_complete_takes_and_honours_overrides(self):
        for mode in (None, "expressive", "standard"):
            with self.subTest(mode=mode):
                self.check_delivery(mode)

    def check_delivery(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            shutil.copy(KIT / "clone.py", work)
            voice = work / "voice"
            voice.mkdir()
            write_take(voice / "ref.wav", 150, 150)
            (voice / "ref.txt").write_text("Reference.")
            beats = [
                {"id": "a", "text": "A.", "caption": "A"},
                {"id": "b", "text": "B.", "caption": "B"},
            ]
            if mode == "standard":
                beats[0]["delivery"] = "expressive"
            else:
                beats[1]["delivery"] = "standard"
            (work / "beats.json").write_text(json.dumps(beats))
            takes = iter([(150, 150), (175, 125), (210, 90, True), (120, 180), (150, 150)])

            def generate_audio(file_prefix, **kwargs):
                write_take(f"{file_prefix}_000.wav", *next(takes))

            with patch.dict(os.environ, DONE_VIDEO_HOME=tmp), \
                 patch.object(sys, "path", [str(KIT), *sys.path]), \
                 patch.dict(sys.modules, {"mlx_audio.tts.generate": unittest.mock.Mock(
                     generate_audio=generate_audio)}):
                if mode is None:
                    os.environ.pop("VOICE_DELIVERY", None)
                else:
                    os.environ["VOICE_DELIVERY"] = mode
                runpy.run_path(str(work / "clone.py"))
            timings = json.loads((work / "timings.json").read_text())
            self.assertEqual([t["delivery"] for t in timings], ["expressive", "standard"])
            self.assertGreater(timings[0]["span_semitones"], 2)
            self.assertEqual(timings[1]["span_semitones"], 0)
            for timing, contour in zip(timings, [(175, 125), (150, 150)]):
                expected = work / "expected.wav"
                write_take(expected, *contour)
                self.assertEqual(Path(timing["file"]).read_bytes(), expected.read_bytes())


if __name__ == "__main__":
    unittest.main()
