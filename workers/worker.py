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
from audio_io import audio
from tinyasr_backend import tinyasr

# Keep native libraries' stdout out of the protocol, too.
protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", buffering=1, encoding="utf-8")
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
cache = {}








sessions = {}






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
