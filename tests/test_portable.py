"""Exercise the standalone Python bundle with a C test double."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("cc") and sys.platform == "linux", "requires Linux and cc")
class PortableBundleTests(unittest.TestCase):
    def test_python_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = root / "libtinyasr.so"
            subprocess.run(["cc", "-shared", "-fPIC", str(ROOT / "tests/tinyasr_fixture.c"),
                            "-o", str(lib)], check=True)
            for name in ("en-fa.tzf", "fr-de.tzf", "silero_vad.onnx"):
                (root / name).write_bytes(b"test model")
            bundle = root / "bundle"
            subprocess.run([sys.executable, str(ROOT / "scripts/package-tinyasr.py"),
                            "--python-only", "--tiny-library", str(lib),
                            "--tiny-license", str(ROOT / "LICENSE"), "--models-dir", str(root),
                            "--output-dir", str(bundle)], check=True)
            subprocess.run([sys.executable, str(bundle / "verify.py")], check=True)
            manifest = json.loads((bundle / "manifest.json").read_text())
            self.assertEqual(manifest["sdk"], "python")
            self.assertFalse((bundle / "lib/libaria.so").exists())
            code = """
import sys, wave
with wave.open(sys.argv[1] + '/test.wav', 'wb') as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(16000)
    f.writeframes(bytes(320))
sys.path.insert(0, sys.argv[1] + '/python')
from aria import Engine
with Engine() as e:
    assert e.transcribe(sys.argv[1] + '/test.wav', language='de')['text'] == 'Hello!'
    sid = e.call('stream_open', language='en', sample_rate=16000)['stream_id']
    opts = {'stream_id': sid}
    assert e.call('stream_push', samples=[0.1], options=opts)['events']
    assert e.call('stream_finish', options=opts)['text'] == 'Hello'
"""
            subprocess.run([sys.executable, "-S", "-c", code, str(bundle)], check=True)
