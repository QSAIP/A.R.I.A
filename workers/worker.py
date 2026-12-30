"""A.R.I.A line-delimited JSON model worker. Logs go to stderr."""
import array
import contextlib
import ctypes
import json
import importlib
import os
import sys
import traceback
import wave

# Keep native libraries' stdout out of the protocol, too.
protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", buffering=1, encoding="utf-8")
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
cache = {}


def audio(req, rate=None):
    if req.get("samples") is not None:
        samples = req["samples"]
        sr = req.get("sample_rate")
        if not sr:
            raise ValueError("sample_rate required")
    else:
        with wave.open(req["audio_path"], "rb") as f:
            if f.getsampwidth() != 2 or f.getcomptype() != "NONE":
                raise ValueError("only PCM16 WAV is supported")
            sr, channels = f.getframerate(), f.getnchannels()
            raw = array.array("h", f.readframes(f.getnframes()))
        if sys.byteorder != "little":
            raw.byteswap()
        samples = [sum(raw[i:i + channels]) / (32768 * channels)
                   for i in range(0, len(raw), channels)]
    if not sr or sr < 0:
        raise ValueError("invalid sample rate")
    if rate and sr != rate and samples:
        samples = [samples[min(int(i * sr / rate), len(samples)-1)] *
                   (1 - (i * sr / rate) % 1) +
                   samples[min(int(i * sr / rate)+1, len(samples)-1)] *
                   ((i * sr / rate) % 1)
                   for i in range(int(len(samples) * rate / sr))]
        sr = rate
    return samples, sr


def load_tiny(opt, language=None):
    libpath = opt.get("library_path") or os.environ.get("ARIA_TINYASR_LIBRARY")
    german = (language or "").lower().replace("_", "-").split("-")[0] == "de"
    model = (opt.get("model_path")
             or (os.environ.get("ARIA_TINYASR_GERMAN_MODEL") if german else None)
             or os.environ.get("ARIA_TINYASR_MODEL"))
    vad = opt.get("vad_path") or os.environ.get("ARIA_TINYASR_VAD")
    if not all((libpath, model, vad)):
        raise ValueError("tinyasr requires library_path, model_path and vad_path")
    key = ("tinyasr", libpath, model, vad, int(opt.get("threads", 1)))
    if key not in cache:
        lib = ctypes.CDLL(libpath)
        ptr, size, string = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p
        signatures = {
            "tinyasr_version": ([], ctypes.c_uint32),
            "tinyasr_session_new": ([ptr, string, ptr, ctypes.c_uint32, ctypes.c_int, string, size], ptr),
            "tinyasr_session_push": ([ptr, ctypes.POINTER(ctypes.c_float), size], string),
            "tinyasr_session_finish": ([ptr], string),
            "tinyasr_session_free": ([ptr], None),
            "tinyasr_load_file": ([string, string, string, size], ptr),
            "tinyasr_free": ([ptr], None),
            "tinyasr_set_threads": ([ptr, ctypes.c_uint32], None),
            "tinyasr_file_new": ([ptr, string, ctypes.c_uint32, string, size], ptr),
            "tinyasr_file_push": ([ptr, ctypes.POINTER(ctypes.c_float), size], None),
            "tinyasr_file_finish": ([ptr], None),
            "tinyasr_file_next": ([ptr], string),
            "tinyasr_file_free": ([ptr], None),
        }
        for name, (args, ret) in signatures.items():
            fn = getattr(lib, name)
            fn.argtypes, fn.restype = args, ret
        if lib.tinyasr_version() != 10:
            raise ValueError("TinyASR C API version 10 required")
        err = ctypes.create_string_buffer(512)
        handle = lib.tinyasr_load_file(os.fsencode(model), os.fsencode(vad), err, len(err))
        if not handle:
            raise ValueError(err.value.decode(errors="replace"))
        lib.tinyasr_set_threads(handle, key[-1])
        cache[key] = (lib, handle)
    return cache[key]


