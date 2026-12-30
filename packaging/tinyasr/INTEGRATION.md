# A.R.I.A TinyASR integration guide

This directory contains a local speech-to-text SDK. It includes the A.R.I.A native library, TinyASR native library, a Python standard-library worker, model files and bindings. There is no Kokoro, PyTorch, NumPy, pip installation or cloud API requirement.

## Runtime requirements

Use the same OS and CPU architecture as the bundle's `manifest.json`. Linux binaries also require compatible system libraries, including glibc and libgcc_s. Compare `manifest.json`'s `glibc_required` with `ldd --version` on the VPS. Build on a system with a glibc version no newer than the VPS, or build on a compatible target environment. A Linux x86-64 bundle cannot run on ARM or macOS. Python 3.10+ is required for the worker. Rust and Cargo are unnecessary when using the included native binaries.

Models are loaded locally. No network access is required for inference. The model packs include bundled languages. See `manifest.json` for the packs actually included.

## Python application

Place this directory at a stable location inside your project, for example `vendor/aria-tinyasr`. Before importing the SDK, add its `python` directory to the application's Python path.

```python
import sys
from pathlib import Path

bundle = Path(__file__).resolve().parent / "vendor" / "aria-tinyasr"
sys.path.insert(0, str(bundle / "python"))
from aria import Engine

with Engine() as audio:
    result = audio.transcribe("speech.wav", language="en", threads=4)
    print(result["text"])
    print(result["words"])
```

Adjust the path to your application layout. The Python binding discovers the bundled library and worker automatically. If your process has `ARIA_LIBRARY`, `ARIA_WORKER` or `ARIA_TINYASR_*` overrides from another installation, remove them or point them at this bundle. The worker uses `python3` by default. Set `ARIA_PYTHON` to the desired interpreter if needed.

Use `language="fa"` for Persian and `language="de"` for German when their packs are included. Reuse an `Engine` for multiple requests. Close it on shutdown. Do not close it while another thread is calling it.

## Streaming

```python
with Engine() as audio:
    sid = audio.call("stream_open", "tinyasr", language="en",
                     sample_rate=16000)["stream_id"]
    options = {"stream_id": sid}
    try:
        for samples in capture_chunks:
            for event in audio.call("stream_push", samples=samples,
                                    options=options)["events"]:
                if event["type"] == "commit":
                    print(event["words"])
    except BaseException:
        audio.call("stream_close", options=options)
        raise
    print(audio.call("stream_finish", options=options)["text"])
```

Supply mono float samples in [-1, 1] at 16 kHz. Partial events replace the previous partial display. Capture hardware is the application's responsibility. The bundle does not include microphone capture dependencies.

## C, C++, Go and Rust

Source `env.sh` before starting the application to set the worker and native library search paths.

```bash
source /path/to/aria-tinyasr/env.sh
```

The C ABI is in `include/aria/aria.h`. Link against `lib/libaria`. Create an engine with `aria_create_with_worker` or `aria_create` after sourcing the environment. Requests and responses are UTF-8 JSON. Free response strings with `aria_string_free`, then destroy the engine with `aria_destroy`.

C++ can include `<aria/engine.hpp>`. The Go cgo binding is in `bindings/go`, with its local module path `example.com/aria`. Use a local Go module `replace` directive and set `CGO_CFLAGS` to include the bundle's `include` directory. Rust can link to the C ABI with `-L native=/path/to/aria-tinyasr/lib`. Set the runtime library search path as above.

## Integration checklist for a coding assistant

1. Read this guide and inspect the application's existing audio pipeline.
2. Integrate the Python `Engine` or C ABI appropriate to the application. Keep the bundle together and avoid adding ML dependencies.
3. Configure the bundle path in application settings. Reuse the engine and handle errors and shutdown.
4. Test transcription with a recording in each required language. Test streaming only if the application needs it.
5. Deploy the directory with the application and verify on the VPS. Do not run the full A.R.I.A setup or install Kokoro, PyTorch or extra model packages.

## Troubleshooting

- Missing shared library or `GLIBC_*` error: check OS, architecture and system library compatibility. Rebuild on a compatible system if needed.
- Worker fails to start: check Python 3, permissions and worker path. Worker errors go to stderr.
- Unsupported language: check the included model packs in `manifest.json`.
- Verify copied files against SHA-256 values in `manifest.json` if a transfer may have been corrupted.

Licenses are in `licenses/`. Model packs and native libraries retain their upstream licenses.
