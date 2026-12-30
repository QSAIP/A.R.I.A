# Setup and troubleshooting

These instructions use Linux and run from the repository root. Linux is the tested platform. The TinyASR setup script also targets macOS.

## Build the SDK

Install Rust with Cargo, Python 3.10 or later and a C/C++ toolchain. Go and CMake are needed for their respective examples.

```bash
cargo test --locked
cargo build --release --locked
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ./bindings/python
export ARIA_LIBRARY="$PWD/target/release/libaria.so"
export ARIA_WORKER="$PWD/workers/worker.py"
export ARIA_PYTHON="$VIRTUAL_ENV/bin/python"
```

The Python package currently loads a separately built native library. On macOS use `libaria.dylib`. Set these variables again in each shell or in your application's environment. The worker must be available to the process running the SDK.

## TinyASR speech recognition

```bash
./scripts/setup-tinyasr.sh
source .aria/tinyasr/env.sh
python examples/transcribe.py hello.wav --language en
```

The script needs Git, curl and gzip. It builds TinyASR C API version 10 and downloads the English/Persian pack, the French/German pack and Silero VAD. French is bundled with German. The generated environment file points to the local files and selects the German pack for `de`. The example accepts PCM16 WAV. Use your own recording if `hello.wav` is absent.

For live microphone input:

```bash
python -m pip install -r workers/requirements-mic.txt
python examples/microphone.py --list-devices
python examples/microphone.py --language fa --device 2
```

Choose the device index from the list. Press Ctrl+C to finish. PortAudio is required by sounddevice. On Debian/Ubuntu the runtime package is `libportaudio2`. If 16 kHz capture fails, try `--capture-rate 48000`.

## Kokoro text to speech

```bash
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r workers/requirements-kokoro.txt
python examples/python_demo.py
```

The first synthesis downloads Kokoro weights and the selected voice. English phonemization may need eSpeak NG. The default voice is `af_heart`; see the [Kokoro voice list](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md). The default device is CPU. The PyTorch pin retains TorchScript support for the English dependency stack.

## Offline use

TinyASR runs locally on CPU once its library and model files are present. Kokoro also runs locally on CPU by default after the model, voice and phonemization resources are cached. Initial installation and downloads require internet access. Other optional backends may have different requirements.

To prevent Hugging Face Hub requests after caching all required resources, set `HF_HUB_OFFLINE=1` for the worker. Test a synthesis with the network disconnected before deploying offline. The setting does not prevent arbitrary third-party code from making network requests.

## Troubleshooting

| Symptom | Check |
|---|---|
| Cannot load `libaria.so` | Run the release build and set `ARIA_LIBRARY` to its absolute path. |
| Worker cannot start | Check `ARIA_WORKER` and `ARIA_PYTHON`. The worker writes diagnostics to stderr. |
| TinyASR requires model paths | Run setup and source `.aria/tinyasr/env.sh` in the same shell. |
| Wrong language or unsupported language | Pass `en`, `fa` or `de` with the generated configuration. An explicit `model_path` overrides selection. |
| `torch.jit.script` missing | Install the pinned PyTorch version in the worker's virtual environment. |
| Microphone unavailable | List devices, check OS permissions and try a supported capture rate. |
| Proxy URL rejected | Check proxy environment variables. A bare `socks://` URL may be unsupported by the HTTP client. Use your environment's supported proxy configuration. |