def join_words(words):
    text = ""
    for word in words:
        if text and not word.get("join", False):
            text += " "
        text += word["text"]
    return text


sessions = {}


def tiny_stream(req, opt):
    op = req["op"]
    sid = opt.get("stream_id")
    if sid is None:
        raise ValueError("stream_id required")
    if op == "stream_open":
        if sid in sessions:
            raise ValueError("stream already open")
        if req.get("sample_rate") != 16000:
            raise ValueError("native TinyASR streaming requires 16000 Hz")
        lang = req.get("language")
        if not lang:
            raise ValueError("tinyasr requires one language code")
        lib, model = load_tiny(opt, lang)
        err = ctypes.create_string_buffer(512)
        handle = lib.tinyasr_session_new(model, lang.encode(), None,
                    int(opt.get("beam", 4)), int(opt.get("low_cpu", 0)), err, len(err))
        if not handle:
            raise ValueError(err.value.decode(errors="replace"))
        sessions[sid] = (lib, handle, [])
        return {"stream_id": sid}
    if sid not in sessions:
        raise ValueError("unknown TinyASR stream")
    lib, handle, words = sessions[sid]
    if op == "stream_close":
        lib.tinyasr_session_free(handle)
        del sessions[sid]
        return {"closed": True}
    if op == "stream_push":
        samples = req.get("samples")
        if samples is None or req.get("sample_rate") not in (None, 16000):
            raise ValueError("expected 16000 Hz mono samples")
        buf = (ctypes.c_float * len(samples))(*samples)
        data = lib.tinyasr_session_push(handle, buf, len(samples))
    else:
        data = lib.tinyasr_session_finish(handle)
    try:
        events = json.loads(data) if data else []
        for event in events:
            if event["type"] == "commit":
                words.extend(event["words"])
            elif event["type"] == "replace":
                words[:] = event["words"]
        if op == "stream_finish":
            return {"text": join_words(words), "words": words}
        return {"events": events}
    finally:
        if op == "stream_finish":
            lib.tinyasr_session_free(handle)
            del sessions[sid]


def tinyasr(req, opt):
    if req["op"].startswith("stream_"):
        return tiny_stream(req, opt)
    if req["op"] != "transcribe":
        raise ValueError("tinyasr supports transcribe and streaming")
    lang = req.get("language")
    if not lang:
        raise ValueError("tinyasr requires one language code")
    lib, handle = load_tiny(opt, lang)
    samples, _ = audio(req, 16000)
    err = ctypes.create_string_buffer(512)
    f = lib.tinyasr_file_new(handle, lang.encode(), int(opt.get("beam", 4)), err, len(err))
    if not f:
        raise ValueError(err.value.decode(errors="replace"))
    words = []
    try:
        def drain():
            while True:
                data = lib.tinyasr_file_next(f)
                if data is None:
                    break
                words.extend(json.loads(data))
        for i in range(0, len(samples), 16000):
            chunk = samples[i:i+16000]
            buf = (ctypes.c_float * len(chunk))(*chunk)
            lib.tinyasr_file_push(f, buf, len(chunk))
            drain()
        lib.tinyasr_file_finish(f)
        drain()
    finally:
        lib.tinyasr_file_free(f)
    return {"text": join_words(words), "words": words, "language": lang}


