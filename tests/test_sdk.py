import unittest
from aria import Engine, AriaError


class SDKTests(unittest.TestCase):
    def test_native_and_worker(self):
        with Engine() as engine:
            info = engine.call("audio_info", samples=[0, 0.5], sample_rate=2)
            self.assertEqual(info["duration"], 1)
            result = engine.call("transcribe", "test_backend", text="hello")
            self.assertEqual(result["text"], "hello")
            with self.assertRaises(AriaError):
                engine.call("transcribe", "missing_backend")
        with self.assertRaises(AriaError):
            engine.call("audio_info")

    def test_stream(self):
        with Engine() as engine:
            stream = engine.call("stream_open", "test_backend", sample_rate=16000)
            opts = {"stream_id": stream["stream_id"]}
            engine.call("stream_push", samples=[0.1] * 100, options=opts)
            self.assertEqual(engine.call("stream_finish", options=opts)["text"], "test transcript")


if __name__ == "__main__":
    unittest.main()
