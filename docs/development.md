# Development

## Architecture

The Rust crate in `crates/aria` owns request dispatch, audio utilities and stream IDs. The C ABI in `include/aria/aria.h` exposes the same engine to Python, C++ and Go. Bindings live under `bindings/`.

Most model adapters run in `workers/worker.py`. Each engine starts a persistent Python worker on demand. Rust and the worker exchange one JSON object per line. Worker stdout is reserved for the protocol; diagnostics go to stderr. The worker caches loaded models.

TinyASR uses its native C API through ctypes. Streaming uses native sessions at 16 kHz. Kokoro uses its Python pipeline and writes PCM16 WAV. The built-in audio utilities support PCM16 WAV and linear resampling.

## Add a backend

For an in-process Rust adapter, implement `aria::Backend` and register it with `Engine::register`. Return a JSON value or a descriptive error. Use the same result shape as the capability being implemented.

For a Python adapter, export a `BACKENDS` dictionary of names to functions. Each function receives the request dictionary and options dictionary.

```python
def transcribe(request, options):
    # Load and reuse your model here.
    return {"text": "example", "words": []}

BACKENDS = {"my_stt": transcribe}
```

Place the module on the worker's Python path and set `ARIA_BACKEND_MODULES=my_module`. Multiple trusted modules can be comma-separated. Call `audio.call("transcribe", "my_stt", ...)` to select it. Only load trusted modules because they execute as Python code.

Native TinyASR streaming is special-cased in the core. Other adapters use buffered streams until a native streaming protocol is added.

## Tests

```bash
cargo fmt --all -- --check
cargo test --locked
cargo build --release --locked
PYTHONPATH=bindings/python:tests ARIA_BACKEND_MODULES=test_backend \
  ARIA_LIBRARY="$PWD/target/release/libaria.so" python3 -m unittest discover -s tests
cmake -S . -B /tmp/aria-cmake && cmake --build /tmp/aria-cmake
(cd bindings/go && LD_LIBRARY_PATH="$PWD/../../target/release" go run ./cmd/demo)
```

The automated TinyASR tests use a C test double. They exercise the ABI and language routing without downloading models. Also run `examples/transcribe.py`, `examples/live_stream.py` and the microphone example with real models when changing audio or streaming code.

## Release checklist

1. Run the tests and verify real TinyASR and Kokoro inference on the target platform.
2. Update package versions and `CHANGELOG.md` together.
3. Review the diff and ensure model files, virtual environments and build outputs remain excluded.
4. Commit the changes and create an annotated version tag.
5. Push the commit and tag, then publish the release notes.

The current SDK distribution uses a local native build and separately installed model runtimes. Prebuilt wheels and published language packages are not provided yet.
