# SDK usage

An engine owns its worker and caches loaded models. Reuse an engine for multiple calls. Calls on one engine are serialized. Finish all calls before closing or destroying it. Separate engines can run in parallel and may each load their own model.

## Python

Follow [setup](setup.md) first. Install the binding from the repository with `python -m pip install /path/to/A.R.I.A/bindings/python`. Keep the native library and worker accessible and set the environment variables from setup.

```python
from aria import Engine, AriaError

with Engine() as audio:
    try:
        result = audio.transcribe("speech.wav", language="fa", threads=4)
        print(result["text"])
        for word in result["words"]:
            print(word["start"], word["end"], word["text"])

        audio.synthesize("Hello!", "output.wav", voice="af_heart", device="cpu")
    except AriaError as exc:
        print(exc)
```

Switch models using the `backend` argument. The selected backend determines supported options. TinyASR accepts `threads`, `beam`, `model_path`, `vad_path` and `library_path`. Kokoro accepts `device`, `speed` and `lang_code`. An explicit TinyASR model path takes precedence over language routing.

Use `Engine.call(op, backend, **fields)` for the common request interface.

```python
with Engine() as audio:
    info = audio.call("audio_info", audio_path="speech.wav")
    regions = audio.call("vad", "energy", audio_path="speech.wav",
                         options={"threshold": 0.02, "frame_ms": 30})
    audio.call("audio_convert", audio_path="speech.wav",
               output_path="mono.wav", sample_rate=16000)
```

### Live transcription

TinyASR accepts mono float samples in [-1, 1] at 16 kHz. Push chunks as they arrive. Partial events replace the previous partial display. Commit events contain finalized words. Finish the stream to flush it, or close it to discard it.

```python
with Engine() as audio:
    sid = audio.call("stream_open", "tinyasr", language="en",
                     sample_rate=16000)["stream_id"]
    options = {"stream_id": sid}
    try:
        # Supply chunks from your capture device.
        for samples in audio_chunks:
            for event in audio.call("stream_push", samples=samples,
                                    options=options)["events"]:
                if event["type"] == "commit":
                    print(event["words"])
    except BaseException:
        audio.call("stream_close", options=options)
        raise
    print(audio.call("stream_finish", options=options)["text"])
```

See `examples/microphone.py` for capture and display handling. Other backends use buffered streams. Their optional `partial_interval_ms` reruns inference on buffered audio and can be expensive.

## Rust

Use a path dependency while developing locally.

```toml
[dependencies]
aria-audio = { path = "/path/to/A.R.I.A/crates/aria" }
```

```rust
use aria::{Engine, Request};

fn main() -> Result<(), String> {
    let mut engine = Engine::new();
    let result = engine.infer(Request {
        op: "transcribe".into(),
        backend: "tinyasr".into(),
        audio_path: Some("speech.wav".into()),
        language: Some("en".into()),
        ..Request::default()
    })?;
    println!("{}", result["text"]);
    Ok(())
}
```

## C++ and C

Build the native library first. C++ includes `<aria/engine.hpp>` from `bindings/cpp/include` and `include`. The wrapper accepts a JSON request and returns a JSON envelope.

```cpp
#include <aria/engine.hpp>
#include <iostream>

int main() {
    aria::Engine engine;
    std::cout << engine.call(
        R"({"op":"transcribe","backend":"tinyasr","language":"en","audio_path":"speech.wav"})"
    ) << '\n';
}
```

Build the repository example using `cmake -S . -B build && cmake --build build`. Set `-DARIA_LIBRARY=/absolute/path/to/libaria.so` to override the library location. Ensure the OS loader can find the shared library.

C callers include `<aria/aria.h>`. Call `aria_create`, then `aria_call` with UTF-8 JSON. Free each returned string with `aria_string_free` and finally call `aria_destroy`. A response contains either `result` or `error`. Destroy a handle only after all calls have returned.

## Go

The current cgo module assumes the repository layout. Run its example with:

```bash
cd bindings/go
LD_LIBRARY_PATH="$PWD/../../target/release" go run ./cmd/demo
```

Use a local `replace` directive for another Go module during development. Configure include and library search paths for deployment. `aria.New()` creates an engine, `Call` returns JSON or an error, and `Close` releases it.

## Other operations

The request fields are `op`, `backend`, `audio_path`, `output_path`, `text`, `language`, `voice`, `samples`, `sample_rate` and `options`. Fields can be omitted when unused.

| Operation | Backend | Required inputs |
|---|---|---|
| `transcribe` | `tinyasr` | Audio and language |
| `synthesize` | `kokoro` | Text and output path |
| `audio_info` | Built in | Audio |
| `audio_convert` | Built in | Audio, output path and optional target rate |
| `vad` | `energy` or `silero` | Audio |
| `translate` | `transformers` | Text and model/language options |
| `speech_translate` | Composed | Audio, language and STT/translation options |
| `diarize` | `pyannote` | Audio and optional model settings |
| `classify` | `transformers` | Audio and model option |

The optional translation, diarization and classification adapters need their own dependencies and model access. Translation targets NLLB-style models. These adapters require separate real-model validation. See the root README for option names and dependency setup.
