"""Exercise the TinyASR ABI with a C test double, without downloading models."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.environ.get("ARIA_LIBRARY") and shutil.which("cc"),
                     "requires built A.R.I.A library and C compiler")
class TinyASRTests(unittest.TestCase):
    def test_file_and_native_stream(self):
        from aria import Engine
        with tempfile.TemporaryDirectory() as tmp:
            lib = str(Path(tmp) / "libtinyasr_test.so")
            subprocess.run(["cc", "-shared", "-fPIC",
                            str(Path(__file__).with_name("tinyasr_fixture.c")),
                            "-o", lib], check=True)
            env = {"ARIA_TINYASR_LIBRARY": lib, "ARIA_TINYASR_MODEL": "test.tzf",
                   "ARIA_TINYASR_VAD": "test.onnx"}
            with patch.dict(os.environ, env), Engine() as engine:
                result = engine.call("transcribe", "tinyasr", language="en",
                                     samples=[0.1] * 100, sample_rate=16000)
                self.assertEqual(result["text"], "Hello!")
                sid = engine.call("stream_open", "tinyasr", language="en",
                                  sample_rate=16000)["stream_id"]
                opts = {"stream_id": sid}
                push = engine.call("stream_push", samples=[0.1] * 100, options=opts)
                self.assertEqual(push["events"][0]["type"], "partial")
                self.assertEqual(engine.call("stream_finish", options=opts)["text"], "Hello")

    def test_language_routing(self):
        from aria import Engine
        with tempfile.TemporaryDirectory() as tmp:
            lib = str(Path(tmp) / "libtinyasr_test.so")
            subprocess.run(["cc", "-shared", "-fPIC",
                            str(Path(__file__).with_name("tinyasr_fixture.c")),
                            "-o", lib], check=True)
            env = {"ARIA_TINYASR_LIBRARY": lib, "ARIA_TINYASR_MODEL": "en-fa.tzf",
                   "ARIA_TINYASR_GERMAN_MODEL": "fr-de.tzf", "ARIA_TINYASR_VAD": "vad.onnx"}
            with patch.dict(os.environ, env):
                for language, model in [("en", "en-fa.tzf"), ("fa", "en-fa.tzf"), ("de", "fr-de.tzf")]:
                    with patch.dict(os.environ, {"ARIA_TEST_EXPECT_MODEL": model}), Engine() as engine:
                        result = engine.call("transcribe", "tinyasr", language=language,
                                             samples=[0.1], sample_rate=16000)
                        self.assertEqual(result["text"], "Hello!")
                        sid = engine.call("stream_open", "tinyasr", language=language,
                                          sample_rate=16000)["stream_id"]
                        engine.call("stream_close", options={"stream_id": sid})