def kokoro(req, opt):
    if req["op"] != "synthesize":
        raise ValueError("kokoro supports synthesize")
    from kokoro import KPipeline
    import numpy as np
    voice = req.get("voice") or "af_heart"
    lang = opt.get("lang_code") or voice[0]
    device = opt.get("device", "cpu")
    key = ("kokoro", lang, device)
    if key not in cache:
        cache[key] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", device=device)
    output = req.get("output_path")
    if not output or not req.get("text"):
        raise ValueError("text and output_path required")
    chunks = []
    for result in cache[key](req["text"], voice=voice, speed=float(opt.get("speed", 1.0))):
        chunk = result.audio
        if hasattr(chunk, "detach"):
            chunk = chunk.detach().cpu().numpy()
        chunks.append(np.asarray(chunk, dtype=np.float32))
    if not chunks:
        raise ValueError("kokoro produced no audio")
    samples = np.concatenate(chunks)
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(output, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        f.writeframes(pcm)
    return {"output_path": output, "sample_rate": 24000, "duration": len(samples)/24000,
            "voice": voice}


def transformers(req, opt):
    import numpy as np
    op = req["op"]
    model = opt.get("model")
    if not model:
        raise ValueError("options.model required")
    device = opt.get("device", "cpu")
    if op == "translate":
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
        import torch
        src, tgt = opt.get("source_language"), opt.get("target_language")
        if not src or not tgt or not req.get("text"):
            raise ValueError("text, source_language and target_language required")
        key = ("translation", model, device, src)
        if key not in cache:
            tok = AutoTokenizer.from_pretrained(model, src_lang=src)
            net = AutoModelForSeq2SeqLM.from_pretrained(model).to(device).eval()
            cache[key] = tok, net
        tok, net = cache[key]
        token = tok.convert_tokens_to_ids(tgt)
        if token is None or token == tok.unk_token_id:
            raise ValueError("unknown target language token")
        inputs = tok(req["text"], return_tensors="pt", truncation=True).to(device)
        with torch.inference_mode():
            out = net.generate(**inputs, forced_bos_token_id=token,
                               max_new_tokens=int(opt.get("max_new_tokens", 512)))
        return {"text": tok.batch_decode(out, skip_special_tokens=True)[0]}
    if op == "classify":
        from transformers import pipeline
        key = ("classify", model, device)
        if key not in cache:
            cache[key] = pipeline("audio-classification", model=model, device=device)
        samples, sr = audio(req)
        scores = cache[key]({"raw": np.asarray(samples, dtype=np.float32), "sampling_rate": sr})
        return {"labels": scores}
    raise ValueError("transformers supports translate and classify")


def silero(req, opt):
    if req["op"] != "vad":
        raise ValueError("silero supports vad")
    import torch
    from silero_vad import load_silero_vad, get_speech_timestamps
    if "silero" not in cache:
        cache["silero"] = load_silero_vad()
    samples, _ = audio(req, 16000)
    regions = get_speech_timestamps(torch.tensor(samples), cache["silero"],
                                     sampling_rate=16000, return_seconds=True,
                                     threshold=float(opt.get("threshold", 0.5)))
    return {"regions": regions}


def pyannote(req, opt):
    if req["op"] != "diarize":
        raise ValueError("pyannote supports diarize")
    from pyannote.audio import Pipeline
    import torch
    model = opt.get("model", "pyannote/speaker-diarization-community-1")
    device = opt.get("device", "cpu")
    key = ("pyannote", model, device)
    if key not in cache:
        pipe = Pipeline.from_pretrained(model, token=os.environ.get("HF_TOKEN"))
        pipe.to(torch.device(device))
        cache[key] = pipe
    samples, _ = audio(req, 16000)
    result = cache[key]({"waveform": torch.tensor(samples).unsqueeze(0), "sample_rate": 16000})
    annotation = getattr(result, "speaker_diarization", result)
    return {"segments": [{"start": turn.start, "end": turn.end, "speaker": speaker}
                         for turn, _, speaker in annotation.itertracks(yield_label=True)]}


handlers = {"tinyasr": tinyasr, "kokoro": kokoro, "transformers": transformers,
            "silero": silero, "pyannote": pyannote}
# Optional trusted Python modules may export BACKENDS = {"name": callable}.
for module in filter(None, os.environ.get("ARIA_BACKEND_MODULES", "").split(",")):
    handlers.update(importlib.import_module(module.strip()).BACKENDS)

for line in sys.stdin:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            req = json.loads(line)
            result = handlers[req["backend"]](req, req.get("options") or {})
        response = {"result": result}
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        response = {"error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(response, allow_nan=False), file=protocol, flush=True)
