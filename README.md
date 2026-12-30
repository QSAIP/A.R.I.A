# A.R.I.A

Audio Recognition and Inference Architecture is a Rust audio SDK with a C ABI and Python, C++ and Go bindings. Models are selected by backend name per request. Optional model dependencies run in a persistent Python worker, keeping the Rust core independent of ML runtimes.

**Developer documentation** — [Setup](docs/setup.md) · [SDK usage](docs/sdk.md) · [Development](docs/development.md)

For a small STT-only deployment, see the [portable TinyASR bundle guide](docs/tinyasr-bundle.md).

## Quick start (Linux)

```bash
cargo build --release --locked
export ARIA_LIBRARY="$PWD/target/release/libaria.so"
export ARIA_WORKER="$PWD/workers/worker.py"
export PYTHONPATH="$PWD/bindings/python${PYTHONPATH:+:$PYTHONPATH}"
```

```python
from aria import Engine

with Engine() as aria:
    print(aria.call("audio_info", samples=[0.0, 0.5], sample_rate=2))
    # Install Kokoro dependencies first.
    aria.synthesize("Hello from A.R.I.A.", "hello.wav", voice="af_heart")
```

Install the Python binding with `python -m pip install ./bindings/python`. The native library and worker are separate runtime files. Set the environment variables above when using an installed package or relocating the build. On macOS use `libaria.dylib`, on Windows `aria.dll` and the appropriate library search path. Linux is the tested platform.

## Models

Use a virtual environment and set `ARIA_PYTHON` to its Python executable before creating an engine.

### Kokoro TTS

```bash
python3 -m venv .venv
. .venv/bin/activate
# For CPU-only Linux installs, install the CPU wheel first.
pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
pip install -r workers/requirements-kokoro.txt
export ARIA_PYTHON="$VIRTUAL_ENV/bin/python"
```

Kokoro's English dependency stack may use `torch.jit.script`, which was removed in PyTorch 2.16. If an existing environment reports that error, install the pinned PyTorch version above and rerun the requirements installation. For CUDA, choose a matching PyTorch 2.9.1 wheel from the official PyTorch installation instructions.

Kokoro may also need system phonemization dependencies such as eSpeak NG. The first request downloads model weights and voices from Hugging Face. Default voice is `af_heart`; pass another voice and, if needed, `lang_code`. Options include `device` (default `cpu`) and `speed`. See the [voice list](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md).

```python
aria.synthesize("Hello", "hello.wav", voice="bf_emma", lang_code="b", device="cpu")
```

### TinyASR STT

On Linux or macOS, build the shared library and download a language pack and Silero VAD with:

```bash
./scripts/setup-tinyasr.sh            # English, Persian and German
source .aria/tinyasr/env.sh
python examples/transcribe.py hello.wav --language en
```

The script requires Git, Cargo, curl, gzip and Python 3. It builds upstream TinyASR with its C API and adds the shared-library crate type to the local checkout. Downloads and build files live in the ignored `.aria/tinyasr` directory. The upstream revision is recorded in `source-revision.txt`.

The available packs are `en-fa` (English and Persian) and `fr-de` (French and German). French is bundled with German by upstream. The script downloads these two packs and Silero VAD. Existing downloads are retained. The generated environment file selects the appropriate pack for `en`, `fa` and `de` automatically.
Build the A.R.I.A SDK and set the variables in Quick start before running the example. The example accepts PCM16 WAV. TinyASR runs on CPU and requires one language supported by the pack.

```python
with Engine() as aria:
    result = aria.transcribe("speech.wav", language="en", threads=4)
    print(result["text"], result["words"])
```

Paths can also be supplied as `library_path`, `model_path` and `vad_path` options. An explicit `model_path` overrides automatic selection. The adapter targets TinyASR C API version 10.

## Optional capabilities

Install only the dependencies you need from `workers/requirements-optional.txt`. Model downloads, access tokens and licenses depend on the selected model.

