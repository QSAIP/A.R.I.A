"""A.R.I.A Python bindings. Set ARIA_LIBRARY to the shared library path."""
import ctypes
import os
from pathlib import Path
import json


class AriaError(RuntimeError):
    pass


class Engine:
    def __init__(self, library=None, worker=None):
        location = Path(__file__).resolve()
        bundle = location.parents[2]
        native = bundle / "lib" / ("libaria.dylib" if __import__("sys").platform == "darwin" else "libaria.so")
        bundled_worker = bundle / "runtime/worker.py"
        if native.is_file() and bundled_worker.is_file():
            library = library or os.environ.get("ARIA_LIBRARY") or str(native)
            worker = worker or os.environ.get("ARIA_WORKER") or str(bundled_worker)
        else:
            root = location.parents[3]
            library = library or os.environ.get("ARIA_LIBRARY") or str(root / "target/release/libaria.so")
        self._lib = ctypes.CDLL(library)
        self._lib.aria_create.argtypes = []
        self._lib.aria_create.restype = ctypes.c_void_p
        self._lib.aria_call.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self._lib.aria_call.restype = ctypes.c_void_p
        self._lib.aria_string_free.argtypes = [ctypes.c_void_p]
        self._lib.aria_string_free.restype = None
        self._lib.aria_destroy.argtypes = [ctypes.c_void_p]
        self._lib.aria_destroy.restype = None
        if worker:
            self._lib.aria_create_with_worker.argtypes = [ctypes.c_char_p]
            self._lib.aria_create_with_worker.restype = ctypes.c_void_p
            self._handle = self._lib.aria_create_with_worker(os.fsencode(worker))
        else:
            self._handle = self._lib.aria_create()
        if not self._handle:
            raise AriaError("aria_create failed")

    def call(self, op, backend="", **kwargs):
        if not self._handle:
            raise AriaError("engine is closed")
        payload = json.dumps(dict(op=op, backend=backend, **kwargs), allow_nan=False).encode()
        ptr = self._lib.aria_call(self._handle, payload)
        if not ptr:
            raise AriaError("aria_call failed")
        try:
            response = json.loads(ctypes.string_at(ptr))
        finally:
            self._lib.aria_string_free(ptr)
        if "error" in response:
            raise AriaError(response["error"])
        return response["result"]

    def transcribe(self, audio_path, backend="tinyasr", language="en", **options):
        return self.call("transcribe", backend, audio_path=str(audio_path),
                         language=language, options=options)

    def synthesize(self, text, output_path, backend="kokoro", voice="af_heart", **options):
        return self.call("synthesize", backend, text=text, output_path=str(output_path),
                         voice=voice, options=options)

    def close(self):
        if self._handle:
            self._lib.aria_destroy(self._handle)
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
