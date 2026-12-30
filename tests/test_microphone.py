import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "microphone_example", Path(__file__).resolve().parents[1] / "examples/microphone.py")
mic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mic)


class ResamplingTests(unittest.TestCase):
    def test_chunks_match_contiguous_audio(self):
        samples = [int(12000 * ((i % 31) / 31)) for i in range(4800)]
        for rate in (16000, 44100, 48000, 8000):
            expected = mic.PCMResampler(rate).push(samples)
            resampler = mic.PCMResampler(rate)
            actual = []
            for i in range(0, len(samples), 137):
                actual.extend(resampler.push(samples[i:i+137]))
            self.assertEqual(expected, actual)

    def test_word_join(self):
        self.assertEqual(mic.words_text([{"text": "Hi"}, {"text": "!", "join": True}]), "Hi!")