| Operation | Backend | Options |
|---|---|---|
| `transcribe` | `tinyasr` | model paths, threads, beam; language required |
| `synthesize` | `kokoro` | device, lang_code, speed; text and output_path required |
| `vad` | `energy` or `silero` | threshold, frame_ms (energy only) |
| `translate` | `transformers` | model, source_language, target_language, device |
| `speech_translate` | composed | stt_backend, stt_options, translation_backend, translation |
| `diarize` | `pyannote` | model, device; gated models may require HF_TOKEN |
| `classify` | `transformers` | model, device |
| `audio_info`, `audio_convert` | built in | sample_rate, output_path for conversion |

Translation currently targets NLLB-style sequence-to-sequence models with language tokens. For speech translation, provide the STT language at the request level and translation settings in `options.translation`. Audio input accepts PCM16 WAV or mono floating-point samples in [-1,1] with a sample rate. Conversion supports mono PCM16 WAV and linear resampling.

## Streaming

Use `stream_open` with a backend, language and sample rate. Pass its returned ID in `options.stream_id` to `stream_push`, `stream_finish` or `stream_close`. Push accepts mono samples at the opening rate. Finish returns the final transcription and closes the stream. Close discards it.

TinyASR uses its native streaming session at 16 kHz. Push returns `events` containing partial, commit or end-of-turn events. Finish returns the final text and words. Other backends use buffered transcription, with an optional `partial_interval_ms` to request snapshots by re-running transcription. Buffered streams are limited to 10 million samples. Incremental TTS is not implemented.

### Microphone input

After building the SDK and sourcing `.aria/tinyasr/env.sh`, install the optional capture dependency:

```bash
pip install -r workers/requirements-mic.txt
python examples/microphone.py --list-devices
python examples/microphone.py --language en
```

Use `--language fa` for Persian or `--language de` for German. Press Ctrl+C to finish. Select an input with `--device INDEX`. If the device rejects 16 kHz, try `--capture-rate 48000` and the example will resample the input. PortAudio must be installed on the system, for example `libportaudio2` on Debian/Ubuntu. The example uses the same SDK streaming interface as the WAV example.

## Language SDKs

Rust uses the `aria-audio` crate (library name `aria`). Create an `Engine` and call `infer(Request)`. The C ABI is in `include/aria/aria.h`. Requests and responses are UTF-8 JSON. Responses contain either `result` or `error`. Release each returned string with `aria_string_free`, and destroy the handle after all calls have finished.

C++ includes `<aria/engine.hpp>` and links the Rust library. Build the example with `cmake -S . -B build && cmake --build build`. Set `ARIA_LIBRARY` in CMake to override the library location.

Go uses cgo. From `bindings/go`, run `LD_LIBRARY_PATH="$PWD/../../target/release" go run ./cmd/demo`. The cgo flags assume the repository layout. For deployment elsewhere, configure include and library paths using CGO_CFLAGS and CGO_LDFLAGS. The module path is a placeholder for local development.

Python and Go expose generic calls for every operation. Python also includes convenience methods for STT and TTS. Keep engines alive to reuse loaded models. Do not close an engine while another thread is using it.

## Adding models

Select a different backend name in the request. Rust extensions implement the `Backend` trait and register with `Engine::register`. Python extensions export a `BACKENDS` dictionary mapping names to functions accepting `(request, options)` and returning a JSON-serializable result. Put the module on the worker's Python path and set `ARIA_BACKEND_MODULES` to a comma-separated list of trusted module names. Return `{"text": ...}` for transcription and translation. See `tests/test_backend.py` for an example.

The worker processes one request at a time per engine and caches loaded models. Use separate engines for parallel work, with separate model memory costs. Worker logs go to stderr. Restart the engine if its worker exits.

## Verification

```bash
cargo test --locked
cargo build --release --locked
PYTHONPATH=bindings/python:tests ARIA_BACKEND_MODULES=test_backend \
  ARIA_LIBRARY="$PWD/target/release/libaria.so" python3 -m unittest discover -s tests
```

The automated tests use a deterministic test adapter and do not download model weights. Real model inference requires installing and validating the optional backends on your hardware.
